import { BookOpen, CheckCircle2, Code2, Gauge, Layers, ShieldCheck, Telescope } from "lucide-react";
import { glossary, tools } from "./knowledge-data";
import { LoopInfographic, RedactionFlow, prefersReducedMotion } from "./RunTimeline";

export const CODE_TABS: [string, string][] = [
  ["api", "HTTP routes, roles, the run lifecycle under the ingress span, and the OpenAPI metadata"],
  ["agent", "The bounded planner loop: budgets, deadline, policy gate, retries and terminal outcomes"],
  ["telemetry", "TracerProvider, the trace collector, the in-memory exporter and component_span"],
  ["redaction", "What is redacted, how keys are matched, and why numbers stay visible"],
  ["ingress", "Instrumentation: the root span for each request"],
  ["model", "Instrumentation: GenAI semantic-convention attributes for a planner call"],
  ["tools", "Instrumentation: one execute_tool span per attempt"],
  ["policy", "Instrumentation: the authorization span and its decision attributes"],
  ["verify", "Instrumentation: proposal validation, untrusted-content screening and answer checks"],
  ["persistence", "Instrumentation: persistence spans and the span-to-row conversion"],
  ["registry", "Tool registry and deny-by-default authorization"],
  ["store", "Tenant-scoped persistence, one span per statement"],
  ["contracts", "Versioned request, response and proposal contracts"],
];

const ABOUT_CARDS: [typeof BookOpen, string, string][] = [
  [Telescope, "Spans for every stage", "Ingress, planner calls, validation, authorization, each tool attempt, verification and each SQL statement become spans with parent links."],
  [Layers, "GenAI conventions where they exist", "Model calls use gen_ai.operation.name, gen_ai.request.model and token usage names. Tool calls use gen_ai.tool.name and gen_ai.tool.call.id."],
  [ShieldCheck, "Redacted before export", "A value is redacted when it becomes an attribute. Prompt text is never recorded, only its digest and length."],
  [CheckCircle2, "Tested by name, parent and content", "Tests read ended spans and assert names, parent links, attribute values, and that no planted secret appears in any span."],
];

export function Architecture() {
  return <div className="architecture" aria-label="Instrumented stages of a run">
    {[["01", "Ingress", "Root span per request"], ["02", "Plan & validate", "Model + contract spans"],
      ["03", "Authorize & act", "Policy + execute_tool spans"], ["04", "Verify & persist", "Screen, answer, SQL spans"]].map(([number, title, caption], index) =>
      <div className="arch-pair" key={number}>
        <div className={`arch-node node-${index}`}><span>{number}</span><strong>{title}</strong><small>{caption}</small></div>
        {index < 3 && <span className="flow-arrow" aria-hidden="true">&rarr;</span>}
      </div>)}
  </div>;
}

export default function Knowledge({ page, module, setModule, source }: {
  page: string; module: string; setModule: (module: string) => void; source: string;
}) {
  const animate = !prefersReducedMotion();
  return <section className="fade-in">
    <div className="section-heading"><span className="eyebrow">KNOWLEDGE BASE / P41</span>
      <h1>{page}</h1><p>Spans that explain a run, the conventions that name them, and the redaction that keeps them safe.</p></div>
    {page === "About this Project" && <>
      <article className="hero knowledge-hero"><div><span className="pill">THEME / OBSERVABILITY</span>
        <h2>A run is a tree of spans.<br />Each span is redacted before it is kept.</h2>
        <p>The trace answers where time, budget and failures went. The same spans go to an in-memory exporter in tests and to an OTLP/HTTP collector in Compose.</p></div>
        <Gauge size={100} strokeWidth={1} /></article>
      <LoopInfographic animate={animate} />
      <div className="knowledge-grid">{ABOUT_CARDS.map(([Icon, title, body]) =>
        <article className="card" key={title}><Icon className="teal" /><h2>{title}</h2><p>{body}</p></article>)}</div>
      <RedactionFlow />
      <Architecture />
      <div className="card scenario-note"><BookOpen className="teal" /><div><h2>Replay the scenarios</h2>
        <p>Each fixture scenario is deterministic, so the same run produces the same span tree. Run the Run Lab scenarios to compare traces.</p></div></div>
    </>}
    {page === "Term Glossary" && <div className="glossary-grid">{glossary.map(([term, definition], index) =>
      <article className="card" key={term}><span className="term-number">{String(index + 1).padStart(2, "0")}</span>
        <h2>{term}</h2><p>{definition}</p></article>)}</div>}
    {page === "Tools & Frameworks" && <div className="tools-grid">{tools.map(([name, description, tag]) =>
      <article className="card tool-card" key={name}><span className="tag">{tag}</span><Layers size={24} className="teal" />
        <h2>{name}</h2><p>{description}</p></article>)}</div>}
    {page === "Code Explained" && <>
      <div className="card code-intro"><Code2 className="teal" /><div><h2>Read the code that is actually running</h2>
        <p>These are allowlisted backend source files, read from the API. Settings and secrets are not on the list.</p></div></div>
      <div className="tabs" role="tablist">{CODE_TABS.map(([name]) =>
        <button key={name} className={module === name ? "selected" : ""} onClick={() => setModule(name)}>{name}</button>)}</div>
      <div className="code-caption">{CODE_TABS.find(([name]) => name === module)?.[1]}</div>
      <pre className="source-code"><code>{source || "Connect with an API key to load the source."}</code></pre>
    </>}
  </section>;
}
