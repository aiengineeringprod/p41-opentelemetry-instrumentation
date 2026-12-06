import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Activity, BookOpen, Braces, ChevronRight, CircleHelp, Code2, Gauge, Layers, ListTree, Play, Shield } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import ApiExplorer from "./ApiExplorer";
import Knowledge from "./Knowledge";
import Quiz from "./Quiz";
import BookLink from "./BookLink";
import { BudgetPanel, TraceWaterfall, prefersReducedMotion } from "./RunTimeline";
import {
  budgetMeters, countByComponent, describeOutcome, formatMs, formatReason, inRange, shortId, validatePurpose, validateTask,
} from "./logic";
import type { AuditEvent, OpsSummary, Role, Run, ScenarioInfo, Session, ToolInfo, Trace } from "./types";

const KNOWLEDGE_PAGES = ["About this Project", "From the Book", "Code Explained", "Tools & Frameworks", "Term Glossary", "API Explorer"];
const KNOWLEDGE_ICONS: Record<string, LucideIcon> = {
  "About this Project": BookOpen, "From the Book": BookOpen, "Code Explained": Code2,
  "Tools & Frameworks": Layers, "Term Glossary": Braces, "API Explorer": Braces,
};
const WRITER_ROLES: Role[] = ["operator", "steward"];
const DEFAULT_LIMITS = { step: 6, toolCalls: 4, tokens: 4000, deadline: 10, retries: 2 };

class ApiFailure extends Error {}

async function api<T>(path: string, key: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { "X-API-Key": key, "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null) as { error?: { message?: string } } | null;
    throw new ApiFailure(body?.error?.message ?? `Request failed with ${response.status}`);
  }
  return response.json() as Promise<T>;
}

function Badge({ run }: { run: Pick<Run, "status" | "termination_reason"> }) {
  const tone = run.termination_reason === "completed" ? "completed" : run.status;
  return <span className={`status status-${tone}`}><span />{formatReason(run.termination_reason)}</span>;
}

function RunDetail({ run, trace, audit }: { run: Run; trace: Trace | null; audit: AuditEvent[] }) {
  const animate = !prefersReducedMotion();
  const counts = countByComponent(trace?.spans ?? []);
  return <>
    <div className="card-heading"><div><span className="eyebrow">RUN {shortId(run.id)} / {run.scenario}</span>
      <h2>{run.task_preview}</h2></div><Badge run={run} /></div>
    <p className="outcome-line" role="status">{describeOutcome(run)}</p>
    <h3 className="sub-heading">Budgets</h3>
    <BudgetPanel meters={budgetMeters(run, run.status === "running")} />
    <h3 className="sub-heading">Trace waterfall <span className="muted-note">{trace?.span_count ?? 0} spans, trace {shortId(run.trace_id)}</span></h3>
    <div className="component-counts" aria-label="Spans by component">{Object.entries(counts).map(([name, count]) =>
      <span key={name} className={`component-chip component-${name}`}>{name} &times; {count}</span>)}</div>
    <TraceWaterfall spans={trace?.spans ?? []} animate={animate} />
    <h3 className="sub-heading">Audit trail</h3>
    <ul className="audit-list">{audit.map((event) =>
      <li key={event.seq}><code>{event.action}</code> <span>{event.resource}</span> <span className={`audit-${event.outcome}`}>{event.outcome}</span></li>)}</ul>
    {run.answer && <p className="answer-line"><strong>Answer:</strong> {run.answer}</p>}
    {run.evidence.length > 0 && <p className="muted-note">Evidence: {run.evidence.map((item) => item.ref).join(", ")} (untrusted tool output)</p>}
  </>;
}

