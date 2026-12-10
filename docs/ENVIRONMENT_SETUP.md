# Environment setup

Copy `.env.example` to `.env` at the repository root for local Compose. `.env` is ignored by Git. Never commit live credentials.

## Variables

| Variable | Purpose |
|---|---|
| `ENVIRONMENT` | `development`, `test`, `staging`, or `production`. Production requires a strong admin API token. |
| `LOG_LEVEL` | Standard Python log level; application logs are JSON and metadata-only. |
| `API_PORT`, `WEB_PORT` | Host ports for local Compose. |
| `CORS_ORIGINS` | Comma-separated explicit browser origins; wildcard is rejected. Dashboard uses a same-origin proxy. |
| `ADMIN_API_TOKEN` | Protects `/api/v1/*`; at least 32 characters in production. Passed to the web service server-side only. For direct host-run Next.js, copy `apps/web/.env.example` to `apps/web/.env.local` and use the same value. |
| `BACKEND_API_URL` | Server-only API origin used by the Next.js proxy. Compose sets the internal service URL; production should use Railway private networking. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Local Compose PostgreSQL database/user/password. Use strong credentials outside local development. |
| `DATABASE_URL` | SQLAlchemy async PostgreSQL URL. Railway may provide `postgres://`/`postgresql://`; these are normalized to `postgresql+asyncpg://`. |
| `REDIS_URL` | Redis connection URL. Compose overrides it to the internal `redis` service. |
| `LLM_PRIMARY_PROVIDER` | `openai` or `ollama`; default is OpenAI. |
| `LLM_FALLBACK_PROVIDER` | `openai`, `ollama`, or `none`; default is Ollama and must differ from primary. |
| `LLM_FALLBACK_ENABLED` | Enable/disable fallback. |
| `LLM_REQUEST_TIMEOUT` | Per-provider request timeout in seconds. |
| `LLM_MAX_RETRIES` | Additional retries per provider; bounded to 0–5. |
| `LLM_RETRY_BACKOFF_SECONDS` | Base delay for bounded exponential backoff. |
| `OPENAI_API_KEY` | Secret API key. Blank means unconfigured. |
| `OPENAI_MODEL` | Required OpenAI model identifier. No model is hard-coded in application logic. |
| `OPENAI_BASE_URL` | Optional compatible endpoint override. Leave blank for OpenAI's default API host. |
| `OLLAMA_BASE_URL` | OpenAI-compatible endpoint, such as `http://localhost:11434/v1` or a hosted `/v1` endpoint. |
| `OLLAMA_MODEL` | Model name configured at the Ollama endpoint. Blank means unconfigured. |
| `OLLAMA_API_KEY` | Optional bearer key for hosted compatible endpoints. |
| `DASHBOARD_ACCESS_PASSWORD` | Production web dashboard password. Do not use the API token as a browser-visible value. |
| `SESSION_SECRET` | Random key, 32+ characters, used to sign the HTTP-only dashboard cookie. |
| `DIAGNOSTIC_CONTENT_LOGGING` | Reserved future setting. Phase 1 never logs full prompts or responses, even if set. |

## Production settings

Set `ENVIRONMENT=production`, a random `ADMIN_API_TOKEN` (32+ characters), `DASHBOARD_ACCESS_PASSWORD`, and a random `SESSION_SECRET` (32+ characters). Set `DATABASE_URL`, `REDIS_URL`, provider endpoints/models/credentials as needed, and `BACKEND_API_URL` on the web service using a private Railway service URL. Do not use a public unauthenticated API proxy. Use HTTPS at the edge and a private network between web and API.

Generate secrets locally with a password manager or `openssl rand -hex 32`. Do not paste secrets into chat, source files, build args, or logs.

## Docker-specific Ollama endpoint

Inside containers, `localhost` refers to the container itself. To use an Ollama daemon on the host, configure a host-reachable endpoint (e.g. `http://host.docker.internal:11434/v1`) and ensure the daemon listens on an interface reachable from Docker. For a separate GPU server, use its private/restricted HTTPS endpoint. The Compose stack does not start Ollama, use GPU resources or download models.
