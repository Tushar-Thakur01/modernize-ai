import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from uuid import uuid4

from .workspace import MAX_BYTES, WorkspaceError, copy_snapshot, manifest, read_text, redact

IMAGE = "node:22-bookworm-slim"
REGISTRY = "https://registry.npmjs.org/"
SECTIONS = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies", "overrides")
CHECKS = ("test", "lint", "build")
INSTALL = "npm ci --ignore-scripts --no-audit --no-fund"
STAGE = "cp -R /input/. /work/ && "
MAX_LOG = 80_000


def docker_command():
    executable = shutil.which("docker")
    if executable:
        return executable
    if sys.platform == "win32":
        for variable, relative in (
            ("LOCALAPPDATA", "Programs/DockerDesktop/resources/bin/docker.exe"),
            ("ProgramFiles", "Docker/Docker/resources/bin/docker.exe"),
        ):
            base = os.getenv(variable)
            if base:
                candidate = Path(base) / relative
                if candidate.is_file():
                    return str(candidate)
    return "docker"


def docker_available():
    try:
        result = subprocess.run([docker_command(), "info", "--format", "{{.OSType}}"],
                                capture_output=True, timeout=5, text=True)
        return result.returncode == 0 and result.stdout.strip() == "linux"
    except (OSError, subprocess.TimeoutExpired):
        return False


def dependency_value(value):
    if isinstance(value, dict):
        return all(dependency_value(item) for item in value.values())
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9.*+~^<>=| -]{1,120}", value))


def registry_manifest(package):
    if package.get("workspaces") or package.get("config") or package.get("publishConfig"):
        raise WorkspaceError("The executor supports a single npm package with standard registry configuration.")
    for section in SECTIONS:
        if section in package and (not isinstance(package[section], dict) or not dependency_value(package[section])):
            raise WorkspaceError("Only ordinary npm registry version specifications are supported.")


def registry_lock(lock):
    if not isinstance(lock, dict) or lock.get("lockfileVersion") not in {2, 3} or not isinstance(lock.get("packages"), dict):
        raise WorkspaceError("Use an npm package-lock format 2 or 3.")
    stack = [lock]
    while stack:
        current = stack.pop()
        for key, value in current.items():
            if key == "resolved" and (
                not isinstance(value, str) or not re.fullmatch(r"https://registry\.npmjs\.org/[A-Za-z0-9@/._%+-]+", value)
            ):
                raise WorkspaceError("The lockfile references a source outside the standard npm registry.")
            if key == "link" and value:
                raise WorkspaceError("Linked packages are not supported by the executor.")
            if isinstance(value, dict):
                stack.append(value)


def container_args(name, folder, network="none", cache=None):
    if "," in str(folder):
        raise WorkspaceError("The application data path cannot contain commas for Docker bind mounts.")
    work_mode = "exec" if network == "none" else "noexec"
    args = [docker_command(), "run", "--rm", "--name", name, "--user", "1000:1000", "--cpus", "2",
            "--memory", "768m", "--memory-swap", "768m", "--pids-limit", "128", "--read-only",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", "--network", network,
            "--tmpfs", "/tmp:rw,nosuid,nodev,size=128m", "--tmpfs", f"/work:rw,{work_mode},nosuid,nodev,mode=1777,size=512m",
            "--mount", f"type=bind,source={folder},target=/input,readonly",
            "--workdir", "/work", "--env", f"NPM_CONFIG_REGISTRY={REGISTRY}",
            "--env", "NPM_CONFIG_IGNORE_SCRIPTS=true"]
    if cache:
        suffix = ",readonly" if network == "none" else ""
        args += ["--mount", f"type=volume,source={cache},target=/home/node{suffix}"]
    npm_cache = "/home/node/cache" if cache and network != "none" else "/tmp/cache"
    args += ["--env", "HOME=/tmp", "--env", f"NPM_CONFIG_CACHE={npm_cache}",
             "--entrypoint", "/bin/sh", IMAGE, "-c"]
    return args


def run(folder, phase, command, emit, *, network="none", cache=None, output_limit=MAX_LOG):
    name = f"modernize-{uuid4().hex}"
    emit(f"Running {phase}")
    start = time.monotonic()
    output = bytearray()
    code, state = None, "failed"
    try:
        args = container_args(name, folder, network, cache)
        with subprocess.Popen([*args, command], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL) as process:
            def collect():
                while chunk := process.stdout.read(8192):
                    output.extend(chunk)
                    if len(output) > output_limit:
                        del output[:-output_limit]

            reader = threading.Thread(target=collect, daemon=True)
            reader.start()
            try:
                code = process.wait(timeout=150)
                state = "passed" if code == 0 else "failed"
            except subprocess.TimeoutExpired:
                process.kill()
                try:
                    subprocess.run([args[0], "rm", "-f", name], capture_output=True, timeout=12)
                except (OSError, subprocess.TimeoutExpired):
                    pass
                state = "timeout"
            reader.join(timeout=5)
    except (WorkspaceError, OSError):
        output.extend(b"Docker could not start the restricted container.")
    raw = output.decode("utf-8", errors="replace")
    emit(f"{phase} {state}")
    return {"phase": phase, "state": state, "exit_code": code,
            "seconds": round(time.monotonic() - start, 2), "log": redact(raw[-MAX_LOG:])}, raw


