"use client";

import {
  Activity,
  AlertTriangle,
  ArrowDownRight,
  ArrowRight,
  AudioLines,
  BadgeCheck,
  BarChart3,
  BookOpen,
  CalendarDays,
  Check,
  ChevronRight,
  CircleHelp,
  Clock3,
  Database,
  Film,
  Gauge,
  Globe2,
  Layers3,
  LoaderCircle,
  LockKeyhole,
  Orbit,
  Play,
  RefreshCw,
  Search,
  Scissors,
  Server,
  Settings2,
  ShieldCheck,
  Sparkles,
  TerminalSquare,
  Users,
  WandSparkles,
  X,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import {
  ApiError,
  executeFoundationWorkflow,
  getActivity,
  getOverview,
  getProviders,
  testProvider,
} from "@/lib/api";
import type {
  ActivityItem,
  ProviderName,
  ProviderStatus,
  ProviderTestResult,
  ProvidersResponse,
  SystemOverview,
  WorkflowResult,
} from "@/lib/types";

const navigation = [
  { name: "Dashboard", icon: Gauge, href: "/", current: true },
  { name: "Opportunity Radar", icon: Search, href: "/intelligence/opportunities", current: false },
  { name: "Competitor Observatory", icon: Users, href: "/intelligence/competitors", current: false },
  { name: "Trend Explorer", icon: BarChart3, href: "/intelligence/trends", current: false },
  { name: "Proposal Review", icon: BadgeCheck, href: "/intelligence/proposals", current: false },
  { name: "Discovery Runs", icon: Activity, href: "/intelligence/runs", current: false },
  { name: "Intelligence Settings", icon: Settings2, href: "/intelligence/settings", current: false },
  { name: "Content Planner", icon: CalendarDays, href: null, current: false },
  { name: "Research Studio", icon: Globe2, href: "/intelligence/research", current: false },
  { name: "Script Studio", icon: BookOpen, href: "/intelligence/scripts", current: false },
  { name: "Visual Production Studio", icon: Film, href: "/intelligence/visuals", current: false },
  { name: "Audio Production Studio", icon: AudioLines, href: "/intelligence/audio", current: false },
  { name: "Video Editing Studio", icon: Play, href: "/intelligence/video", current: false },
  { name: "Short-Form Studio", icon: Scissors, href: "/intelligence/shorts", current: false },
  { name: "Production Studio", icon: Film, href: null, current: false },
  { name: "Thumbnail Studio", icon: WandSparkles, href: null, current: false },
  { name: "Publishing Calendar", icon: CalendarDays, href: null, current: false },
  { name: "Growth Analytics", icon: BarChart3, href: null, current: false },
  { name: "Agent Management", icon: Users, href: null, current: false },
];

type RequestState<T> = { data: T | null; error: string | null };

type DashboardState = {
  overview: RequestState<SystemOverview>;
  providers: RequestState<ProvidersResponse>;
  activity: RequestState<ActivityItem[]>;
  loading: boolean;
  refreshing: boolean;
};

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  return "The request could not be completed. Try again when the service is ready.";
}

