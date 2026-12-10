# Architecture

## Boundaries

This is a monorepo with two deployable services:

- **API (`apps/api`)** owns application configuration, operational APIs, provider integration, orchestration, persistence and readiness checks.
- **Web (`apps/web`)** owns the dashboard UI and a same-origin server-side API proxy. Browser requests never call `localhost` or contain the administrative API token.
- **PostgreSQL** owns durable Phase 1 records. Schema changes are applied through Alembic, never through `metadata.create_all()` at application startup.
- **Redis** is currently connected and readiness-checked. It is not used as a queue or cache yet; no idle worker process is introduced.

The root `docker-compose.yml` wires these services for local work. Railway configurations are provided for independent API and web deployments.

## Request and security flow

```text
Browser dashboard
  └─ same-origin /api/backend/api/v1/*
       └─ Next.js BFF validates signed dashboard session
            └─ server-side X-Admin-Token
                 └─ FastAPI /api/v1/*
                      ├─ PostgreSQL metadata
                      ├─ Redis readiness
                      └─ service layer
```

`/health/live` and `/health/ready` are public and return only a small status field. `/api/v1/*` is protected by `X-Admin-Token` when configured; production startup fails if its token is shorter than 32 characters. In production, the web proxy also fails closed without a dashboard password and 32-character session secret. The dashboard session is signed, expires after eight hours, and is kept in an HTTP-only, secure-in-production cookie. The API token and provider keys are server-only environment values.

CORS uses explicit origins, disallows wildcard origins and does not enable credentials. A request-ID middleware provides correlation without logging request bodies. Error responses omit stack traces and upstream response text. JSON logs use an allow-list of metadata fields.

## Provider adapters and router

The provider interface in `services/llm/base.py` provides generation and connection testing. Each implementation returns a normalized `LLMResponse` with content, provider, model, duration, request ID and fallback flag.

- `OpenAIProvider` uses the asynchronous OpenAI Responses API. The SDK's internal retries are disabled so retry policy is centralized.
- `OllamaProvider` uses the stateless OpenAI-compatible `/v1/chat/completions` endpoint. It does not use Ollama conversation state. A bearer key is optional for hosted endpoints.
- Both adapters take model, timeout and endpoint from settings. No model ID is embedded in application logic.
- Structured requests ask for JSON Schema output where supported. The common router independently validates the returned text with the requested Pydantic model. Invalid/missing fields are failures, never silently accepted.

The router makes at most `LLM_MAX_RETRIES + 1` calls to an individual provider, with bounded exponential backoff. It can fail over only after retryable rate-limit/network/timeout/service errors or when the primary is explicitly not configured. Authentication, malformed/invalid requests and unsupported model capabilities do not silently fail over. If fallback also fails, the operation returns a categorized failure. Both attempts are recorded as metadata using one correlation ID, without prompt/response text.

Manual provider and workflow POST operations accept an `Idempotency-Key`. A bounded five-minute in-process guard retains only a hash of the operation key and returns `409` for repeats; it never stores the body or generated output. The dashboard disables the initiating button while the call is active and sends a fresh key for a deliberate new run. The guard protects a single API process; multi-replica distributed idempotency should move to Redis or a durable coordination design before horizontal production scaling.

Manual health checks are explicit small generation requests. A provider being configured is displayed separately from reachability. Startup and dashboard refresh do not call an LLM.

## LangGraph and persistence

`FoundationWorkflow` builds a LangGraph `StateGraph` with a single well-defined workflow node: submit a test task to the configured LLM router, then return provider metadata and success/failure. This is a workflow foundation, not an autonomous documentary agent.

The graph is compiled without a checkpointer in Phase 1; its execution state is in memory for the duration of the call. Workflow summaries and AI attempt metadata are stored in PostgreSQL, but this is **not durable graph checkpointing** and does not support crash-resumable long-running runs. LangGraph's checkpointer interface permits persistence; a later phase should add and integration-test the Postgres checkpoint package/saver and its schema lifecycle before claiming durable execution.

## Data model and privacy

Alembic revision `0001_foundation` creates:

- `workflow_runs`: workflow ID/name, state, provider/model, duration, fallback, error category and timestamps.
- `ai_request_logs`: correlation ID, operation, provider/model, status, duration, fallback, category and timestamps.
- `system_audit_events`: event name, outcome, timestamp and allow-listed metadata.

No API keys or provider credentials are stored in PostgreSQL. Prompt and model response bodies are not written to regular logs, activity events or workflow rows. The diagnostic-content setting is reserved but does not enable content capture in Phase 1.

## Extending the system

Future workflows should be separate, named graphs or subgraphs with explicit state schemas and bounded node responsibilities. Agents, tools, and model providers are distinct concepts: agents/workflow nodes invoke the provider interface; they must not contain provider SDK code. New persistent work should first define retries, idempotency, cancellation, checkpoints and state retention. Future media belongs in S3-compatible storage; only references/metadata belong in PostgreSQL. Redis may then back caching, distributed coordination or a separately deployed job system.

Future content modules can be added behind the existing API/schema boundary: opportunity research, evidence and citation records, fact-checks, scripts, storyboards, assets, publishing and analytics. Their production behavior is intentionally out of scope now.