def json_result(raw):
    try:
        return json.loads(raw)
    except ValueError:
        # An npm diagnostic or Docker image-pull message may precede the JSON.
        for match in re.finditer(r"(?m)^\{", raw):
            try:
                return json.JSONDecoder().raw_decode(raw[match.start():])[0]
            except ValueError:
                continue
        return None


def stage_metadata(stage, package, lock):
    stage.mkdir()
    metadata = {key: package[key] for key in ("name", "version", "private", *SECTIONS) if key in package}
    (stage / "package.json").write_text(json.dumps(metadata), encoding="utf-8")
    if lock is not None:
        (stage / "package-lock.json").write_text(json.dumps(lock), encoding="utf-8")


def resolve_lock(root, package, prior, emit):
    if not docker_available():
        raise WorkspaceError("Start Docker to resolve the npm lockfile.")
    registry_manifest(package)
    with tempfile.TemporaryDirectory(dir=root.parent) as temporary:
        stage = Path(temporary) / "metadata"
        stage_metadata(stage, package, prior)
        check, raw = run(stage, "resolve lockfile",
                         STAGE + "npm install --package-lock --package-lock-only --ignore-scripts --no-audit --no-fund --silent && cat package-lock.json",
                         emit, network="bridge", output_limit=300_000)
        lock = json_result(raw)
        if check["state"] != "passed" or lock is None:
            raise WorkspaceError("npm could not resolve dependencies inside Docker. Check registry access or provide a matching package-lock.json.")
        registry_lock(lock)
        if len(json.dumps(lock, ensure_ascii=False, indent=2).encode("utf-8")) + 1 > MAX_BYTES:
            raise WorkspaceError("The generated npm lockfile exceeds the supported size.")
        return lock


def regenerate_lock(root, package):
    try:
        prior = json.loads(read_text(root / "package-lock.json"))
    except (OSError, ValueError) as exc:
        raise WorkspaceError("The original npm lockfile could not be read.") from exc
    registry_lock(prior)
    lock = resolve_lock(root, package, prior, lambda _message: None)
    return json.dumps(lock, ensure_ascii=False, indent=2) + "\n"


def prepare_verification_lock(root, emit):
    if (root / "package-lock.json").exists():
        return None
    package = manifest(root)
    if not any(package.get(section) for section in SECTIONS):
        return None
    emit("Generating a temporary npm lockfile for baseline and patch verification.")
    return resolve_lock(root, package, None, emit)


def test_counts(log):
    tap = re.search(r"(?m)^(?:#|ℹ) tests (\d+)\s*$", log)
    if tap:
        values = {key: int(value) for key, value in re.findall(r"(?m)^(?:#|ℹ) (pass|fail|skipped|todo) (\d+)\s*$", log)}
        return {"total": int(tap[1]), "passed": values.get("pass", 0), "failed": values.get("fail", 0),
                "skipped": values.get("skipped", 0) + values.get("todo", 0)}
    jest = re.search(r"(?m)^Tests:\s*(.+)$", log)
    mocha = re.search(r"(?m)^\s*(\d+) passing\b", log)
    if not jest and not mocha:
        return None
    values = {key: int(value) for value, key in re.findall(r"(\d+) (passed|failed|skipped|total|failing)", jest[1] if jest else log)}
    passed = int(mocha[1]) if mocha and not jest else values.get("passed", 0)
    failed = values.get("failed", values.get("failing", 0))
    return {"total": values.get("total", passed + failed + values.get("skipped", 0)),
            "passed": passed, "failed": failed, "skipped": values.get("skipped", 0)}


def line_coverage(log):
    header = None
    for line in log.splitlines():
        fields = [field.strip().lower() for field in line.lstrip("# ").split("|")]
        if fields[0] == "file":
            header = fields
        if header and fields[0] == "all files":
            for index, field in enumerate(header):
                if field in {"% lines", "% line"} and index < len(fields):
                    value = fields[index]
                    if re.fullmatch(r"\d{1,3}(?:\.\d+)?", value) and float(value) <= 100:
                        return float(value)
    return None