function formatTime(value: string | null | undefined): string {
  if (!value) return "Not checked";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Not checked";
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

function formatDuration(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return value < 1000 ? `${Math.round(value)} ms` : `${(value / 1000).toFixed(1)} s`;
}

function statusText(value: string | null | undefined): string {
  if (!value) return "Unknown";
  return value.replaceAll("_", " ");
}

function StatusDot({ status }: { status: string | null | undefined }) {
  const good = status === "available" || status === "ready" || status === "success";
  const bad = status === "unavailable" || status === "configuration_error" || status === "failed";
  return <span className={`status-dot ${good ? "is-good" : ""} ${bad ? "is-bad" : ""}`} aria-hidden="true" />;
}

function ComponentCard({
  title,
  icon: Icon,
  status,
  detail,
}: {
  title: string;
  icon: typeof Server;
  status: string | null;
  detail: string;
}) {
  const label = status ? (status === "available" ? "Operational" : "Unavailable") : "No data";
  return (
    <article className="component-card">
      <div className="component-card-top">
        <span className="component-icon"><Icon size={17} strokeWidth={1.8} /></span>
        <span className="card-label">{title}</span>
        <StatusDot status={status} />
      </div>
      <strong className={`component-value ${status === "unavailable" ? "text-muted" : ""}`}>{label}</strong>
      <span className="component-detail">{detail}</span>
    </article>
  );
}

function ProviderCard({
  provider,
  primary,
  secondary,
  fallback,
  latestTest,
  busy,
  feedback,
  onTest,
}: {
  provider: ProviderStatus | undefined;
  primary: ProviderName | null;
  secondary: ProviderName | null;
  fallback: ProviderName | null;
  latestTest: ProviderTestResult | null;
  busy: boolean;
  feedback: { provider: ProviderName; message: string } | null;
  onTest: (name: ProviderName) => void;
}) {
  const name = provider?.provider ?? "openai";
  const isPrimary = primary !== null && name === primary;
  const isSecondary = secondary !== null && name === secondary;
  const isFallback = fallback !== null && name === fallback;
  const configured = provider?.configuration_status === "configured";
  const availability = provider?.availability_status ?? null;
  const Icon = name === "ollama" ? Orbit : Sparkles;
  const label = name === "openai" ? "OpenAI" : name === "gemini" ? "Gemini" : "Ollama";
  const testResult = latestTest?.provider === name ? latestTest : null;

  return (
    <article className="provider-card" data-testid={`provider-${name}`}>
      <div className="provider-card-heading">
        <div className={`provider-logo provider-logo-${name}`}><Icon size={19} strokeWidth={1.7} /></div>
        <div className="provider-title-wrap">
          <div className="provider-title-line">
            <h3>{label}</h3>
            {isPrimary ? <span className="role-badge primary-badge">Primary</span> : null}
            {isSecondary ? <span className="role-badge">Secondary</span> : null}
            {isFallback ? <span className="role-badge fallback-badge">Fallback</span> : null}
            {!isPrimary && !isSecondary && !isFallback ? <span className="role-badge">{primary === null ? "Role unknown" : "Standby"}</span> : null}
          </div>
          <p>{provider ? (configured ? "Credentials and model are configured" : "Configuration required before requests can run") : "Waiting for provider status data"}</p>
        </div>
        <StatusDot status={availability} />
      </div>

      <div className="provider-model-row">
        <span className="muted-label">Configured model</span>
        <code>{provider ? (provider.model || "Not configured") : "Waiting for data"}</code>
      </div>
      <div className="provider-state-row">
        <span className="provider-state-label">
          <StatusDot status={availability} />
          <span className="capitalize">{statusText(availability)}</span>
        </span>
        <span className="muted-label">Checked {formatTime(provider?.last_checked_at)}</span>
      </div>

      {provider?.last_error ? (
        <div className="provider-error" role="status"><AlertTriangle size={14} />{provider.last_error}</div>
      ) : null}
      {testResult ? (
        <div className={`provider-result ${testResult.status === "success" ? "result-success" : "result-error"}`} role="status">
          {testResult.status === "success" ? <Check size={14} /> : <X size={14} />}
          <span>{testResult.status === "success" ? `Test succeeded in ${formatDuration(testResult.duration_ms)}${testResult.response_preview ? ` · “${testResult.response_preview}”` : ""}` : testResult.message}</span>
        </div>
      ) : null}
      {feedback?.provider === name && !testResult ? <div className="provider-error" role="status">{feedback.message}</div> : null}

      <button className="provider-test-button" disabled={busy} onClick={() => onTest(name)} type="button">
        {busy ? <LoaderCircle className="spin" size={15} /> : <Activity size={15} />}
        {busy ? "Testing provider…" : "Send test request"}
        {!busy ? <ArrowRight size={14} className="button-arrow" /> : null}
      </button>
    </article>
  );
}

function ActivityRow({ item }: { item: ActivityItem }) {
  const good = item.status === "success" || item.status === "available";
  const failed = item.status === "failed" || Boolean(item.error_category);
  const Icon = item.kind === "ai_request" ? Sparkles : ShieldCheck;
  return (
    <div className="activity-row">
      <div className={`activity-icon ${failed ? "activity-icon-failed" : good ? "activity-icon-good" : ""}`}>
        <Icon size={15} />
      </div>
      <div className="activity-main">
        <strong>{item.type.replaceAll("_", " ").replaceAll(".", " · ")}</strong>
        <span>
          {item.provider ? `${item.provider}${item.model ? ` / ${item.model}` : ""}` : item.kind === "audit_event" ? "System event" : "AI request"}
          {item.fallback_used ? " · fallback used" : ""}
        </span>
      </div>
      <div className="activity-meta">
        <span className={`activity-status ${failed ? "status-failed" : good ? "status-success" : ""}`}>{statusText(item.status)}</span>
        <time dateTime={item.created_at}>{formatTime(item.created_at)}</time>
      </div>
    </div>
  );
}

export default function Dashboard() {
  const [dashboard, setDashboard] = useState<DashboardState>({
    overview: { data: null, error: null },
    providers: { data: null, error: null },
    activity: { data: null, error: null },
    loading: true,
    refreshing: false,
  });
  const [providerBusy, setProviderBusy] = useState<ProviderName | null>(null);
  const [providerTest, setProviderTest] = useState<ProviderTestResult | null>(null);
  const [providerFeedback, setProviderFeedback] = useState<{ provider: ProviderName; message: string } | null>(null);
  const [task, setTask] = useState("Reply with a concise confirmation that the LangGraph foundation workflow is online.");
  const [workflowBusy, setWorkflowBusy] = useState(false);
  const [workflowFeedback, setWorkflowFeedback] = useState<{ status: "success" | "failed"; message: string } | null>(null);
  const [workflowResult, setWorkflowResult] = useState<WorkflowResult | null>(null);

  const refreshDashboard = useCallback(async (manual = false) => {
    if (manual) setDashboard((current) => ({ ...current, refreshing: true }));
    const [overviewResult, providersResult, activityResult] = await Promise.allSettled([
      getOverview(),
      getProviders(),
      getActivity(),
    ]);
    setDashboard((current) => ({
      ...current,
      overview: overviewResult.status === "fulfilled"
        ? { data: overviewResult.value, error: null }
        : { data: current.overview.data, error: errorMessage(overviewResult.reason) },
      providers: providersResult.status === "fulfilled"
        ? { data: providersResult.value, error: null }
        : { data: current.providers.data, error: errorMessage(providersResult.reason) },
      activity: activityResult.status === "fulfilled"
        ? { data: activityResult.value.items, error: null }
        : { data: current.activity.data, error: errorMessage(activityResult.reason) },
      loading: false,
      refreshing: false,
    }));
  }, []);

  useEffect(() => {
    let mounted = true;
    void Promise.allSettled([getOverview(), getProviders(), getActivity()]).then(
      ([overviewResult, providersResult, activityResult]) => {
        if (!mounted) return;
        setDashboard((current) => ({
          ...current,
          overview: overviewResult.status === "fulfilled"
            ? { data: overviewResult.value, error: null }
            : { data: null, error: errorMessage(overviewResult.reason) },
          providers: providersResult.status === "fulfilled"
            ? { data: providersResult.value, error: null }
            : { data: null, error: errorMessage(providersResult.reason) },
          activity: activityResult.status === "fulfilled"
            ? { data: activityResult.value.items, error: null }
            : { data: null, error: errorMessage(activityResult.reason) },
          loading: false,
          refreshing: false,
        }));
      },
    );
    return () => {
      mounted = false;
    };
  }, []);

  async function handleProviderTest(provider: ProviderName) {
    setProviderBusy(provider);
    setProviderTest(null);
    setProviderFeedback(null);
    try {
      const result = await testProvider(provider);
      setProviderTest(result);
      if (result.status === "failed") setProviderFeedback({ provider, message: result.message });
    } catch (error) {
      setProviderFeedback({ provider, message: errorMessage(error) });
    } finally {
      setProviderBusy(null);
      await refreshDashboard(true);
    }
  }

  async function handleWorkflowRun() {
    const cleanTask = task.trim();
    if (!cleanTask) return;
    setWorkflowBusy(true);
    setWorkflowFeedback(null);
    setWorkflowResult(null);
    try {
      const result = await executeFoundationWorkflow(cleanTask);
      setWorkflowResult(result);
      setWorkflowFeedback({
        status: result.status,
        message: result.status === "success"
          ? `Workflow completed${result.provider ? ` with ${result.provider}` : ""}${result.fallback_used ? " via fallback" : ""}.`
          : result.error_message ?? "The workflow failed without returning a provider response.",
      });
    } catch (error) {
      setWorkflowFeedback({ status: "failed", message: errorMessage(error) });
    } finally {
      setWorkflowBusy(false);
      await refreshDashboard(true);
    }
  }

  const overview = dashboard.overview.data;
  const providers = dashboard.providers.data;
  const providerFor = (name: ProviderName) => providers?.providers.find((provider) => provider.provider === name);
  const status = overview?.status;

  return (
    <div className="dashboard-shell">
      <aside className="sidebar">
        <div className="brand-lockup">
          <div className="brand-mark"><Orbit size={22} strokeWidth={1.65} /></div>
          <div className="brand-copy"><span>NEURO</span><small>DOCUMENTARY AI</small></div>
        </div>
        <div className="sidebar-divider" />
        <p className="nav-section-label">WORKSPACE</p>
        <nav aria-label="Main navigation" className="main-navigation">
          {navigation.map((item) => {
            const Icon = item.icon;
            return item.href ? (
              <Link
                aria-current={item.current ? "page" : undefined}
                className={`nav-link ${item.current ? "nav-link-current" : ""}`}
                href={item.href}
                key={item.name}
              >
                <Icon size={17} strokeWidth={1.8} /><span>{item.name}</span>
                {item.current ? <span className="nav-active-line" /> : null}
              </Link>
            ) : (
              <button className="nav-link nav-link-disabled" disabled key={item.name} title="Planned for a future phase">
                <Icon size={17} strokeWidth={1.7} /><span>{item.name}</span><span className="planned-mark">LATER</span>
              </button>
            );
          })}
        </nav>
        <div className="sidebar-bottom">
          <div className="phase-mark"><span className="phase-dot" /><span>PHASE 02 · INTELLIGENCE</span></div>
          <div className="sidebar-version">{overview ? `v${overview.version}` : "Intelligence ops"}</div>
        </div>
      </aside>

      <main className="main-content" id="overview">
        <header className="topbar">
          <div className="breadcrumb"><span>Workspace</span><ChevronRight size={14} /><strong>System overview</strong></div>
          <div className="topbar-actions">
            <span className="environment-tag"><span />{process.env.NODE_ENV === "production" ? "PRODUCTION" : "LOCAL ENVIRONMENT"}</span>
            <button aria-label="Refresh dashboard data" className="icon-button refresh-button" disabled={dashboard.refreshing} onClick={() => void refreshDashboard(true)} type="button">
              <RefreshCw className={dashboard.refreshing ? "spin" : ""} size={16} />
            </button>
          </div>
        </header>

        <div className="page-content">
          <section className="page-heading">
            <div>
              <p className="eyebrow">OPERATIONS CENTER <span className="eyebrow-rule" /></p>
              <h1>System overview</h1>
              <p className="page-subtitle">Monitor AI providers and research intelligence in one operational workspace.</p>
            </div>
            <div className={`platform-state ${status === "ready" ? "platform-ready" : status === "degraded" ? "platform-degraded" : "platform-unknown"}`} data-testid="platform-state">
              <StatusDot status={status === "ready" ? "ready" : status === "degraded" ? "unavailable" : null} />
              <span>{status ? (status === "ready" ? "All systems operational" : "System degraded") : dashboard.loading ? "Checking system" : "System status unavailable"}</span>
            </div>
          </section>

          {dashboard.overview.error && !overview ? (
            <div className="notice notice-error" role="alert"><AlertTriangle size={17} /><span>{dashboard.overview.error}</span></div>
          ) : null}

          <section className="overview-grid" aria-label="System component status">
            <ComponentCard title="Backend API" icon={Server} status={overview?.backend.status ?? null} detail={overview ? `Version ${overview.version} · ${Math.floor(overview.uptime_seconds)}s uptime` : dashboard.loading ? "Connecting to API" : "Waiting for system data"} />
            <ComponentCard title="PostgreSQL" icon={Database} status={overview?.database.status ?? null} detail={overview?.database.status === "available" ? "Connected · relational storage" : "Database connectivity check"} />
            <ComponentCard title="Redis" icon={Layers3} status={overview?.redis.status ?? null} detail={overview?.redis.status === "available" ? "Connected · cache available" : "Redis connectivity check"} />
          </section>

          <section className="panel provider-panel" aria-labelledby="provider-heading">
            <div className="section-heading">
              <div>
                <p className="eyebrow">MODEL OPERATIONS</p>
                <h2 id="provider-heading">AI provider control</h2>
                <p className="section-description">Provider availability is only confirmed after a manual test request.</p>
              </div>
              <div className="route-chip"><span className="route-dot" />{providers ? `${providers.primary_provider}${providers.secondary_provider ? ` → ${providers.secondary_provider}` : ""} → ${providers.fallback_provider ?? "no fallback"}` : "Routing data unavailable"}</div>
            </div>
            {dashboard.providers.error && !providers ? (
              <div className="inline-error" role="alert"><AlertTriangle size={15} />{dashboard.providers.error}</div>
            ) : null}
            <div className="provider-grid">
              <ProviderCard
                provider={providerFor("openai")}
                primary={providers?.primary_provider ?? null}
                secondary={providers?.secondary_provider ?? null}
                fallback={providers ? providers.fallback_provider : null}
                latestTest={providerTest}
                busy={providerBusy === "openai"}
                feedback={providerFeedback}
                onTest={(provider) => void handleProviderTest(provider)}
              />
              <ProviderCard
                provider={providerFor("ollama")}
                primary={providers?.primary_provider ?? null}
                secondary={providers?.secondary_provider ?? null}
                fallback={providers ? providers.fallback_provider : null}
                latestTest={providerTest}
                busy={providerBusy === "ollama"}
                feedback={providerFeedback}
                onTest={(provider) => void handleProviderTest(provider)}
              />
              {providerFor("gemini") ? (
                <ProviderCard
                  provider={providerFor("gemini")}
                  primary={providers?.primary_provider ?? null}
                  secondary={providers?.secondary_provider ?? null}
                  fallback={providers ? providers.fallback_provider : null}
                  latestTest={providerTest}
                  busy={providerBusy === "gemini"}
                  feedback={providerFeedback}
                  onTest={(provider) => void handleProviderTest(provider)}
                />
              ) : null}
            </div>
            <div className="provider-panel-footer">
              <div className="fallback-note"><ArrowDownRight size={15} /><span>{providers ? `Fallback ${providers.fallback_enabled ? "enabled" : "disabled"}. Authentication and invalid-request errors do not silently switch providers.` : "Routing policy is unavailable until the backend responds."}</span></div>
              <span className="provider-tested">Last test: {providers?.last_test_provider ? `${providers.last_test_provider} · ${formatTime(providers.last_test_request_at)}` : "No test request recorded"}</span>
            </div>
          </section>

          <div className="lower-grid">
            <section className="panel workflow-panel" aria-labelledby="workflow-heading">
              <div className="section-heading section-heading-compact">
                <div>
                  <p className="eyebrow">LANGGRAPH FOUNDATION</p>
                  <h2 id="workflow-heading">Test workflow</h2>
                </div>
                <span className="workflow-version"><Orbit size={14} /> GRAPH 01</span>
              </div>
              <p className="workflow-copy">Run a small task through the executable graph and configured AI router. This is a foundation check, not a documentary agent.</p>
              <label className="task-label" htmlFor="workflow-task">Test task</label>
              <textarea
                id="workflow-task"
                maxLength={2000}
                onChange={(event) => setTask(event.target.value)}
                rows={3}
                value={task}
              />
              <div className="workflow-actions">
                <span className="privacy-note"><LockKeyhole size={13} />Task text is not stored in ordinary logs.</span>
                <button className="primary-button" disabled={workflowBusy || !task.trim()} onClick={() => void handleWorkflowRun()} type="button">
                  {workflowBusy ? <LoaderCircle className="spin" size={15} /> : <Play size={14} fill="currentColor" />}
                  {workflowBusy ? "Running graph…" : "Run foundation test"}
                  {!workflowBusy ? <ArrowRight size={15} /> : null}
                </button>
              </div>
              {workflowFeedback ? (
                <div className={`workflow-feedback ${workflowFeedback.status === "success" ? "feedback-success" : "feedback-failed"}`} role="status">
                  {workflowFeedback.status === "success" ? <BadgeCheck size={17} /> : <AlertTriangle size={17} />}
                  <div><strong>{workflowFeedback.status === "success" ? "Workflow completed" : "Workflow did not complete"}</strong><span>{workflowFeedback.message}</span></div>
                  <button aria-label="Dismiss workflow result" className="feedback-dismiss" onClick={() => setWorkflowFeedback(null)} type="button"><X size={15} /></button>
                </div>
              ) : null}
              {workflowResult?.response ? <blockquote className="workflow-output">{workflowResult.response}</blockquote> : null}
              <div className="latest-run">
                <div className="latest-run-heading"><span>Latest execution</span><span className="latest-run-name">{overview?.latest_workflow?.workflow_name ?? "No execution recorded"}</span></div>
                {overview?.latest_workflow ? (
                  <div className="latest-run-details">
                    <span className={`run-status ${overview.latest_workflow.status === "success" ? "run-success" : "run-failed"}`}><StatusDot status={overview.latest_workflow.status} />{statusText(overview.latest_workflow.status)}</span>
                    <span>{overview.latest_workflow.provider ?? "No provider"}{overview.latest_workflow.model ? ` · ${overview.latest_workflow.model}` : ""}</span>
                    <span><Clock3 size={13} />{formatDuration(overview.latest_workflow.duration_ms)}</span>
                  </div>
                ) : (
                  <p className="empty-run">The first graph execution will appear here after it has been recorded.</p>
                )}
                {overview?.latest_workflow?.error_category ? <p className="latest-run-error">{statusText(overview.latest_workflow.error_category)}</p> : null}
              </div>
            </section>

            <section className="panel activity-panel" aria-labelledby="activity-heading">
              <div className="section-heading section-heading-compact">
                <div>
                  <p className="eyebrow">SYSTEM EVENTS</p>
                  <h2 id="activity-heading">Recent activity</h2>
                </div>
                <span className="activity-count">{dashboard.activity.data?.length ?? "—"}</span>
              </div>
              {dashboard.activity.error && !dashboard.activity.data ? (
                <div className="activity-empty activity-empty-error"><CircleHelp size={20} /><strong>Activity unavailable</strong><span>{dashboard.activity.error}</span></div>
              ) : dashboard.loading && !dashboard.activity.data ? (
                <div className="activity-loading" aria-label="Loading activity"><span /><span /><span /></div>
              ) : dashboard.activity.data?.length ? (
                <div className="activity-list">{dashboard.activity.data.map((item) => <ActivityRow item={item} key={item.id} />)}</div>
              ) : (
                <div className="activity-empty"><Activity size={21} /><strong>No activity recorded</strong><span>Provider tests and workflow runs will appear here.</span></div>
              )}
              <div className="activity-footnote"><ShieldCheck size={14} /><span>Operational metadata only · prompt and response bodies are excluded.</span></div>
            </section>
          </div>

          <section className="phase-notice" aria-label="Phase four scope">
            <div className="phase-notice-icon"><TerminalSquare size={18} /></div>
            <div><strong>Research, writing, visual, and audio production are enabled</strong><span>Phases 2–6 support evidence-linked research, versioned documentary narration with human story and final approvals, rights-aware visual previews, and gated audio mastering with listening and rights review. Publishing and distribution remain out of scope.</span></div>
            <span className="phase-tag">PHASE 6 <Sparkles size={13} /></span>
          </section>

          <footer className="page-footer"><span>NEURO DOCUMENTARY AI</span><span>History · Geopolitics · World Affairs</span><span>Human-reviewed writing</span></footer>
        </div>
      </main>
    </div>
  );
}
