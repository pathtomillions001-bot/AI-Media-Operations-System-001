# Neuro Documentary AI

A foundation for a responsible, high-quality AI documentary production system focused on history, geopolitics and world affairs. This repository currently implements **Phase 1 only**: application infrastructure, system dashboard, provider routing and a minimal LangGraph workflow. It does not research, write, generate or publish documentaries yet.

## Phase 1 capabilities

- Async FastAPI API with live/readiness checks, versioned operational endpoints and request IDs.
- Next.js dashboard that reads actual API, PostgreSQL, Redis, provider and activity state; manual provider and workflow tests are interactive.
- PostgreSQL models and an Alembic migration for workflow runs, privacy-aware AI request metadata and audit events.
- Redis connectivity checks for future cache and task infrastructure.
- A provider-neutral AI interface with the OpenAI Responses API as the default primary provider and Ollama's stateless OpenAI-compatible Chat Completions endpoint as the configurable fallback.
- Bounded retries, explicit failure classification, schema-validated structured output and deterministic mocked tests.
- An executable LangGraph foundation workflow. Graph state itself is in-memory in this phase; successful runs and operational metadata are persisted separately.
- Local Docker Compose services and separate Railway-ready API/web container configurations.

No OpenAI key or running Ollama service is needed to start the API or execute the automated test suite. Live provider tests require the configured provider credentials/service. Real PostgreSQL, Redis and Docker integration require Docker Engine because these services are not installed in this workspace.

## Technology

- Python 3.11+ (container image: Python 3.12), FastAPI, Pydantic Settings, SQLAlchemy async, Alembic, PostgreSQL, Redis, LangGraph.
- Next.js 16, React 19 and TypeScript 5.9.
- Docker Compose for local development; Railway configuration for separate API and web services.

Direct dependencies are pinned in `apps/api/requirements.txt` and `apps/web/package.json`; resolved Python and npm lockfiles pin transitive dependencies.

## Project structure

```text
apps/
  api/
    app/
      api/routes/       # versioned API and public health endpoints
      core/             # settings, safe structured logs and admin protection
      database/         # async engine/session lifecycle
      models/           # workflow, AI request and audit tables
      orchestration/    # LangGraph foundation workflow
      schemas/          # validated API contracts
      services/llm/      # provider interface, adapters, router and health registry
      services/         # readiness and privacy-aware activity persistence
    alembic/            # versioned migrations
    tests/              # pytest suite (mocked providers, SQLite test DB)
  web/
    app/                # dashboard, login and server-side API proxy
    components/         # responsive dashboard and access form
    lib/                # types, backend API client and signed dashboard sessions
    tests/               # Vitest / Testing Library
    Dockerfile
infrastructure/railway/  # separate API and web Railway service configs
docs/                   # setup, architecture, provider and operations guides
scripts/verify.sh       # repeatable local quality gate
docker-compose.yml
.env.example
```

## Local Docker development

1. Install Docker Engine and the Docker Compose plugin.
2. Copy the local example and review it:

   ```bash
   cp .env.example .env
   ```

   The example values are development-only. Change them before using any shared or hosted environment.
3. Start the complete local stack:

   ```bash
   docker compose up --build
   ```

   Compose starts PostgreSQL and Redis, waits for their health checks, runs `alembic upgrade head` as a one-shot migration service, then starts the API and web dashboard. It does not start or download an Ollama model.
4. Open `http://localhost:3000`. The API is at `http://localhost:8000`; Swagger UI is available at `http://localhost:8000/docs` in development.
5. Stop services with `Ctrl+C`, or run `docker compose down`. PostgreSQL data is kept in the named `postgres_data` volume; `docker compose down -v` removes that local database volume.

The API image exposes `/health/live`; `/health/ready` returns `503` until both PostgreSQL and Redis respond. These public health checks intentionally return only a minimal status. Operational `/api/v1/*` routes require the `X-Admin-Token` header when `ADMIN_API_TOKEN` is configured. The Next.js server-side proxy attaches the token without exposing it to browser JavaScript.

## Run services without Docker

You need a reachable PostgreSQL database and Redis instance. From the repository root:

```bash
cp .env.example .env
# Edit DATABASE_URL to a local/reachable PostgreSQL host and REDIS_URL to your Redis URL.

python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r apps/api/requirements-dev.lock
python -m alembic -c apps/api/alembic.ini upgrade head
uvicorn app.main:app --app-dir apps/api --host 0.0.0.0 --port 8000
```