def verify(root: Path, emit, *, inventory_only=False, generated_lock=None):
    report = {"checks": [], "audit": None, "outdated": None, "tests": None, "coverage": None, "reason": None}
    if not docker_available():
        return {**report, "reason": "A running Linux Docker engine is required for isolated execution."}
    package = manifest(root)
    if not package:
        return {**report, "reason": "No supported root package.json was found."}
    lock_path = root / "package-lock.json"
    dependencies = any(package.get(section) for section in SECTIONS)
    lock = None
    try:
        registry_manifest(package)
        if lock_path.exists():
            lock = json.loads(read_text(lock_path))
            registry_lock(lock)
        elif generated_lock is not None:
            registry_lock(generated_lock)
            lock = generated_lock
            report["lockfile_origin"] = "generated-for-verification"
        elif dependencies:
            raise WorkspaceError("A package-lock.json is required to install dependencies.")
    except (ValueError, OSError) as exc:
        message = str(exc) if isinstance(exc, WorkspaceError) else "The npm lockfile could not be read."
        return {**report, "reason": message}
    cache = f"modernize-cache-{uuid4().hex}"
    created_cache = False
    try:
        with tempfile.TemporaryDirectory(dir=root.parent) as temporary:
            stage = Path(temporary) / "metadata"
            stage_metadata(stage, package, lock)
            if lock is not None:
                for phase, script in (("audit", "npm audit --json"), ("outdated", "npm outdated --json")):
                    check, raw = run(stage, phase, STAGE + script, emit, network="bridge")
                    data = json_result(raw)
                    if phase == "audit" and isinstance(data, dict) and isinstance(data.get("metadata", {}).get("vulnerabilities"), dict):
                        report["audit"] = data["metadata"]["vulnerabilities"]
                        report["advisories"] = {k: v.get("severity", "unknown") for k, v in data.get("vulnerabilities", {}).items() if isinstance(v, dict)}
                        check["state"] = "passed"
                    if phase == "outdated" and isinstance(data, dict) and "error" not in data:
                        report["outdated"] = {k: {field: redact(str(v[field])) for field in ("current", "wanted", "latest") if field in v}
                                              for k, v in data.items() if isinstance(v, dict)}
                        for name, versions in report["outdated"].items():
                            installed = lock["packages"].get("node_modules/" + name, {})
                            if isinstance(installed, dict) and isinstance(installed.get("version"), str):
                                versions.setdefault("current", redact(installed["version"]))
                        check["state"] = "passed"
                    report["checks"].append(check)
            if inventory_only:
                if lock is None:
                    report["reason"] = "A supported package-lock.json is needed for an npm inventory scan."
                return report
            setup = STAGE
            if dependencies:
                created_cache = True
                install, _ = run(stage, "install", STAGE + INSTALL, emit, network="bridge", cache=cache)
                report["checks"].append(install)
                if install["state"] != "passed":
                    return {**report, "reason": "Dependency installation failed. See the install log."}
                setup += "cp -R /home/node/cache /tmp/cache && " + INSTALL + " --offline && "
            staged_source = Path(temporary) / "source"
            staged_source.mkdir()
            copy_snapshot(root, staged_source)
            if report.get("lockfile_origin") == "generated-for-verification":
                (staged_source / "package-lock.json").write_text(json.dumps(lock), encoding="utf-8")
            scripts = package.get("scripts", {})
            for phase in CHECKS:
                if not isinstance(scripts, dict) or not isinstance(scripts.get(phase), str) or not scripts[phase].strip():
                    continue
                command = "npm test" if phase == "test" else f"npm run {phase}"
                check, raw = run(staged_source, phase, setup + command, emit, cache=cache if dependencies else None)
                report["checks"].append(check)
                if phase == "test":
                    report["tests"] = test_counts(raw)
                    report["coverage"] = line_coverage(raw)
            return report
    finally:
        if created_cache:
            try:
                subprocess.run([docker_command(), "volume", "rm", cache], capture_output=True, timeout=12)
            except (OSError, subprocess.TimeoutExpired):
                pass


def compare(before, after, has_tests, dependency_changed=False):
    baseline = {item["phase"]: item for item in before["checks"] if item["phase"] in (*CHECKS, "install")}
    current = {item["phase"]: item for item in after["checks"] if item["phase"] in (*CHECKS, "install")}
    failures = {key for key, value in current.items() if value["state"] != "passed"}
    previous_failures = {key for key, value in baseline.items() if value["state"] != "passed"}
    missing = set(baseline) - set(current)
    prior_advisories = before.get("advisories")
    later_advisories = after.get("advisories")
    rank = {"info": 0, "low": 1, "moderate": 2, "high": 3, "critical": 4}
    new_vulnerabilities = []
    if prior_advisories is not None and later_advisories is not None:
        new_vulnerabilities = sorted(package for package, severity in later_advisories.items()
                                     if package not in prior_advisories or rank.get(severity, 0) > rank.get(prior_advisories[package], 0))
    tests = after.get("tests") or {}
    baseline_tests = before.get("tests")
    lost_tests = bool(baseline_tests and tests and tests.get("passed", 0) < baseline_tests.get("passed", 0)
                      and not baseline_tests.get("failed"))
    if failures or new_vulnerabilities or tests.get("failed") or lost_tests:
        status = "failed"
    elif (not has_tests or after["reason"] or before["reason"] or missing or "test" not in current
          or not tests.get("passed") or (dependency_changed and (prior_advisories is None or later_advisories is None))):
        status = "incomplete"
    else:
        status = "verified"
    return {"status": status, "regressions": sorted((failures - previous_failures) | ({"test count decreased"} if lost_tests else set())),
            "pre_existing": sorted(previous_failures), "still_failing": sorted(failures & previous_failures),
            "missing_checks": sorted(missing), "new_vulnerabilities": new_vulnerabilities}
