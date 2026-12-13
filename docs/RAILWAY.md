# Railway deployment runbook

Deploy the full stack to Railway (railway.app) instead of the laptop. The repo is
Dockerfile-first: each service builds from its own directory, and `railway.json`
inside each service directory carries the start command and health checks.

## Architecture on Railway

| Service | Root directory | Dockerfile | Notes |
|---|---|---|---|
| PostgreSQL | Railway plugin | — | Managed database |
| Redis | Railway plugin | — | Cache + queues |
| api | `apps/api` | `apps/api/Dockerfile` | Runs `alembic upgrade head` then uvicorn (`railway.json`) |
| web | `apps/web` | `apps/web/Dockerfile` | Next.js production standalone; proxies to api |

The api service must mount a **volume at `/data`** (visual, audio, video and shorts
storage roots all live under `/data/…`).

## Service settings

### api

- **Root Directory:** `apps/api` (Railway auto-detects the Dockerfile and `railway.json`)
- **Start command / healthcheck:** taken from `apps/api/railway.json`
  (`alembic upgrade head && uvicorn …`, health path `/health/ready`)
- **Volume:** create a volume mounted at `/data`
- **Networking:** expose the port Railway assigns (it listens on `$PORT`, default 8000).
  Keep the public domain **off**; copy the **Private URL** for the web service.

### web

- **Root Directory:** `apps/web`
- **Healthcheck:** `/login` (from `apps/web/railway.json`)
- **Networking:** expose the port, **Generate Domain** → this is the app URL.

## Environment variables

Set these in each service's Variables tab (no `.env` file on Railway).

### api

| Variable | Value |
|---|---|
| `ENVIRONMENT` | `production` |
| `ADMIN_API_TOKEN` | fresh 40-char random string |
| `DATABASE_URL` | from the Postgres plugin: change `postgresql://` → `postgresql+asyncpg://` and append `?ssl=require` |
| `REDIS_URL` | from the Redis plugin |
| `CORS_ORIGINS` | the web public URL (https) |
| `LLM_PRIMARY_PROVIDER` | `openai` |
| `OPENAI_API_KEY` | ChatGPT key (Tier 2) — or a Gemini key with `OPENAI_BASE_URL` (see below) |
| `LLM_SECONDARY_PROVIDER` | `gemini` |
| `GEMINI_API_KEY` | Gemini API key (aistudio.google.com/apikey) |
| `GEMINI_MODEL` | e.g. `gemini-2.5-flash` |
| `LLM_FALLBACK_PROVIDER` | `none` (Ollama is unreachable from Railway) |
| `AUDIO_WORKER_ENABLED` / `VIDEO_WORKER_ENABLED` / `SHORTS_WORKER_ENABLED` | `true` when testing those stages |
| `PUBLISHING_WORKER_ENABLED` / `ANALYTICS_WORKER_ENABLED` | `true` for publish + analytics acceptance |

Gemini-as-primary alternative (zero-code): `LLM_PRIMARY_PROVIDER=openai`,
`OPENAI_API_KEY=<gemini key>`, `OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai`,
`OPENAI_MODEL=<model>`.

### web

| Variable | Value |
|---|---|
| `BACKEND_API_URL` | api service **Private URL** (Railway dashboard → api → Networking) |
| `ADMIN_API_TOKEN` | same value as api |
| `DASHBOARD_ACCESS_PASSWORD` | chosen password — production forces login, empty is not allowed |
| `SESSION_SECRET` | second 40-char random string (≥32 chars) |

Later, for publishing/analytics acceptance: `PUBLISHING_PUBLIC_BASE_URL` = web public
URL, plus platform OAuth keys and `YOUTUBE_DATA_API_KEY` / `TAVILY_API_KEY` as needed.

## Verification checklist

1. Build logs: api image builds (pip from `requirements.lock`, ffmpeg present).
2. api logs: `alembic upgrade head` runs, no traceback.
3. `https://<api-private-or-public>/health/ready` → `{"status":"ready"}`.
4. Web URL → login page renders → sign in with `DASHBOARD_ACCESS_PASSWORD`.
5. Dashboard: Backend API / PostgreSQL / Redis cards green.
6. Dashboard → provider card → **Send test request** → green (chain badge shows
   `openai → gemini → none` style routing).
7. Walk Research → Scripts → Visuals → Audio → Video → Shorts; files persist under
   the `/data` volume across deploys.
8. Acceptance: one real publish (HTTPS URL satisfies OAuth callbacks) + one analytics sync.

## Notes

- Railway sets `$PORT`; both containers honour it.
- The web container runs `NODE_ENV=production`, which forces dashboard login —
  the auth secrets above are mandatory.
- Costs are usage-based; stop services when not testing to pause most charges.
