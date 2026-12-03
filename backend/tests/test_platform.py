import json
import os
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.modernize import agent, execution, main, workspace
from backend.modernize.analysis import analyze, impact, inspect
from backend.modernize.execution import compare, container_args, line_coverage, registry_lock, registry_manifest, test_counts as parse_test_counts


@pytest.fixture
def client(tmp_path, monkeypatch):
    root = tmp_path / "data"
    monkeypatch.setattr(main, "DATA", root)
    monkeypatch.setattr(main, "projects_dir", root / "projects")
    monkeypatch.setattr(workspace, "DATA", root)
    with TestClient(main.app) as client:
        yield client


def test_backend_root_guides_browser_to_frontend(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "http://127.0.0.1:3000/"


def test_public_showcase_seeds_recorded_evidence_and_blocks_writes(client, monkeypatch):
    monkeypatch.setattr(main, "SHOWCASE", True)
    main.seed_showcase()
    assert client.get("/api/settings").json()["showcase"]
    project, = client.get("/api/projects").json()
    assert project["source"] == "legacy-commerce"
    detail = get_detail(client, project)
    plan, = detail["plans"]
    assert plan["status"] == "verified"
    assert detail["job"]["state"] == "complete"
    assert [plan["report"][phase]["tests"]["passed"] for phase in ("before", "after")] == [4, 4]
    assert client.get(f"/api/plans/{plan['id']}/export/patch").status_code == 200
    assert client.post("/api/projects", json={"kind": "demo", "source": "legacy-utilities"}).status_code == 405
    assert client.post(f"/api/plans/{plan['id']}/apply").status_code == 405
    assert client.delete(f"/api/projects/{project['id']}").status_code == 405


def import_demo(client, slug="legacy-commerce"):
    response = client.post("/api/projects", json={"kind": "demo", "source": slug})
    assert response.status_code == 201, response.text
    return response.json()


def get_detail(client, project):
    return client.get(f"/api/projects/{project['id']}").json()


def make_demo_plan(client, project):
    detail = get_detail(client, project)
    issue = next(item for item in detail["analysis"]["findings"] if item["rule"] == "legacy-buffer")
    response = client.post(f"/api/projects/{project['id']}/plans", json={
        "path": issue["path"], "finding_id": issue["id"], "demo": True,
    })
    assert response.status_code == 201, response.text
    return response.json(), issue


def verified_check():
    return {"checks": [{"phase": "test", "state": "passed", "exit_code": 0, "seconds": 0.1, "log": "# pass 4"}],
            "audit": {"total": 0}, "advisories": {}, "outdated": {}, "tests": {"total": 4, "passed": 4, "failed": 0, "skipped": 0},
            "coverage": None, "reason": None}


@pytest.mark.parametrize("value", ["../x.js", "src/../x.js", "C:/x.js", "//host/foo", "src\\x.js", "a/.env.example", "COM1.js", "foo.js."])
def test_invalid_paths(tmp_path, value):
    with pytest.raises(workspace.WorkspaceError):
        workspace.safe_file(tmp_path, value)


@pytest.mark.parametrize("url", ["https://github.com.evil.test/user/project", "http://github.com/user/project",
                                 "https://github.com/user/project?x=1", "https://github.com/user/..",
                                 "https://name@github.com/user/project"])
def test_disallow_untrusted_github_url(client, url):
    assert client.post("/api/projects", json={"kind": "github", "source": url}).status_code == 400
    assert client.get("/api/projects").json() == []


def test_local_import_leaves_original_intact(client, tmp_path, monkeypatch):
    source = tmp_path / "inputs" / "repository"
    source.mkdir(parents=True)
    workspace.git(source, "init", "-b", "main")
    (source / "index.js").write_text("module.exports = () => 2;\n", encoding="utf-8")
    (source / ".env").write_text("TOKEN=private", encoding="utf-8")
    (source / "bundle.min.js").write_text("module.exports=0", encoding="utf-8")
    workspace.git(source, "add", "index.js")
    workspace.git(source, "commit", "-m", "init")
    monkeypatch.setenv("MODERNIZE_IMPORT_ROOT", str(source.parent))
    response = client.post("/api/projects", json={"kind": "local", "source": "repository"})
    assert response.status_code == 201, response.text
    imported = response.json()
    assert imported["branch"] == "main"
    assert get_detail(client, imported)["analysis"]["files"] == [{"path": "index.js", "bytes": (source / "index.js").stat().st_size}]
    assert client.delete(f"/api/projects/{imported['id']}").status_code == 204
    assert (source / ".env").read_text() == "TOKEN=private"
    assert (source / "index.js").is_file()
    assert client.post("/api/projects", json={"kind": "local", "source": str(tmp_path)}).status_code == 400
    assert client.post("/api/projects", json={"kind": "local", "source": "missing"}).status_code == 400


def test_parse_exports_and_redact_credentials():
    source = """import item from './file.js';
export { item as other } from './file.js';
export const fn = () => item;
module.exports.parse = fn;
const clientSecret = 'sample-local-credential';
var value = new Buffer('hi');
"""
    imports, symbols, findings = inspect("index.js", source)
    assert imports == [("./file.js", 1), ("./file.js", 2)]
    assert {"fn", "other", "parse"} == {symbol["name"] for symbol in symbols if symbol["exported"]}
    assert {finding["rule"] for finding in findings} == {"legacy-buffer", "legacy-var", "potential-secret"}
    assert next(item for item in findings if item["rule"] == "potential-secret")["line"] == 5
    assert "sample-local-credential" not in json.dumps(findings)
    assert "sample-local-credential" not in workspace.redact(source)


def test_real_demo_graph_cycles_and_impact(client):
    imported = import_demo(client)
    graph = get_detail(client, imported)["analysis"]
    assert len(graph["nodes"]) == 12
    assert {"src/utils/pricing.js", "src/utils/region.js"} in [set(cycle) for cycle in graph["cycles"]]
    assert any(edge["circular"] and edge["source"] == "src/utils/pricing.js" for edge in graph["edges"])
    assert {"express", "npm"} <= set(graph["technologies"])
    result = client.get(f"/api/projects/{imported['id']}/impact", params={"path": "src/utils/reference.js"}).json()
    assert result == impact(graph, "src/utils/reference.js")
    assert "src/server.js" in result["transitive"] and "src/services/orders.js" in result["incoming"]
    response = client.get(f"/api/projects/{imported['id']}/source", params={"path": "../package.json"})
    assert response.status_code == 400
    assert client.get(f"/api/projects/{imported['id']}/source", params={"path": "src/utils/reference.js"}).json()["content"].count("new Buffer") == 1


def test_root_test_file_is_recognized(tmp_path):
    (tmp_path / "index.js").write_text("module.exports = 1;", encoding="utf-8")
    (tmp_path / "test.js").write_text("require('./index');", encoding="utf-8")
    result = analyze(tmp_path)
    assert result["has_tests"]
    assert next(node for node in result["nodes"] if node["id"] == "test.js")["test"]
    assert all(item["rule"] != "missing-tests" for item in result["findings"])
    with pytest.raises(agent.AgentError, match="regression tests"):
        agent.permitted(tmp_path, "test.js")


def test_missing_tests_found(tmp_path):
    (tmp_path / "entry.cjs").write_text("module.exports = 1;", encoding="utf-8")
    report = analyze(tmp_path)
    assert not report["has_tests"]
    assert report["findings"][0]["rule"] == "missing-tests"


def test_model_schema_rejects_extra_keys():
    with pytest.raises(ValidationError):
        agent.Patch.model_validate_json('{"explanation":"Replace constructor","edits":[{"path":"a.js","content":"a()", "command":"npm test"}]}')
    with pytest.raises(ValidationError):
        agent.Plan.model_validate_json('{"risk":"severe","affected_files":[]}')


def test_ollama_schema_api_omits_credential_files(client, monkeypatch):
    project = import_demo(client, "legacy-utilities")
    root = main.path_for(get_detail(client, project))
    (root / "src" / "index.js").write_text("const apiKey = 'example-sensitive-value';", encoding="utf-8")
    submitted = []
    actual_client = agent.httpx.Client

    def mock_chat(request):
        payload = json.loads(request.content)
        submitted.append(payload)
        draft = {"problem": "An obsolete Buffer API is used.", "solution": "Replace it with Buffer.from.",
                 "affected_files": ["src/format.js"], "risk": "low", "reasoning": "String encoding is preserved.",
                 "benefits": ["Uses the stable API"], "verification": "Run the existing test suite."}
        return agent.httpx.Response(200, json={"message": {"content": json.dumps(draft)}})

    monkeypatch.setattr(agent.httpx, "Client", lambda **options: actual_client(
        transport=agent.httpx.MockTransport(mock_chat), **options))
    response = client.post(f"/api/projects/{project['id']}/plans", json={
        "request": "Modernize the utility's formatter.", "path": "src/format.js"})
    assert response.status_code == 201, response.text
    assert response.json()["engine"] == "ollama"
    assert submitted[0]["format"]["additionalProperties"] is False
    assert "src/index.js" not in json.loads(submitted[0]["messages"][1]["content"])["source"]
    assert "example-sensitive-value" not in json.dumps(submitted)


def test_gemini_generates_plan_and_patch_without_exposing_key(client, monkeypatch):
    project = import_demo(client, "legacy-utilities")
    path = "src/format.js"
    source = (main.path_for(get_detail(client, project)) / path).read_bytes().decode()
    key = "fake-gemini-credential"
    monkeypatch.setenv("MODERNIZE_AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", key)
    real_client = agent.httpx.Client
    payloads = []

    def google(request):
        if request.url.host == "127.0.0.1" and request.url.path == "/api/tags":
            return agent.httpx.Response(200, json={"models": []})
        assert request.url.host == "generativelanguage.googleapis.com"
        assert "gemini-3.1-flash-lite:generateContent" in request.url.path
        assert request.headers["x-goog-api-key"] == key
        payload = json.loads(request.content)
        assert key not in json.dumps(payload)
        schema = payload["generationConfig"]["responseJsonSchema"]
        payloads.append(schema)
        if "affected_files" in schema["properties"]:
            output = {"problem": "Legacy Buffer API", "solution": "Replace the constructor with Buffer.from.",
                      "affected_files": [path], "risk": "low", "reasoning": "The input is a string.",
                      "benefits": ["Keeps the same encoding"], "verification": "Run the existing tests."}
        else:
            assert schema["properties"]["edits"]["items"]["properties"]["path"]["type"] == "string"
            output = {"explanation": "Preserve the existing encoding.",
                      "edits": [{"path": path, "content": source.replace("new Buffer", "Buffer.from", 1)}]}
        return agent.httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {
            "parts": [{"text": json.dumps(output)}],
        }}]})

    monkeypatch.setattr(agent.httpx, "Client", lambda **options: real_client(
        transport=agent.httpx.MockTransport(google), **options))
    status = client.get("/api/settings")
    assert status.json()["ai"]["provider"] == "gemini"
    assert key not in status.text
    draft = client.post(f"/api/projects/{project['id']}/plans", json={"path": path})
    assert draft.status_code == 201, draft.text
    assert draft.json()["engine"] == "gemini"
    patch = client.post(f"/api/plans/{draft.json()['id']}/approve")
    assert patch.status_code == 200, patch.text
    assert patch.json()["status"] == "ready"
    assert "Buffer.from" in patch.json()["changes"][0]["modified"]
    assert len(payloads) == 2


