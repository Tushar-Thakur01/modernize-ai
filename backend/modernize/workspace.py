import json
import os
import re
import shutil
import stat
import subprocess
import time
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.getenv("MODERNIZE_DATA", ROOT / ".data")).resolve()
DEMOS = {"legacy-commerce": "Legacy Commerce API", "legacy-utilities": "Legacy Utility Service"}
SKIP = {".git", "node_modules", "dist", "build", "coverage", "vendor", ".next", ".cache", "__pycache__", "generated"}
SENSITIVE = {".npmrc", ".yarnrc", ".yarnrc.yml", ".netrc", "_netrc", ".dockercfg", ".pypirc", ".gitconfig", ".gitmodules", ".gitattributes", "id_rsa", "id_ed25519"}
MAX_BYTES = 256_000
MAX_FILES = 4000
MAX_TOTAL = 64_000_000
JS = {".js", ".cjs", ".mjs", ".jsx"}
GITHUB = re.compile(r"https://github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9_.-]{1,100})/?")
SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"
    r"|(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[A-Z0-9]{16}|sk-[A-Za-z0-9_-]{20,}|AIza[A-Za-z0-9_-]{35}|AQ\.[A-Za-z0-9_-]{40,})"
    r"|(?:['\"]?(?:[A-Za-z0-9_-]*(?:secret|password|token)|[A-Za-z0-9_-]*api[_-]?key)['\"]?\s*[:=]\s*['\"])[^'\"\r\n]{6,}['\"]",
    re.I,
)


class WorkspaceError(ValueError):
    pass


def redact(value: str) -> str:
    return SECRET.sub(lambda match: "[REDACTED]" + "\n" * match[0].count("\n"), value)


def excluded(name: str) -> bool:
    lower = name.lower()
    return (
        lower in SKIP or lower in SENSITIVE or lower.startswith((".env", ".git", ".ssh", ".aws"))
        or re.search(r"(?:credential|secret|private[-_]?key)", lower) is not None
        or Path(lower).suffix in {".pem", ".key", ".p12", ".pfx", ".crt", ".cer", ".kdbx"}
        or lower.endswith((".min.js", ".bundle.js", ".map"))
    )


def linked(path: Path) -> bool:
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def remove_snapshot(path: Path, parent: Path):
    if path.parent != parent or path.resolve() != path or linked(path):
        raise WorkspaceError("The workspace cannot be removed safely.")

    def unlock(operation, filename, error):
        target = Path(filename)
        if (os.name != "nt" or not isinstance(error, PermissionError)
                or operation not in {os.unlink, os.rmdir} or linked(target)
                or not target.resolve().is_relative_to(path)):
            raise error
        if getattr(error, "winerror", None) != 32:
            target.chmod(stat.S_IREAD | stat.S_IWRITE)
        for delay in (0, 0.05, 0.15, 0.3, 0.6, 1.2):
            time.sleep(delay)
            try:
                operation(filename)
                return
            except PermissionError as retry:
                error = retry
                if getattr(retry, "winerror", None) != 32:
                    break
        raise error

    shutil.rmtree(path, onexc=unlock)


def safe_file(root: Path, relative: str) -> Path:
    pieces = relative.split("/")
    if len(relative) > 240 or any(
        not piece or piece in {".", ".."} or excluded(piece)
        or not re.fullmatch(r"[A-Za-z0-9._@ ()+-]+", piece) or piece.endswith((".", " "))
        or re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])", piece.split(".")[0], re.I)
        for piece in pieces
    ):
        raise WorkspaceError("The path is outside the supported project file scope.")
    target = root
    for piece in pieces:
        target = target / piece
        if os.path.lexists(target) and linked(target):
            raise WorkspaceError("Linked files and directories are excluded.")
    if not target.resolve().is_relative_to(root.resolve()):
        raise WorkspaceError("The file must be inside the project.")
    return target


def files(root: Path):
    for directory, folders, names in os.walk(root):
        base = Path(directory)
        folders[:] = sorted(folder for folder in folders if not excluded(folder) and not linked(base / folder))
        for name in sorted(names):
            path = base / name
            if excluded(name) or linked(path) or not path.is_file():
                continue
            relative = path.relative_to(root).as_posix()
            try:
                yield relative, safe_file(root, relative)
            except WorkspaceError:
                continue


def read_text(file: Path, limit: int = MAX_BYTES) -> str:
    with file.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit or b"\0" in raw:
        raise WorkspaceError("The file is binary or exceeds the supported size.")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise WorkspaceError("Only UTF-8 source files can be displayed.") from exc


def manifest(root: Path) -> dict:
    path = safe_file(root, "package.json")
    if not path.is_file():
        return {}
    try:
        data = json.loads(read_text(path))
        return data if isinstance(data, dict) else {}
    except (ValueError, OSError):
        return {}


