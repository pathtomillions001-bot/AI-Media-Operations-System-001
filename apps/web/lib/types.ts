export type ProviderName = "openai" | "ollama";
export type ComponentStatus = "available" | "unavailable";
export type ProviderAvailability =
  | "not_configured"
  | "not_tested"
  | "available"
  | "unavailable"
  | "configuration_error";

export interface WorkflowSummary {
  id: string;
  workflow_name: string;
  status: "success" | "failed" | "running";
  provider: ProviderName | null;
  model: string | null;
  fallback_used: boolean;
  duration_ms: number | null;
  error_category: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface SystemOverview {
  platform: string;
  version: string;
  status: "ready" | "degraded";
  backend: { status: ComponentStatus };
  database: { status: ComponentStatus };
  redis: { status: ComponentStatus };
  uptime_seconds: number;
  latest_workflow: WorkflowSummary | null;
}

export interface ProviderStatus {
  provider: ProviderName;
  role: "primary" | "fallback" | "primary_and_fallback" | "standby";
  configuration_status: "configured" | "not_configured";
  availability_status: ProviderAvailability;
  model: string | null;
  last_checked_at: string | null;
  last_successful_check_at: string | null;
  last_error_category: string | null;
  last_error: string | null;
}

export interface ProvidersResponse {
  primary_provider: ProviderName;
  fallback_provider: ProviderName | null;
  fallback_enabled: boolean;
  last_test_provider: ProviderName | null;
  last_test_request_at: string | null;
  providers: ProviderStatus[];
}

export interface ProviderTestResult {
  provider: ProviderName;
  model: string | null;
  status: "success" | "failed";
  duration_ms: number;
  fallback_used: boolean;
  response_preview: string | null;
  error_category: string | null;
  message: string;
  tested_at: string;
}

export interface ActivityItem {
  id: string;
  kind: "ai_request" | "audit_event";
  type: string;
  status: string;
  provider: ProviderName | null;
  model: string | null;
  fallback_used: boolean;
  duration_ms: number | null;
  error_category: string | null;
  created_at: string;
}

export interface ActivityResponse {
  items: ActivityItem[];
  count: number;
}

export interface WorkflowResult {
  workflow_id: string;
  workflow_name: string;
  status: "success" | "failed";
  provider: ProviderName | null;
  model: string | null;
  fallback_used: boolean;
  duration_ms: number;
  error_category: string | null;
  error_message: string | null;
  response: string | null;
  persistence_status: "persisted" | "unavailable";
  created_at: string;
  completed_at: string;
}

export interface ApiErrorPayload {
  error?: { code?: string; message?: string; request_id?: string };
  status?: "success" | "failed";
  message?: string;
  error_message?: string | null;
  error_category?: string | null;
}