In another terminal:

```bash
cd apps/web
cp .env.example .env.local
# Verify ADMIN_API_TOKEN matches the value in the root .env file.
npm ci
npm run dev -- --hostname 0.0.0.0 --port 3000
```

When running the web app directly on the host, its server-only `BACKEND_API_URL` defaults to `http://127.0.0.1:8000`; the browser itself uses only same-origin `/api/backend/*` requests. For Compose, `BACKEND_API_URL=http://api:8000` is set inside the web container.

## Environment and providers

See [Environment setup](docs/ENVIRONMENT_SETUP.md) for every setting and [AI provider setup](docs/AI_PROVIDER_SETUP.md) for credentials, endpoints and test behavior.

Key variables:

- `DATABASE_URL`, `REDIS_URL`
- `ADMIN_API_TOKEN` — at least 32 characters in production; shared by API and server-only web proxy.
- `LLM_PRIMARY_PROVIDER=openai`, `LLM_FALLBACK_PROVIDER=ollama`, `LLM_FALLBACK_ENABLED=true`
- `OPENAI_API_KEY`, `OPENAI_MODEL`, optional `OPENAI_BASE_URL`
- `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, optional `OLLAMA_API_KEY`
- `LLM_REQUEST_TIMEOUT`, `LLM_MAX_RETRIES`, `LLM_RETRY_BACKOFF_SECONDS`
- In production, also set `DASHBOARD_ACCESS_PASSWORD` and a random `SESSION_SECRET` of at least 32 characters for the web dashboard's signed, HTTP-only session cookie.

Empty provider credentials/models mean “not configured”; the application does not make an AI request at startup. Models are not downloaded automatically.

## Migrations

Development Compose runs the explicit Alembic migration service before the API starts. For a manually managed database, apply migrations from the repository root:

```bash
python -m alembic -c apps/api/alembic.ini upgrade head
```

Do not create or recreate production tables from application startup. Railway's API service config uses a pre-deploy Alembic command; see [Railway deployment preparation](docs/RAILWAY_DEPLOYMENT.md).

## Run tests and quality checks

```bash
# Backend: deterministic, no paid provider calls; SQLite for DB integration tests and a fake Redis client
.venv/bin/pytest -q
.venv/bin/ruff check apps/api/app apps/api/tests
.venv/bin/ruff format --check apps/api/app apps/api/tests
.venv/bin/mypy apps/api/app

# Frontend
cd apps/web
npm ci
npm test
npm run typecheck
npm run lint
npm run build
```

Or run `scripts/verify.sh` after installing both dependency sets. The ordinary test suite mocks provider calls. It does not claim that OpenAI/Ollama are reachable, and it does not substitute SQLite/fake Redis tests for a live PostgreSQL/Redis/Docker check.

## Test providers and LangGraph

With the stack running and `.env` configured:

- Use the dashboard's **Send test request** action or `POST /api/v1/providers/test/openai` / `POST /api/v1/providers/test/ollama` with `X-Admin-Token: $ADMIN_API_TOKEN`. Each action performs a small live generation request; provider status is not inferred from configuration alone.
- Use the dashboard's **Run foundation test** action or `POST /api/v1/orchestration/test` with a JSON body such as `{"task":"Return a short test acknowledgement."}` and the admin header.
- `GET /api/v1/providers` and `GET /api/v1/system/overview` show configuration and last known operational state; neither triggers AI calls.

The UI identifies the other navigation destinations as later-phase modules; they are not active features.

## Railway preparation

Deploy `apps/api/Dockerfile` and `apps/web/Dockerfile` as separate Railway services using the configs in `infrastructure/railway/`. Provision Railway PostgreSQL and Redis, configure private service networking, set the required environment variables, and keep operational routes behind the admin token. Use S3-compatible object storage for future media; the containers' writable filesystem is ephemeral and is not suitable for video assets. No live deployment has been performed from this repository.

See [Architecture](docs/ARCHITECTURE.md), [Phase 1 implementation record](docs/PHASE_1_IMPLEMENTATION.md), and [Troubleshooting](docs/TROUBLESHOOTING.md) for implementation decisions and limitations.
