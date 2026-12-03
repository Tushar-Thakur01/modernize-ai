# Architecture and security

```mermaid
flowchart LR
    UI[Next.js workspace] -->|REST and SSE| API[FastAPI]
    API --> DB[(SQLite)]
    API --> Snap[Isolated Git snapshots]
    Snap --> Parser[Tree-sitter JavaScript]
    Parser --> Graph[NetworkX graph and findings]
    Graph --> UI
    API -->|Scoped redacted context| Ollama[Local Ollama]
    API -->|Opt-in cloud requests| Gemini[Google Gemini API]
    API -->|Fixed execution phases| Docker[Restricted Linux containers]
    Docker -->|Exit codes and logs| API
```

The browser maps the server’s module and edge inventory with React Flow and Dagre. Source requests resolve against the selected snapshot. Monaco assets are copied to the frontend’s static directory during development and production builds.

SQLite stores project metadata, parser output, approved proposals, results, and job events. The application creates a new Git history for each imported snapshot, with the original GitHub branch and commit recorded when available. Local imports read a configured subtree and snapshot the current files. GitHub imports use a shallow HTTPS clone, with Git global configuration, credential prompts, redirects, hooks, submodule recursion, and checkout smudge helpers excluded from the import flow.

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Proposed: Approve plan and validate proposal
    Draft --> Rejected
    Proposed --> Rejected
    Proposed --> Running: Approve applying the reviewed patch
    Running --> Verified: Required checks and test evidence pass
    Running --> Failed: Checks fail or regressions are detected
    Running --> Incomplete: Required evidence is unavailable
    Running --> Proposed: Execution aborted and snapshot recovered
    Verified --> RolledBack
    Failed --> RolledBack
    Incomplete --> RolledBack
```

### Execution boundaries

- The UI and API bind to loopback. The API checks Host, Origin and cross-site mutation metadata. This is a local single-user application and assumes the OS user and Docker daemon are trusted.
- Imported source is excluded from the scope of host package installation, builds, and tests. Git performs snapshot operations locally. Docker receives read-only staged inputs without the original repository, Git internals, host credentials, or Docker socket.
- Containers run as UID/GID 1000, drop all capabilities, disallow new privileges, and use a read-only image, size-bounded tmpfs, two CPUs, 768 MB of RAM, and a PID cap of 128. The application times out each phase after 150 seconds and removes its named container.
- npm registry work uses Docker bridge networking, a stripped manifest and a validated registry-only v2/v3 lockfile. It runs only predefined npm metadata commands or `npm ci --ignore-scripts`. Registry DNS and HTTPS are required. Docker bridge egress is not controlled by a custom hostname firewall. Project scripts, including tests, run with Docker networking disabled, using cached dependencies and writable container-local scratch space.
- Git operations are confined to application-owned snapshots. Workspace deletion validates the resolved target and handles Windows read-only Git objects. Patch writes reject links, traversal, protected paths, invalid syntax, oversized diffs, and known credential patterns.
- Context preparation excludes source files with a recognized credential pattern. Source views and logs redact matching values. Downloads exclude recognized credential-containing archive files. Pattern matching is heuristic.
- The optional Gemini provider sends scoped prompts to Google's fixed API endpoint. It keeps its credential in the backend and omits raw execution logs from cloud correction requests.
- The model submits strict JSON. The app validates scope and output, preserves existing conventional test files and npm scripts, and limits correction to two attempts after failed verification. Corrections stay within the approved plan scope. The final reviewed diff and attempt evidence are retained.
- When the plan covers a manifest and its lockfile, Docker runs a fixed npm resolution command against staged metadata to generate the lockfile for review.
- Logs are capped and secret patterns are redacted. The application records exit codes and parses test counts only when a supported result format is observed. The evidence reflects this working tree’s test commands. Those commands can have limited coverage or produce misleading output.
- A completed verification compares static findings, described checks, and available npm advisory evidence. npm audit and outdated need network access and a compatible lockfile. Missing or unreadable measurements appear as unavailable. A failing check remains failed even if it also failed on the baseline. Coverage is reported only when a supported summary is present.
- The static graph builds edges from literal relative imports, re-exports, and CommonJS requires. Dynamic expressions, custom aliases, non-JavaScript assets, and runtime or platform-specific resolution can be missing. Tar archives, remote pushes, and cross-language rewrites are outside scope.