def git(root: Path, *args: str, timeout: int = 25, check: bool = True, raw: bool = False) -> subprocess.CompletedProcess:
    if not shutil.which("git"):
        raise WorkspaceError("Install Git to import or modify repositories.")
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP", "PATHEXT", "LANG") if k in os.environ}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
               GIT_LFS_SKIP_SMUDGE="1", GIT_ALLOW_PROTOCOL="https", GIT_ATTR_NOSYSTEM="1",
               GIT_CONFIG_SYSTEM=os.devnull)
    command = [
        "git", "-c", f"core.hooksPath={os.devnull}", "-c", f"core.excludesFile={os.devnull}",
        "-c", "core.autocrlf=false", "-c", "core.fsmonitor=false", "-c", "core.symlinks=false",
        "-c", "maintenance.auto=false", "-c", "gc.auto=0", "-c", "gc.autoDetach=false",
        "-c", "http.followRedirects=false", "-c", "protocol.file.allow=never",
        "-c", "user.name=ModernizeAI", "-c", "user.email=workspace@modernizeai.local",
        *args,
    ]
    try:
        options = {} if raw else {"encoding": "utf-8", "errors": "replace"}
        result = subprocess.run(command, cwd=root, env=env, capture_output=True, timeout=timeout, **options)
    except subprocess.TimeoutExpired as exc:
        raise WorkspaceError("Git timed out. Check connectivity or try a smaller repository.") from exc
    if check and result.returncode:
        raise WorkspaceError("Git could not complete the operation. Verify repository access and workspace permissions.")
    return result


def local_source(value: str) -> Path:
    configured = os.getenv("MODERNIZE_IMPORT_ROOT")
    if not configured:
        raise WorkspaceError("Set MODERNIZE_IMPORT_ROOT to enable local imports.")
    try:
        allowed = Path(configured).expanduser().resolve(strict=True)
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = allowed / path
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as exc:
        raise WorkspaceError("The local repository or configured import directory could not be accessed.") from exc
    if not resolved.is_relative_to(allowed) or resolved.is_relative_to(DATA) or DATA.is_relative_to(resolved):
        raise WorkspaceError("Choose a repository inside the configured import root, outside application data.")
    if not resolved.is_dir() or not (resolved / ".git").exists():
        raise WorkspaceError("Choose the root of a local Git repository.")
    return resolved


def copy_snapshot(source: Path, destination: Path, skip_paths: set[str] | None = None) -> int:
    total = 0
    count = 0
    for relative, src in files(source):
        if skip_paths and relative in skip_paths:
            continue
        with src.open("rb") as stream:
            content = stream.read(MAX_BYTES + 1)
        if len(content) > MAX_BYTES or b"\0" in content:
            continue
        count += 1
        total += len(content)
        if count > MAX_FILES or total > MAX_TOTAL:
            raise WorkspaceError("The snapshot exceeds the local size limit (4,000 files or 64 MB).")
        target = safe_file(destination, relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return count


def ingest(project: Path, kind: str, source: str) -> dict:
    work = project / "repo"
    work.mkdir(parents=True)
    branch = "unknown"
    origin_commit = None
    if kind == "github":
        match = GITHUB.fullmatch(source)
        if not match or match[2].removesuffix(".git") in {"", ".", ".."}:
            raise WorkspaceError("Enter an HTTPS public GitHub repository URL without credentials, query, or fragment.")
        name = match[2].removesuffix(".git")
        source = f"https://github.com/{match[1]}/{name}"
        raw = project / "clone"
        try:
            git(project, "clone", "--depth=1", "--single-branch", "--no-tags", "--", source, str(raw), timeout=90)
            snapshot = (f"--git-dir={raw / '.git'}", f"--work-tree={raw}")
            branch = git(project, *snapshot, "branch", "--show-current").stdout.strip()
            origin_commit = git(project, *snapshot, "rev-parse", "HEAD").stdout.strip()
            index = git(project, *snapshot, "ls-files", "--stage", "-z", raw=True).stdout.split(b"\0")
            links = {entry.split(b"\t", 1)[1].decode("utf-8", errors="replace")
                     for entry in index if entry.startswith(b"120000 ")}
            count = copy_snapshot(raw, work, links)
        finally:
            if raw.exists():
                remove_snapshot(raw, project)
    elif kind == "local":
        path = local_source(source)
        name = path.name
        head = path / ".git" / "HEAD"
        if head.is_file() and not linked(path / ".git") and not linked(head):
            ref = head.read_text(encoding="utf-8", errors="replace").strip()
            branch = ref.removeprefix("ref: refs/heads/") if ref.startswith("ref: refs/heads/") else "detached"
            origin_commit = ref if re.fullmatch(r"[a-f0-9]{40,64}", ref) else None
        count = copy_snapshot(path, work)
        source = str(path)
    else:
        if source not in DEMOS:
            raise WorkspaceError("Unknown demo repository.")
        name, branch = DEMOS[source], "main"
        count = copy_snapshot(ROOT / "demos" / source, work)
    if not count or not any(PurePosixPath(relative).suffix.lower() in JS for relative, _ in files(work)):
        raise WorkspaceError("The snapshot has no supported JavaScript source files.")
    git(work, "init", "-b", "modernize")
    git(work, "add", "-f", "--", ".")
    git(work, "commit", "-m", "Import project snapshot")
    return {"name": redact(name), "kind": kind, "source": redact(source), "branch": redact(branch),
            "origin_commit": origin_commit, "base": git(work, "rev-parse", "HEAD").stdout.strip()}


def test_file(path: str) -> bool:
    file = PurePosixPath(path)
    return (
        file.suffix in JS and (any(part in {"test", "tests", "__tests__", "spec"} for part in file.parts[:-1])
                              or file.stem in {"test", "spec"}
                              or ".test." in file.name or ".spec." in file.name)
    )