def test_unscoped_context_search_prioritizes_relevant_code(tmp_path):
    (tmp_path / "a.js").write_text("const count = 42;", encoding="utf-8")
    (tmp_path / "b.js").write_text("function encodeReference() {}", encoding="utf-8")
    (tmp_path / "reference.js").write_text("const apiKey = 'known-sensitive-value';", encoding="utf-8")
    assert agent.search_code(tmp_path, ["a.js", "b.js", "reference.js"], "Modernize encodeReference", limit=1) == ["b.js"]


def test_patch_rejects_invalid_js_protected_files_and_scope(tmp_path):
    (tmp_path / "index.js").write_text("let n = 1;", encoding="utf-8")
    (tmp_path / "index.test.js").write_text("let n = 1;", encoding="utf-8")
    for path, content, allowed in [
        ("index.js", "const = ;", ["index.js"]), ("index.js", "let n = 2;", []),
        ("index.test.js", "let n = 2;", ["index.test.js"]), ("foo.js", "let n = 2;", ["foo.js"]),
        ("index.js", "const password = 'sensitive-text';", ["index.js"]),
    ]:
        patch = agent.Patch(explanation="Change the selected file", edits=[agent.Edit(path=path, content=content)])
        with pytest.raises(agent.AgentError):
            agent.validate_patch(tmp_path, patch, allowed)


