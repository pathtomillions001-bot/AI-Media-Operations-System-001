import type {
  ActivityResponse,
  ApiErrorPayload,
  ProviderName,
  ProviderTestResult,
  ProvidersResponse,
  SystemOverview,
  WorkflowResult,
} from "@/lib/types";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly statusCode: number,
    readonly payload: ApiErrorPayload,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/backend${path}`, {
      ...init,
      cache: "no-store",
      headers: {
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...init?.headers,
      },
    });
  } catch {
    throw new ApiError("The dashboard could not reach its backend proxy.", 0, {});
  }

  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    payload = {};
  }
  if (!response.ok) {
    const parsed = (payload && typeof payload === "object" ? payload : {}) as ApiErrorPayload;
    const message = parsed.error?.message ?? parsed.error_message ?? parsed.message ?? "The backend request could not be completed.";
    throw new ApiError(message, response.status, parsed);
  }
  return payload as T;
}

export function getOverview(): Promise<SystemOverview> {
  return request<SystemOverview>("/api/v1/system/overview");
}

export function getProviders(): Promise<ProvidersResponse> {
  return request<ProvidersResponse>("/api/v1/providers");
}

export function getActivity(): Promise<ActivityResponse> {
  return request<ActivityResponse>("/api/v1/system/activity?limit=12");
}

function createIdempotencyKey(): string {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export function testProvider(provider: ProviderName): Promise<ProviderTestResult> {
  return request<ProviderTestResult>(`/api/v1/providers/test/${provider}`, {
    method: "POST",
    headers: { "Idempotency-Key": createIdempotencyKey() },
  });
}

export function executeFoundationWorkflow(task: string): Promise<WorkflowResult> {
  return request<WorkflowResult>("/api/v1/orchestration/test", {
    method: "POST",
    headers: { "Idempotency-Key": createIdempotencyKey() },
    body: JSON.stringify({ task }),
  });
}
