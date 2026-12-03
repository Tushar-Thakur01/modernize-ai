# ModernizeAI

A local engineering workspace for understanding JavaScript repositories and evaluating targeted modernization changes. Import a public GitHub repository, a configured local Git workspace, or a bundled demo. Explore the dependency graph and the evidence behind findings, review a proposed patch, then compare baseline and post-change checks in isolated Docker containers.

[Open the live showcase](https://modernize-ai-showcase.onrender.com) to explore the Commerce dependency graph, source, patch, and recorded verification results. [Download the 1:45 walkthrough](demo-video/project-demo.mp4?raw=true) to watch the full workflow from import through Docker verification.

## What you can do

- Trace direct and transitive dependencies in an interactive graph and inspect the source behind each finding.
- Generate a scoped modernization plan with Ollama or Gemini, or follow a deterministic recipe in the bundled demos.
- Approve the plan, review the proposed diff, and explicitly approve running the patch in an isolated snapshot.
- Compare baseline and modified checks, export the verification evidence and verified patch, or roll back the snapshot.

## Quick start

Install Git, Python 3.12–3.14, and Node.js 22 or newer. Docker and Ollama are optional for repository import and static analysis. Use the commands from the repository root.

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm.cmd --prefix frontend ci
.\.venv\Scripts\python.exe scripts\start.py
```

### macOS and Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
.venv/bin/python scripts/start.py
```

Open [the repository workspace](http://127.0.0.1:3000). The API is available at [FastAPI Swagger UI](http://127.0.0.1:8000/docs). To start services separately, run `python -m uvicorn backend.modernize.main:app --host 127.0.0.1 --port 8000` from the root with the virtual environment active, then run `npm run dev` in `frontend`.

## Runtime setup

**Docker** · Install [Docker Desktop](https://docs.docker.com/get-started/get-docker/) for Windows or macOS, or a local [Docker Engine](https://docs.docker.com/engine/install/) for Linux. Start the engine and ensure Docker reports Linux containers. Windows Docker Desktop typically uses the [WSL 2 backend](https://docs.docker.com/desktop/features/wsl/). Run `docker info` and `docker pull node:22-bookworm-slim`. Open Settings in ModernizeAI and use **Refresh** after starting Docker.

**Ollama** · Install [Ollama](https://ollama.com/download) and run `ollama pull qwen2.5-coder:3b`. Start Ollama through its desktop app or with `ollama serve` if the API is inactive. The 3B model is the default for a laptop with a 4 GB GPU. Model memory usage depends on quantization, context and runtime settings. See [Ollama’s structured-output documentation](https://docs.ollama.com/capabilities/structured-outputs).

**Gemini** · Set `MODERNIZE_AI_PROVIDER=gemini` and `GEMINI_API_KEY` in your ignored root `.env` and start the app with the launcher. The default Gemini model is `gemini-3.1-flash-lite`. Use `MODERNIZE_GEMINI_MODEL` to select another model available to your Google AI Studio project. The launcher passes the file to FastAPI. For manual backend startup, append `--env-file .env` to the Uvicorn command. Keep the key in backend configuration.

Gemini sends selected source, findings and prompts to Google when you generate a plan or request a patch. Google may use free-tier content to improve its products. Use public or demo code with the free tier and Ollama for private code. Applying and verifying a generated patch still requires Docker. This checkout runs on loopback. Using the Gemini API requires internet access, and public hosting requires an authenticated deployment. See [Gemini pricing and data use](https://ai.google.dev/gemini-api/docs/pricing).

**Local import** · Set the directory containing repositories before starting the backend. The application copies eligible content from your current working tree, including untracked files. The original tree stays intact.

```powershell
$env:MODERNIZE_IMPORT_ROOT = 'D:\projects'
$env:MODERNIZE_MODEL = 'qwen2.5-coder:3b'
.\.venv\Scripts\python.exe scripts\start.py
```

```bash
export MODERNIZE_IMPORT_ROOT="$HOME/projects"
export MODERNIZE_MODEL="qwen2.5-coder:3b"
.venv/bin/python scripts/start.py
```

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `MODERNIZE_DATA` | `.data/` | Absolute or repository-relative local data directory |
| `MODERNIZE_IMPORT_ROOT` | Unset | Restricts local imports to a configured directory |
| `MODERNIZE_OLLAMA` | `http://127.0.0.1:11434` | Ollama loopback origin |
| `MODERNIZE_MODEL` | `qwen2.5-coder:3b` | Installed Ollama model |
| `MODERNIZE_AI_PROVIDER` | `ollama` | Set to `gemini` to use Google’s API |
| `MODERNIZE_GEMINI_MODEL` | `gemini-3.1-flash-lite` | Gemini model available to your API key |
| `GEMINI_API_KEY` | Unset | Server-side Google Gemini credential |
| `MODERNIZE_UI_ORIGIN` | Unset | Additional permitted frontend origin for alternate local setups |

[.env.example](.env.example) lists the settings. Use a root `.env` with the launcher or export the values in the backend shell. Run a single backend process per data directory.

## Demo walkthrough

1. Select **Load Commerce demo** in an empty workspace, or use **Import repository → Demo**. The Commerce Express API and the utility service use the same ingestion and parser code as other imports.
2. Open **Architecture**, select `src/utils/reference.js` in Commerce or `src/format.js` in Utilities, then choose **Findings → Deprecated Buffer constructor**. Inspect the source line and use the **Impact** view to see dependents.
3. Select **Plan modernization**, then choose **Use demo recipe**. The recipe confirms the AST shape before proposing a local, behavior-preserving change. To use Ollama, choose **Generate AI plan** instead.
4. Approve the plan. Review the exact change in Monaco or unified diff, then choose **Apply and verify**. This button requires Docker. The utility demo has no external dependencies and is the quickest execution walkthrough.
5. Follow **Execution** for before-and-after checks. Open **Reports** for findings, tests, advisories, available coverage, and evidence exports.
6. Export a verified Git patch or source archive from **Code changes**. Rollback restores the prior isolated Git commit while retaining the report. The app preserves the original repository and performs no remote pushes.

## Render showcase

The Render deployment starts a read-only Commerce workspace with a recorded Docker verification run, source inspection, patch review, and downloadable evidence. The workspace is rebuilt from the bundled demo at startup. The walkthrough video is available from the showcase header.

In the Render Dashboard, choose **New → Blueprint**, connect this GitHub repository, and select `main`. Render reads `render.yaml` and provisions one free Docker web service. Use the service URL after `/api/health` is ready. [Render Blueprints](https://render.com/docs/infrastructure-as-code)

## Architecture and checks

The Next.js UI uses Tailwind, React Flow, Dagre, Monaco, and Recharts. FastAPI coordinates Git snapshots, bounded Ollama requests, Docker execution, and SQLite persistence. Tree-sitter and NetworkX back deterministic JavaScript analysis. See [architecture and security](docs/architecture.md) and [API routes](docs/api.md).

```powershell
.\.venv\Scripts\python.exe -m pytest -q backend\tests
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend run typecheck
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend test
```

On macOS or Linux, use `.venv/bin/python` and `npm` in those commands. Set `MODERNIZE_BROWSER_CHANNEL` to an installed Playwright-supported browser channel when needed. Windows browser tests default to Chrome. On Linux or macOS with the default bundled Chromium, run `npx playwright install chromium` from `frontend`.

The backend suite exercises validation, import, parsing, cycles, impact, approval, real Git commits, rollback, export, and Docker argument construction. The API lifecycle test uses controlled verification results. The Playwright suite exercises the UI with a real demo snapshot and the actual API. Set `MODERNIZE_RUN_DOCKER=1` to run container integration tests after starting the engine and pulling the image. Set `MODERNIZE_RUN_GITHUB=1` to run the live public GitHub import test.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Frontend reports the local service is unreachable | Run the launcher and open 127.0.0.1:3000. The launcher detects a running ModernizeAI instance and reports any conflicting ports. |
| GitHub import fails | Check `git --version` and verify direct HTTPS access to the public repository. Redirected or authenticated clone URLs are outside scope. |
| Local import is disabled | Set `MODERNIZE_IMPORT_ROOT` in the backend’s shell and pick the root of a Git worktree under it. |
| AI planning is offline | Start Ollama, pull the configured model, and refresh Settings. Scope requests to a few small files. |
| Docker actions are disabled | Start a Linux Docker engine, run `docker info`, and refresh Settings. Use a local daemon with access to the application data directory. |
| Install fails | Check the lockfile, registry access, Docker resource limits, and compatibility with the Node 22 image. The installer skips lifecycle scripts. |
| Verification is incomplete | Check for conventional test files, a `test` script, recognized result output, and dependency audit availability for dependency changes. |

For approved patch verification on an npm project without a lockfile, ModernizeAI resolves dependencies once from the npm registry in Docker. It uses the temporary lockfile for both test runs. The import snapshot and exported source diff keep their original file scope.

## Scope and known limitations

The product targets single-package JavaScript and npm projects. It uses static relative-module resolution and supports eligible UTF-8 files up to 256 KB, 4,000 files, and a 64 MB snapshot. It currently skips generated files, symlinks, binaries, known sensitive names, and path forms outside its portable filename allowlist.

AI output depends on the installed model. Edits are scoped to approved JavaScript, new conventional test files, and root manifest or lockfile updates. Each patch can change up to six files and 350 diff lines. Monorepos, native install hooks, registry-specific dependencies, complex framework migration, and comprehensive secret detection are outside the supported workflow. See [runtime and security details](docs/architecture.md) for test-output and registry limits.