def test_dependency_patch_requires_lockfile_and_preserves_scripts(tmp_path):
    path = tmp_path / "package.json"
    path.write_text('{"scripts":{"test":"node --test"},"dependencies":{"example":"1.0.0"}}', encoding="utf-8")
    for content in ['{"scripts":{"test":"true"},"dependencies":{"example":"1.0.0"}}',
                    '{"scripts":{"test":"node --test"},"dependencies":{"example":"2.0.0"}}']:
        with pytest.raises(agent.AgentError):
            agent.validate_patch(tmp_path, agent.Patch(explanation="Change dependency versions",
                                 edits=[agent.Edit(path="package.json", content=content)]), ["package.json"])


def test_windows_per_user_docker_without_current_path(tmp_path, monkeypatch):
    executable = tmp_path / "Programs/DockerDesktop/resources/bin/docker.exe"
    executable.parent.mkdir(parents=True)
    executable.touch()
    monkeypatch.setattr(execution.sys, "platform", "win32")
    monkeypatch.setattr(execution.shutil, "which", lambda _: None)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert execution.docker_command() == str(executable)
    assert container_args("modernize-test", tmp_path)[0] == str(executable)


def test_docker_restrictions_and_install_metadata(tmp_path):
    args = container_args("modernize-test", tmp_path, cache="example-cache")
    assert any(value.startswith("/work:rw,exec,") for value in args)
    assert any(value.startswith("/work:rw,noexec,") for value in container_args(
        "modernize-audit", tmp_path, network="bridge"))
    assert "NPM_CONFIG_CACHE=/tmp/cache" in container_args("modernize-audit", tmp_path, network="bridge")
    assert "NPM_CONFIG_CACHE=/home/node/cache" in container_args(
        "modernize-install", tmp_path, network="bridge", cache="example-cache")
    for flag, expected in {"--user": "1000:1000", "--cpus": "2", "--memory": "768m", "--pids-limit": "128",
                           "--network": "none", "--cap-drop": "ALL", "--security-opt": "no-new-privileges:true"}.items():
        assert args[args.index(flag) + 1] == expected
    assert "--read-only" in args and "--privileged" not in args and not any("docker.sock" in arg for arg in args)
    assert all("readonly" in args[i + 1] for i, arg in enumerate(args) if arg == "--mount")
    for package in [{"workspaces": ["app"]}, {"dependencies": {"a": "file:../a"}}, {"dependencies": {"a": "git+https://example.org/a"}}]:
        with pytest.raises(workspace.WorkspaceError):
            registry_manifest(package)
    with pytest.raises(workspace.WorkspaceError):
        registry_lock({"lockfileVersion": 3, "packages": {"node_modules/x": {"resolved": "https://example.org/a.tgz"}}})


