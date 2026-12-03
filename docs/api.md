# API

The local FastAPI server listens at `http://127.0.0.1:8000`. The Next.js frontend proxies same-origin `/api` calls. Interactive API documentation is available in [Swagger UI](http://127.0.0.1:8000/docs), with the generated schema at [OpenAPI JSON](http://127.0.0.1:8000/openapi.json).

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Local service readiness |
| GET | `/api/settings` | Docker availability, active AI provider and model, and import settings |
| GET | `/api/demos` | Bundled demo IDs |
| GET | `/api/projects` | Previously imported projects |
| POST | `/api/projects` | Import and analyze a GitHub, local, or demo repository |
| GET | `/api/projects/{id}` | Project, analysis, plans, job, and npm inventory |
| DELETE | `/api/projects/{id}` | Remove an isolated project and its local records |
| GET | `/api/projects/{id}/source?path=...` | Read an eligible redacted text file |
| GET | `/api/projects/{id}/impact?path=...` | Incoming, outgoing, and transitive graph relationships |
| POST | `/api/projects/{id}/inventory` | Start Docker-isolated npm audit and outdated checks |
| POST | `/api/projects/{id}/plans` | Generate and persist a draft |
| POST | `/api/plans/{id}/approve` | Approve a draft and validate a patch proposal |
| POST | `/api/plans/{id}/reject` | Reject an unexecuted plan or patch |
| POST | `/api/plans/{id}/apply` | Apply an approved proposal after baseline checks |
| POST | `/api/plans/{id}/rollback` | Restore the Git commit preceding the active patch |
| GET | `/api/jobs/{id}/events` | Stream job state and timeline events as SSE |
| GET | `/api/plans/{id}/export/{kind}` | Download JSON, Markdown, or an active verified patch or archive |

Import payloads use `{"kind":"demo","source":"legacy-utilities"}`, `{"kind":"github","source":"https://github.com/owner/repository"}`, or `{"kind":"local","source":"relative-project-path"}`. Plan payloads accept optional `path`, `finding_id`, `request`, and `demo`. The deterministic recipe requires a matching demo finding. Plan approval returns a validated proposal with full diff context. Applying is a separate POST.

Job submissions return HTTP 202 and a job ID. Each SSE `data` message contains the current job, including `state`, ordered `events`, and an optional `error`. Terminal states are `complete` and `failed`. A completed job can contain a failed or incomplete verification report. Use the plan’s report status to determine the verification outcome.

Most validation errors return `400`, missing resources return `404`, and invalid workflow state returns `409`. Applying while the Docker daemon is unavailable returns `503`. Model unavailability or invalid model output is returned as an actionable validation message.
