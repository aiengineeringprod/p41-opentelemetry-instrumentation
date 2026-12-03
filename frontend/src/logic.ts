import type { Component, Question, Reason, Run, Span, SpanStatus } from "./types";

export type Tone = "ok" | "warn" | "danger" | "idle";
export type Meter = { key: string; label: string; used: number; limit: number; ratio: number; tone: Tone };
export type WaterfallRow = { span: Span; leftPct: number; widthPct: number; index: number };

export const COMPONENT_ORDER: Component[] = ["ingress", "agent", "model", "validate", "policy", "tool", "verify", "persist"];

export const COMPONENT_LABELS: Record<Component, string> = {
  ingress: "Ingress",
  agent: "Agent loop",
  model: "Model",
  validate: "Validate",
  policy: "Authorize",
  tool: "Tool",
  verify: "Verify",
  persist: "Persist",
};

const REASON_LABELS: Record<Reason, string> = {
  completed: "Completed",
  budget_exhausted: "Budget exhausted",
  timed_out: "Deadline exceeded",
  policy_denied: "Policy denied",
  dependency_failed: "Dependency failed",
  unknown_outcome: "Unknown remote outcome",
  validation_failed: "Proposal invalid",
  internal_failure: "Internal failure",
};

export function formatReason(reason: string | null): string {
  if (!reason) return "In progress";
  return REASON_LABELS[reason as Reason] ?? reason.replace(/_/g, " ");
}

export function formatMs(ms: number): string {
  if (ms < 1) return `${ms.toFixed(2)} ms`;
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(ms < 10000 ? 2 : 1)} s`;
}

/** Waterfall layout: each span is placed on one shared time axis that spans the whole trace. */
export function layoutWaterfall(spans: Span[]): WaterfallRow[] {
  const total = Math.max(1, ...spans.map((span) => span.offset_ms + span.duration_ms));
  return [...spans]
    .sort((a, b) => a.offset_ms - b.offset_ms || a.seq - b.seq)
    .map((span, index) => ({
      span,
      leftPct: (span.offset_ms / total) * 100,
      widthPct: Math.max(0.6, (span.duration_ms / total) * 100),
      index,
    }));
}

/** Depth of each span in the parent-child tree, recomputed from parent links (not trusted from the wire). */
export function spanDepths(spans: Span[]): Map<string, number> {
  const parents = new Map(spans.map((span) => [span.span_id, span.parent_span_id]));
  const depths = new Map<string, number>();
  for (const span of spans) {
    let depth = 0;
    let parent = span.parent_span_id;
    const seen = new Set<string>([span.span_id]);
    while (parent && parents.has(parent) && !seen.has(parent)) {
      seen.add(parent);
      depth += 1;
      parent = parents.get(parent) ?? null;
    }
    depths.set(span.span_id, depth);
  }
  return depths;
}

/** True when every non-root span points at a span in the same trace. */
export function parentLinksAreComplete(spans: Span[]): boolean {
  const ids = new Set(spans.map((span) => span.span_id));
  return spans.every((span) => span.parent_span_id === null || ids.has(span.parent_span_id));
}

export function countByComponent(spans: Span[]): Record<string, number> {
  return spans.reduce<Record<string, number>>((counts, span) => {
    counts[span.component] = (counts[span.component] ?? 0) + 1;
    return counts;
  }, {});
}

export function isRedacted(value: unknown): boolean {
  return typeof value === "string" && value.includes("[redacted]");
}

export function statusTone(status: SpanStatus): Tone {
  if (status === "ok") return "ok";
  if (status === "denied" || status === "timeout") return "warn";
  if (status === "unknown") return "idle";
  return "danger";
}

export function meterRatio(used: number, limit: number): number {
  if (limit <= 0) return 0;
  return Math.min(1, Math.max(0, used / limit));
}

export function meterTone(ratio: number, active: boolean): Tone {
  if (ratio >= 1) return "danger";
  if (ratio >= 0.75) return "warn";
  return active ? "ok" : "idle";
}

/** Budget meters for one run. A meter at 100 percent means that budget is spent. */
export function budgetMeters(run: Pick<Run, "limits" | "usage">, active: boolean): Meter[] {
  const { limits, usage } = run;
  const rows: Omit<Meter, "ratio" | "tone">[] = [
    { key: "steps", label: "Steps", used: usage.steps, limit: limits.step_budget },
    { key: "tool_calls", label: "Tool calls", used: usage.tool_calls, limit: limits.tool_call_budget },
    { key: "tokens", label: "Tokens", used: usage.tokens_in + usage.tokens_out, limit: limits.token_budget },
    { key: "retries", label: "Retries", used: usage.retries, limit: limits.max_retries * Math.max(1, limits.tool_call_budget) },
    { key: "deadline", label: "Deadline", used: usage.elapsed_ms, limit: limits.deadline_seconds * 1000 },
  ];
  return rows.map((row) => {
    const ratio = meterRatio(row.used, row.limit);
    return { ...row, ratio, tone: meterTone(ratio, active) };
  });
}

export function describeOutcome(run: Pick<Run, "status" | "termination_reason" | "error_code">): string {
  if (run.status === "running") return "Running. Each stage records its span as it finishes.";
  if (run.termination_reason === "completed") return "Completed. The answer is grounded in the recorded evidence.";
  const code = run.error_code ? ` (${run.error_code})` : "";
  return `${formatReason(run.termination_reason)}${code}. The run stopped at a recorded boundary.`;
}

/** Score answers for one learning track. Unanswered questions count as wrong. */
export function scoreQuiz(questions: Question[], answers: Record<number, number>): number {
  return questions.filter((question, index) => answers[index] === question.correct).length;
}

export function validateTask(task: string): string | null {
  const trimmed = task.trim();
  if (trimmed.length < 3) return "Enter a task of at least 3 characters.";
  if (trimmed.length > 500) return "Tasks are limited to 500 characters.";
  return null;
}

export function validatePurpose(purpose: string): string | null {
  if (purpose.trim().length < 5) return "Give a purpose of at least 5 characters.";
  if (purpose.length > 200) return "Purposes are limited to 200 characters.";
  return null;
}

export function inRange(value: number, min: number, max: number): boolean {
  return Number.isFinite(value) && value >= min && value <= max;
}

export function shortId(id: string): string {
  return id.slice(0, 8);
}