def test_verification_statuses():
    before = verified_check()
    after = verified_check()
    assert compare(before, after, True)["status"] == "verified"
    assert compare(before, after, False)["status"] == "incomplete"
    after["tests"] = None
    assert compare(before, after, True)["status"] == "incomplete"
    after["checks"][0]["state"] = "failed"
    result = compare(before, after, True)
    assert result["status"] == "failed" and result["regressions"] == ["test"]
    before["checks"][0]["state"] = "failed"
    assert compare(before, after, True)["still_failing"] == ["test"]
    assert parse_test_counts("# tests 4\n# pass 3\n# fail 1\n# skipped 0") == {"total": 4, "passed": 3, "failed": 1, "skipped": 0}
    assert line_coverage("File | % Stmts | % Branch | % Funcs | % Lines\nAll files | 95 | 82.3 | 100 | 94.27") == 94.27
    assert line_coverage("# file | % line | % branch | % funcs\n# all files | 96.10 | 90 | 100") == 96.1
    assert line_coverage("Coverage unavailable") is None


def test_missing_npm_lock_is_resolved_once_for_both_snapshots(client, monkeypatch):
    project = import_demo(client, "legacy-utilities")
    root = main.path_for(get_detail(client, project))
    package = workspace.manifest(root)
    package["devDependencies"] = {"example": "^1.0.0"}
    (root / "package.json").write_text(json.dumps(package), encoding="utf-8")
    workspace.git(root, "add", "package.json")
    workspace.git(root, "commit", "-m", "Add dependency without npm lockfile")
    lock = {"lockfileVersion": 3, "packages": {}}
    resolved = []
    runs = []

    def resolve(path, manifest, prior, _emit):
        assert path == root and manifest["devDependencies"] == {"example": "^1.0.0"}
        assert prior is None
        resolved.append(True)
        return lock

    def verify(path, _emit, *, generated_lock):
        assert path == root and generated_lock is lock
        assert not (path / "package-lock.json").exists()
        runs.append(True)
        return {**verified_check(), "lockfile_origin": "generated-for-verification"}

    monkeypatch.setattr(execution, "resolve_lock", resolve)
    monkeypatch.setattr(main, "verify", verify)
    monkeypatch.setattr(main, "docker_available", lambda: True)
    draft, _ = make_demo_plan(client, project)
    route = f"/api/plans/{draft['id']}"
    assert client.post(route + "/approve").status_code == 200
    job = client.post(route + "/apply").json()
    assert "Verification verified" in client.get(f"/api/jobs/{job['id']}/events").text
    assert len(resolved) == 1 and len(runs) == 2
    assert not (root / "package-lock.json").exists()


