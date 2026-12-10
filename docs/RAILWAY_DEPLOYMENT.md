# Railway deployment preparation

The project is organized for separate Railway services; no live deployment has been attempted.

## API service

- Use repository root as the service source/build context and `infrastructure/railway/api.toml` as the service configuration path.
- Provision Railway PostgreSQL and Redis; set `DATABASE_URL` and `REDIS_URL` to their private service connection URLs.
- Set `ENVIRONMENT=production`, `ADMIN_API_TOKEN` (32+ random characters), `LLM_PRIMARY_PROVIDER`, `LLM_FALLBACK_PROVIDER`, retry/timeouts, and provider model/credentials where required.
- The config uses `apps/api/Dockerfile`, runs `alembic upgrade head` as a pre-deploy command, starts Uvicorn on `$PORT`, and checks `/health/live`.
- Keep the API private to the Railway project/network where possible. Health checks are intentionally minimal; all `/api/v1/*` routes require the admin token.

## Web service

- Use repository root as source/build context and `infrastructure/railway/web.toml` as the service configuration path.
- Set `BACKEND_API_URL` to the API's private Railway service URL, `ADMIN_API_TOKEN` to the same protected API token, `DASHBOARD_ACCESS_PASSWORD`, and `SESSION_SECRET` (32+ random characters).
- The production Next.js container is standalone and listens on Railway's `PORT`. It checks `/` for readiness.

## Data and files

Use Railway-managed PostgreSQL for relational state and Redis for future cache/queue functions. Application containers have ephemeral filesystems: do not place future video, image or audio assets there. Provision S3-compatible object storage in a later phase and persist only object references/metadata in PostgreSQL. PostgreSQL migrations are explicit; backup/restore and migration rollback procedures should be established before production data is used.

## Deployment verification still required

Configure credentials in Railway's environment UI, validate private service DNS, run migration checks, test dashboard session access, and perform a real provider health test manually. None of these live actions has been run from this implementation workspace.
