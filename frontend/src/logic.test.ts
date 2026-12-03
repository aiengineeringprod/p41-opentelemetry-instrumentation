import { describe, expect, it } from "vitest";
import {
  budgetMeters, countByComponent, describeOutcome, formatMs, formatReason, inRange, isRedacted, layoutWaterfall,
  meterTone, parentLinksAreComplete, scoreQuiz, shortId, spanDepths, statusTone, validatePurpose, validateTask,
} from "./logic";
import { quizzes } from "./knowledge-data";
import type { Span } from "./types";

const span = (id: string, parent: string | null, offset: number, duration: number, seq = 1, extra: Partial<Span> = {}): Span => ({
  span_id: id, parent_span_id: parent, seq, name: `name-${id}`, component: "tool", status: "ok", depth: 0,
  offset_ms: offset, duration_ms: duration, attributes: {}, ...extra,
});

describe("waterfall layout", () => {
  it("places spans on one axis and keeps bars inside it", () => {
    const rows = layoutWaterfall([span("a", null, 0, 100, 1), span("b", "a", 50, 25, 2)]);
    expect(rows[0].leftPct).toBe(0);
    expect(rows[0].widthPct).toBeCloseTo(100, 5);
    expect(rows[1].leftPct).toBeCloseTo(50, 5);
    expect(rows[1].leftPct + rows[1].widthPct).toBeLessThanOrEqual(100.0001);
  });

  it("orders rows by start offset, then by sequence", () => {
    const rows = layoutWaterfall([span("late", null, 90, 5, 3), span("early", null, 10, 5, 2), span("tie", null, 10, 5, 1)]);
    expect(rows.map((row) => row.span.span_id)).toEqual(["tie", "early", "late"]);
  });

  it("gives very short spans a visible minimum width", () => {
    const [row] = layoutWaterfall([span("a", null, 0, 0.0001), span("b", null, 0, 1000)]).slice(0, 1);
    expect(row.widthPct).toBeGreaterThan(0);
  });
});

describe("span tree", () => {
  it("recomputes depth from parent links", () => {
    const depths = spanDepths([span("root", null, 0, 10), span("agent", "root", 0, 9), span("tool", "agent", 1, 2)]);
    expect(depths.get("root")).toBe(0);
    expect(depths.get("agent")).toBe(1);
    expect(depths.get("tool")).toBe(2);
  });

  it("detects a parent link that points outside the trace", () => {
    expect(parentLinksAreComplete([span("a", null, 0, 1), span("b", "a", 0, 1)])).toBe(true);
    expect(parentLinksAreComplete([span("a", null, 0, 1), span("b", "missing", 0, 1)])).toBe(false);
  });

  it("counts spans per component", () => {
    expect(countByComponent([
      span("a", null, 0, 1, 1, { component: "tool" }), span("b", null, 0, 1, 2, { component: "tool" }),
      span("c", null, 0, 1, 3, { component: "model" }),
    ])).toEqual({ tool: 2, model: 1 });
  });
});

describe("budgets and status", () => {
  const run = {
    limits: { step_budget: 4, tool_call_budget: 2, token_budget: 1000, deadline_seconds: 10, max_retries: 1 },
    usage: { steps: 4, tool_calls: 1, retries: 0, tokens_in: 300, tokens_out: 200, injection_flags: 0, elapsed_ms: 250 },
  };

  it("marks a fully spent budget as danger and a nearly spent one as warn", () => {
    const meters = budgetMeters(run, false);
    expect(meters.find((meter) => meter.key === "steps")?.tone).toBe("danger");
    expect(meters.find((meter) => meter.key === "tokens")?.ratio).toBeCloseTo(0.5, 5);
    expect(meterTone(0.8, true)).toBe("warn");
    expect(meterTone(0.2, true)).toBe("ok");
    expect(meterTone(0.2, false)).toBe("idle");
  });

  it("maps span outcomes to tones", () => {
    expect(statusTone("ok")).toBe("ok");
    expect(statusTone("timeout")).toBe("warn");
    expect(statusTone("error")).toBe("danger");
  });

  it("describes outcomes and reasons in plain words", () => {
    expect(formatReason("unknown_outcome")).toBe("Unknown remote outcome");
    expect(formatReason(null)).toBe("In progress");
    expect(describeOutcome({ status: "failed", termination_reason: "policy_denied", error_code: "POLICY_DENIED" }))
      .toContain("POLICY_DENIED");
  });
});

describe("formatting and validation", () => {
  it("formats durations across ranges", () => {
    expect(formatMs(0.5)).toBe("0.50 ms");
    expect(formatMs(42.4)).toBe("42 ms");
    expect(formatMs(2500)).toBe("2.50 s");
  });

  it("recognises redacted values and short ids", () => {
    expect(isRedacted("[redacted]")).toBe(true);
    expect(isRedacted("visible")).toBe(false);
    expect(shortId("11111111-2222-3333-4444-555555555555")).toBe("11111111");
  });

  it("validates task and purpose boundaries", () => {
    expect(validateTask("ab")).not.toBeNull();
    expect(validateTask("abc")).toBeNull();
    expect(validateTask("x".repeat(501))).not.toBeNull();
    expect(validatePurpose("abcd")).not.toBeNull();
    expect(validatePurpose("abcde")).toBeNull();
    expect(inRange(12, 1, 12)).toBe(true);
    expect(inRange(13, 1, 12)).toBe(false);
  });
});

describe("check my understanding", () => {
  it("scores answers and counts unanswered questions as wrong", () => {
    const questions = quizzes["Spans and Trace Shape"];
    const answers = { 0: questions[0].correct, 1: (questions[1].correct + 1) % 4 };
    expect(scoreQuiz(questions, answers)).toBe(1);
    expect(scoreQuiz(questions, {})).toBe(0);
  });

  it("has at least four tracks with at least seven questions and one correct option each", () => {
    const tracks = Object.values(quizzes);
    expect(tracks.length).toBeGreaterThanOrEqual(4);
    for (const questions of tracks) {
      expect(questions.length).toBeGreaterThanOrEqual(7);
      for (const question of questions) {
        expect(question.options.length).toBe(4);
        expect(question.correct).toBeGreaterThanOrEqual(0);
        expect(question.correct).toBeLessThan(4);
        expect(question.explanation.length).toBeGreaterThan(10);
      }
    }
  });
});