def test_api_guards_approval_and_requires_docker(client, monkeypatch):
    monkeypatch.setattr(main, "docker_available", lambda: False)
    project = import_demo(client, "legacy-utilities")
    draft, issue = make_demo_plan(client, project)
    base = f"/api/plans/{draft['id']}"
    assert client.post(base + "/apply").status_code == 409
    approved = client.post(base + "/approve").json()
    assert approved["status"] == "ready"
    assert approved["changes"][0]["path"] == issue["path"]
    assert client.post(base + "/apply").status_code == 503
    assert client.post(base + "/reject").json()["status"] == "rejected"
    assert client.post(base + "/approve").status_code == 409
    assert client.post("/api/projects", headers={"Origin": "https://example.com"},
                       json={"kind": "demo", "source": "legacy-utilities"}).status_code == 403


def test_patch_commit_report_exports_and_rollback_with_controlled_verification(client, monkeypatch, tmp_path):
    def fixture_verification(root, emit, **_options):
        emit("Running test")
        assert (root / "test" / "orders.test.js").is_file()
        return verified_check()

    monkeypatch.setattr(main, "docker_available", lambda: True)
    monkeypatch.setattr(main, "verify", fixture_verification)
    project = import_demo(client)
    draft, issue = make_demo_plan(client, project)
    api = f"/api/plans/{draft['id']}"
    approved = client.post(api + "/approve")
    assert approved.status_code == 200, approved.text
    workspace_path = main.path_for(get_detail(client, project))
    original = (workspace_path / issue["path"]).read_bytes()
    clone = tmp_path / "patch-target"
    shutil.copytree(workspace_path, clone)
    applied = client.post(api + "/apply")
    assert applied.status_code == 202, applied.text
    stream = client.get("/api/jobs/" + applied.json()["id"] + "/events")
    assert stream.status_code == 200 and "Verification verified" in stream.text
    current = get_detail(client, project)
    assert current["active_plan"] == draft["id"]
    assert b"Buffer.from('ORD:')" in (workspace_path / issue["path"]).read_bytes()
    assert issue["id"] in {item["id"] for item in client.get(api + "/export/json").json()["resolved"]}
    patch = tmp_path / "export.patch"
    patch.write_bytes(client.get(api + "/export/patch").content)
    workspace.git(clone, "apply", "--check", str(patch))
    assert client.get(api + "/export/archive").content.startswith(b"PK")
    assert "## Checks" in client.get(api + "/export/markdown").text
    assert client.post(api + "/rollback").json()["status"] == "rolled_back"
    assert (workspace_path / issue["path"]).read_bytes() == original
    assert client.get(api + "/export/patch").status_code == 409


