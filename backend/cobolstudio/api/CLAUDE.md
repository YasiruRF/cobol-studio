# api/: FastAPI (Owner: Member 4)

- Routes are **thin**: validate the request model → call core/edgecase/ai → return the contract model. No business logic here.
- Request/response bodies come **only** from `cobolstudio.contracts.api` (and the models it references). Endpoint list lives in that module's docstring.
- All routes under `/api`. Errors → `ApiError` with an HTTP status, never a stack trace.
- Limits: request body ≤ 1 MB; interpreter `step_limit` enforced; EDGECASE `max_cases` enforced; per-run timeout.
- Run: `make dev-api`. Tests use `fastapi.testclient.TestClient`.
