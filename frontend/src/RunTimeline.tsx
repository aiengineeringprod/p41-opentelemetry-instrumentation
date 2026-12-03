import { useState } from "react";
import { ChevronDown, ChevronRight, ShieldAlert } from "lucide-react";
import { COMPONENT_LABELS, formatMs, isRedacted, layoutWaterfall, spanDepths, statusTone } from "./logic";
import type { Meter } from "./logic";
import type { Span } from "./types";

export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function"
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function AttributeValue({ value }: { value: unknown }) {
  if (isRedacted(value)) return <span className="redacted-chip"><ShieldAlert size={12} /> redacted</span>;
  if (typeof value === "object" && value !== null) return <code>{JSON.stringify(value)}</code>;
  return <code>{String(value)}</code>;
}

function SpanDetail({ span }: { span: Span }) {
  const entries = Object.entries(span.attributes);
  return <dl className="span-detail" aria-label={`Attributes of ${span.name}`}>
    <div><dt>span id</dt><dd><code>{span.span_id}</code></dd></div>
    <div><dt>parent</dt><dd><code>{span.parent_span_id ?? "none (root)"}</code></dd></div>
    {entries.map(([key, value]) => <div key={key}><dt>{key}</dt><dd><AttributeValue value={value} /></dd></div>)}
  </dl>;
}

/** Animated waterfall: every bar grows from its start offset, staggered by its order in the trace. */
export function TraceWaterfall({ spans, animate }: { spans: Span[]; animate: boolean }) {
  const [open, setOpen] = useState<string | null>(null);
  const rows = layoutWaterfall(spans);
  const depths = spanDepths(spans);
  const total = Math.max(1, ...spans.map((span) => span.offset_ms + span.duration_ms));
  if (spans.length === 0) return <p className="muted-note">No spans recorded for this run.</p>;
  return <div className="trace-waterfall" role="table" aria-label="Trace waterfall">
    <div className="waterfall-axis" role="row">
      <span role="columnheader">Span</span>
      <span role="columnheader" className="axis-scale">0 ms &middot; {formatMs(total)}</span>
    </div>
    {rows.map(({ span, leftPct, widthPct, index }) => {
      const depth = depths.get(span.span_id) ?? 0;
      const expanded = open === span.span_id;
      return <div key={span.span_id} className="waterfall-group" role="rowgroup">
        <button className="waterfall-row" role="row" aria-expanded={expanded}
          onClick={() => setOpen(expanded ? null : span.span_id)}>
          <span role="cell" className="waterfall-name" style={{ paddingLeft: `${depth * 16}px` }}>
            {expanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
            <code>{span.name}</code>
            <span className={`component-chip component-${span.component}`}>{COMPONENT_LABELS[span.component]}</span>
          </span>
          <span role="cell" className="waterfall-track">
            <span className={`waterfall-bar bar-${span.component} tone-${statusTone(span.status)} ${animate ? "animate" : ""}`}
              style={{ left: `${leftPct}%`, width: `${widthPct}%`, animationDelay: `${index * 45}ms` }}
              title={`${formatMs(span.duration_ms)} ${span.status}`} />
          </span>
          <span role="cell" className="waterfall-meta">{formatMs(span.duration_ms)} &middot; {span.status}</span>
        </button>
        {expanded && <SpanDetail span={span} />}
      </div>;
    })}
  </div>;
}

export function BudgetPanel({ meters }: { meters: Meter[] }) {
  return <div className="meter-grid">{meters.map((meter) =>
    <div className={`meter tone-${meter.tone}`} key={meter.key}>
      <div><strong>{meter.label}</strong><span>{meter.used} / {meter.limit}</span></div>
      <div className="meter-track" role="meter" aria-label={meter.label} aria-valuemin={0}
        aria-valuemax={meter.limit} aria-valuenow={meter.used}>
        <span style={{ width: `${Math.round(meter.ratio * 100)}%` }} />
      </div>
    </div>)}</div>;
}

const FLOW = [
  ["Ingress", "ingress"], ["Plan", "model"], ["Validate", "validate"], ["Authorize", "policy"],
  ["Act", "tool"], ["Verify", "verify"], ["Persist", "persist"],
] as const;

/** Animated flow of one run: a pulse travels through each component's span in order. */
export function LoopInfographic({ animate }: { animate: boolean }) {
  return <figure className="infographic" aria-label="Spans of one run, in the order they start">
    <svg viewBox="0 0 960 170" role="img" aria-labelledby="flow-title">
      <title id="flow-title">One run: ingress, plan, validate, authorize, act, verify, persist</title>
      <line x1="60" y1="70" x2="900" y2="70" className="flow-line" />
      {FLOW.map(([label], index) => {
        const x = 60 + index * 140;
        return <g key={label} className={animate ? "flow-node animate" : "flow-node"} style={{ animationDelay: `${index * 0.5}s` }}>
          <circle cx={x} cy="70" r="26" className="flow-dot" />
          <text x={x} y="75" textAnchor="middle" className="flow-index">{index + 1}</text>
          <text x={x} y="120" textAnchor="middle" className="flow-label">{label}</text>
        </g>;
      })}
      {animate && <circle r="7" className="flow-pulse"><animateMotion dur="3.5s" repeatCount="indefinite"
        path="M60,70 L900,70" /></circle>}
    </svg>
    <figcaption>Each stage opens a span under the run's ingress span. The waterfall shows them in this order.</figcaption>
  </figure>;
}

/** Redaction happens before the span carries a value, so nothing raw is held for export. */
export function RedactionFlow() {
  const steps = [["Raw value", "tool argument, result, error"], ["Redactor", "secrets, emails, sensitive keys"],
    ["Span attribute", "only the redacted value is set"], ["Exporter", "in memory, OTLP/HTTP or the UI"]];
  return <figure className="infographic" aria-label="Redaction before export">
    <div className="redaction-flow">
      {steps.map(([title, caption], index) => <div key={title} className="redaction-step">
        <strong>{title}</strong><small>{caption}</small>
        {index < steps.length - 1 && <span className="redaction-arrow" aria-hidden="true">&rarr;</span>}
      </div>)}
    </div>
  </figure>;
}