def test_correction_attempts_are_bounded(client, monkeypatch):
    project = import_demo(client, "legacy-utilities")
    root = main.path_for(get_detail(client, project))
    path = "src/format.js"
    original = (root / path).read_bytes().decode()
    attempts = []

    def fake_model(schema, _task, payload):
        if schema is agent.Plan:
            return agent.Plan(problem="Legacy Buffer constructor usage", solution="Use the stable Buffer.from API.",
                              affected_files=[path], risk="low", reasoning="The input is a string.",
                              benefits=["Preserve encoding"], verification="Run existing tests.")
        attempts.append(payload["verification_feedback"])
        change = original.replace("new Buffer", "Buffer.from", 1) + f"\n// Attempt {len(attempts)}\n"
        return agent.Patch(explanation="Replace the constructor and preserve encoding.",
                           edits=[agent.Edit(path=path, content=change)])

    def failing_after_patch(worktree, _emit):
        result = verified_check()
        if "Buffer.from" in (worktree / path).read_text():
            result["checks"][0].update(state="failed", exit_code=1)
            result["tests"].update(passed=3, failed=1)
        return result

    monkeypatch.setattr(agent, "ask", fake_model)
    monkeypatch.setattr(main, "verify", failing_after_patch)
    monkeypatch.setattr(main, "docker_available", lambda: True)
    draft = client.post(f"/api/projects/{project['id']}/plans", json={"path": path})
    assert draft.status_code == 201, draft.text
    route = f"/api/plans/{draft.json()['id']}"
    assert client.post(route + "/approve").status_code == 200
    job = client.post(route + "/apply").json()
    assert "Verification failed" in client.get(f"/api/jobs/{job['id']}/events").text
    report = client.get(route + "/export/json").json()
    assert report["status"] == "failed" and len(report["attempts"]) == 3
    assert attempts[0] is None and len(attempts) == 3 and all(attempts[1:])
    assert client.get(route + "/export/patch").status_code == 409
    assert client.post(route + "/rollback").status_code == 200
    assert (root / path).read_bytes().decode() == original


@pytest.mark.skipif(os.getenv("MODERNIZE_RUN_DOCKER") != "1", reason="Enable with MODERNIZE_RUN_DOCKER=1")
@pytest.mark.parametrize("slug", ["legacy-utilities", "legacy-commerce"])
def test_live_docker(client, slug):
    project = import_demo(client, slug)
    draft, _ = make_demo_plan(client, project)
    route = f"/api/plans/{draft['id']}"
    assert client.post(route + "/approve").status_code == 200
    started = client.post(route + "/apply")
    assert started.status_code == 202, started.text
    update = client.get("/api/jobs/" + started.json()["id"] + "/events")
    assert "Verification verified" in update.text
    report = client.get(route + "/export/json").json()
    assert report["before"]["tests"]["passed"] == report["after"]["tests"]["passed"] > 0
    assert client.post(route + "/rollback").json()["status"] == "rolled_back"


@pytest.mark.skipif(os.getenv("MODERNIZE_RUN_GITHUB") != "1", reason="Enable with MODERNIZE_RUN_GITHUB=1")
def test_live_github(client):
    response = client.post("/api/projects", json={"kind": "github", "source": "https://github.com/jonschlinkert/is-number"})
    assert response.status_code == 201, response.text
    project = response.json()
    assert project["origin_commit"] and project["branch"] != "unknown"
    assert "index.js" in {node["id"] for node in get_detail(client, project)["analysis"]["nodes"]}