export default function App() {
  const [keyInput, setKeyInput] = useState("");
  const [key, setKey] = useState("");
  const [session, setSession] = useState<Session | null>(null);
  const [page, setPage] = useState("Run Lab");
  const [module, setModule] = useState("api");
  const [source, setSource] = useState("");
  const [scenarios, setScenarios] = useState<ScenarioInfo[]>([]);
  const [tools, setTools] = useState<ToolInfo[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const [active, setActive] = useState<Run | null>(null);
  const [trace, setTrace] = useState<Trace | null>(null);
  const [audit, setAudit] = useState<AuditEvent[]>([]);
  const [ops, setOps] = useState<OpsSummary | null>(null);
  const [scenario, setScenario] = useState("calculator");
  const [task, setTask] = useState("What is (12 + 30) * 2? Use the calculator.");
  const [purpose, setPurpose] = useState("Inspect the trace of a calculator run");
  const [limits, setLimits] = useState(DEFAULT_LIMITS);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const writer = session ? WRITER_ROLES.includes(session.role) : false;

  const loadRun = useCallback(async (run: Run, credential: string) => {
    setActive(run);
    const [traceBody, auditBody] = await Promise.all([
      api<Trace>(`/v1/runs/${run.id}/trace`, credential),
      api<AuditEvent[]>(`/v1/runs/${run.id}/audit`, credential),
    ]);
    setTrace(traceBody);
    setAudit(auditBody);
  }, []);

  const refreshRuns = useCallback(async (credential: string) => {
    setRuns(await api<Run[]>("/v1/runs?limit=10", credential));
  }, []);

  async function connect(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const who = await api<Session>("/v1/session", keyInput);
      setKey(keyInput);
      setKeyInput("");
      setSession(who);
      const [scenarioList, toolList] = await Promise.all([
        api<ScenarioInfo[]>("/v1/scenarios", keyInput),
        api<ToolInfo[]>("/v1/tools", keyInput),
      ]);
      setScenarios(scenarioList);
      setTools(toolList);
      await refreshRuns(keyInput);
    } catch (failure) {
      setSession(null);
      setError(failure instanceof Error ? failure.message : "Could not connect.");
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (!session) return;
    if (page === "Operations") api<OpsSummary>("/v1/ops/summary", key).then(setOps).catch(() => setOps(null));
    if (page === "Code Explained") {
      api<{ source: string }>(`/v1/code/${module}`, key).then((body) => setSource(body.source)).catch(() => setSource(""));
    }
  }, [page, module, session, key]);

  async function startRun(event: FormEvent) {
    event.preventDefault();
    const problem = validateTask(task) ?? validatePurpose(purpose);
    if (problem) { setError(problem); return; }
    if (!inRange(limits.step, 1, 12) || !inRange(limits.toolCalls, 1, 8) || !inRange(limits.tokens, 200, 20000)
      || !inRange(limits.deadline, 1, 30) || !inRange(limits.retries, 0, 3)) {
      setError("A budget is outside its allowed range.");
      return;
    }
    if (!session) return;
    setBusy(true);
    setError("");
    try {
      const run = await api<Run>("/v1/runs", key, {
        method: "POST",
        headers: { "Idempotency-Key": `ui-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}` },
        body: JSON.stringify({
          tenant_id: session.tenant_id, caller_id: session.caller_id, purpose, task, scenario,
          limits: {
            step_budget: limits.step, tool_call_budget: limits.toolCalls, token_budget: limits.tokens,
            deadline_seconds: limits.deadline, max_retries: limits.retries,
          },
        }),
      });
      await loadRun(run, key);
      await refreshRuns(key);
    } catch (failure) {
      setError(failure instanceof ApiFailure ? failure.message : "The run could not start.");
    } finally {
      setBusy(false);
    }
  }

  const nav = (label: string, Icon: LucideIcon, sub = false) =>
    <button key={label} className={`nav-item ${page === label ? "active" : ""} ${sub ? "sub" : ""}`}
      onClick={() => setPage(label)} aria-current={page === label ? "page" : undefined}>
      <Icon size={17} /><span>{label}</span>{page === label && <span className="nav-indicator" />}</button>;

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-icon"><Activity size={23} /></div><div>TRACE<span>OPENTELEMETRY LAB</span></div></div>
      <nav aria-label="Main navigation">
        <span className="nav-label">WORKSPACE</span>
        {nav("Run Lab", Play)}{nav("Operations", Gauge)}
        <span className="nav-label knowledge-label"><BookOpen size={13} /> KNOWLEDGE BASE</span>
        {KNOWLEDGE_PAGES.map((label) => nav(label, KNOWLEDGE_ICONS[label] ?? BookOpen, true))}
      </nav>
      <div className="sidebar-bottom">
        {nav("Check My Understanding", CircleHelp)}
      </div>
    </aside>
    <div className="main-shell">
      <header className="topbar"><div>Projects <ChevronRight size={13} /> <span>P41</span><ChevronRight size={13} /><strong>{page}</strong></div>
        <form className="connect" onSubmit={connect}>
          <label className="sr-only" htmlFor="api-key">API key</label>
          <input id="api-key" type="password" autoComplete="off" placeholder="X-API-Key from .env" value={keyInput}
            onChange={(event) => setKeyInput(event.target.value)} />
          <button className="primary" disabled={busy || keyInput.length < 32}>{busy ? "Connecting..." : "Connect"}</button>
        </form>
      </header>
      <main>
        {error && <p className="error-line" role="alert">{error}</p>}
        {session && <p className="session-line"><Shield size={14} /> {session.caller_id} &middot; {session.tenant_id} &middot; {session.role} &middot; provider {session.provider} &middot; OTLP export {session.otlp_export ? "on" : "off"}</p>}

        {page === "Run Lab" && <section className="fade-in">
          <div className="section-heading"><span className="eyebrow">RUN LAB / ONE BOUNDED RUN</span>
            <h1>Run Lab</h1><p>Choose a fixture scenario, run it under its budgets, then read the spans it produced.</p></div>
          <div className="run-layout">
            <form className="card run-form" onSubmit={startRun} aria-label="Start a run">
              <h2>New run</h2>
              <label>Scenario<select aria-label="Scenario" value={scenario} onChange={(event) => setScenario(event.target.value)}>
                {scenarios.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}</select></label>
              <p className="muted-note">{scenarios.find((item) => item.name === scenario)?.description}</p>
              <label>Task<textarea aria-label="Task" rows={3} maxLength={500} value={task} onChange={(event) => setTask(event.target.value)} /></label>
              <label>Purpose<input aria-label="Purpose" value={purpose} minLength={5} maxLength={200} onChange={(event) => setPurpose(event.target.value)} /></label>
              <div className="limit-grid">{([
                ["step", "Steps", 1, 12], ["toolCalls", "Tool calls", 1, 8], ["tokens", "Tokens", 200, 20000],
                ["deadline", "Deadline s", 1, 30], ["retries", "Retries", 0, 3],
              ] as const).map(([field, label, min, max]) =>
                <label key={field}>{label}<input aria-label={label} type="number" min={min} max={max} value={limits[field]}
                  onChange={(event) => setLimits({ ...limits, [field]: Number(event.target.value) })} /></label>)}</div>
              <button className="primary" disabled={!session || busy || !writer}><Play size={14} /> {busy ? "Running..." : "Start run"}</button>
              {session && !writer && <p className="muted-note">Your role is reader. Starting a run needs operator or steward.</p>}
            </form>
            <div className="card run-result">
              {active ? <RunDetail run={active} trace={trace} audit={audit} /> :
                <p className="muted-note">Connect, then start a run or pick one from the list. Its trace appears here.</p>}
            </div>
          </div>
          {runs.length > 0 && <div className="card run-list"><h2><ListTree size={16} /> Recent runs</h2>
            <ul>{runs.map((run) => <li key={run.id}><button className="link-button" onClick={() => key && loadRun(run, key)}>
              <code>{shortId(run.id)}</code> {run.scenario} <Badge run={run} /></button></li>)}</ul></div>}
          <div className="card tool-policy"><Shield size={16} /><div><h2>Tools in the registry</h2>
            <p>{tools.map((tool) => `${tool.name} (${tool.required_role}${tool.side_effect ? ", side effect" : ""})`).join(" · ") || "Connect to list tools."}</p></div></div>
        </section>}

        {page === "Operations" && <section className="fade-in">
          <div className="section-heading"><span className="eyebrow">OPERATIONS / TENANT / ALL RUNS</span>
            <h1>Operations</h1><p>Outcomes, latency percentiles, tool activity, tokens, cost and stored spans for this tenant.</p></div>
          {!session && <p className="muted-note">Connect to load the summary.</p>}
          {ops && <>
            <div className="kpi-row">
              <div className="kpi"><span>Runs</span><strong>{ops.window_runs}</strong></div>
              <div className="kpi"><span>p50 / p95 / p99</span><strong>{formatMs(ops.latency_ms.p50)} / {formatMs(ops.latency_ms.p95)} / {formatMs(ops.latency_ms.p99)}</strong></div>
              <div className="kpi"><span>Tool calls / retries</span><strong>{ops.tool_calls} / {ops.tool_retries}</strong></div>
              <div className="kpi"><span>Denials / flags</span><strong>{ops.policy_denials} / {ops.injection_flags}</strong></div>
              <div className="kpi"><span>Tokens / est. cost</span><strong>{ops.tokens_total} / ${ops.estimated_cost_usd.toFixed(4)}</strong></div>
              <div className="kpi"><span>Spans stored</span><strong>{ops.spans_recorded}</strong></div>
            </div>
            <div className="card"><h2>Outcomes</h2><ul className="bar-list">{Object.entries(ops.by_reason).map(([reason, count]) =>
              <li key={reason}><span>{formatReason(reason === "in_progress" ? null : reason)}</span><span className="ops-bar"
                style={{ width: `${Math.round((count / Math.max(1, ops.window_runs)) * 100)}%` }} /><strong>{count}</strong></li>)}</ul></div>
            <div className="card"><h2>Spans by component</h2><ul className="bar-list">{Object.entries(ops.spans_by_component).map(([name, count]) =>
              <li key={name}><span>{name}</span><span className="ops-bar" style={{ width: `${Math.round((count / Math.max(1, ops.spans_recorded)) * 100)}%` }} /><strong>{count}</strong></li>)}</ul></div>
          </>}
        </section>}

        {KNOWLEDGE_PAGES.includes(page) && page !== "API Explorer" &&
          <Knowledge page={page} module={module} setModule={setModule} source={source} />}
        {page === "API Explorer" && <ApiExplorer />}
        {page === "From the Book" && <BookLink />}
        {page === "Check My Understanding" && <Quiz />}
      </main>
    </div>
  </div>;
}
