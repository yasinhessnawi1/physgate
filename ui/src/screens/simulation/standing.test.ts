import { describe, expect, it } from "vitest";

import { type RunEvent, runEvent } from "../../api/events";
import type { RunStatus } from "../../api/run";
import type { ListedAttempt, SeriesListing } from "../../api/series";
import { attemptTag, chooseView, waitOf } from "./model";

function listed(subtaskId: string, attempt: number, extra: Partial<ListedAttempt> = {}) {
  return {
    kind: "attempt" as const,
    subtaskId,
    attempt,
    ownerRole: "control",
    merged: false,
    rejected: false,
    refusedBy: null,
    sessions: [],
    records: [{ kind: "sealed" as const, recordId: "step", sessionId: "s" }],
    superseded: [],
    setAside: [],
    checks: [],
    ...extra,
  };
}
const listing = (...attempts: ListedAttempt[]): SeriesListing => ({ tolerance: "0.005", attempts });
const at = (view: ReturnType<typeof chooseView>) => [
  view?.attempt.subtaskId,
  view?.attempt.attempt,
];
const NONE = new URLSearchParams();

function log(...lines: readonly Record<string, unknown>[]): readonly RunEvent[] {
  return lines.map((line, seq) => runEvent({ seq, ts: "t", ...line }));
}
const status = (over: Partial<RunStatus>): RunStatus => ({
  kind: "attempt",
  subtask: "other",
  halted: null,
  owedHalt: null,
  completion: { owner: false, modules: [] },
  waiting: [],
  superseded: {},
  ...over,
});

describe("the screen opens on the simulation of the design", () => {
  it("opens on the last merged try, not on the one it replaced", () => {
    const first = listed("s", 1, { merged: true });
    const second = listed("s", 2, { merged: true });
    expect(at(chooseView(listing(first, second), NONE))).toEqual(["s", 2]);
    // The order of the listing decides nothing.
    expect(at(chooseView(listing(second, first), NONE))).toEqual(["s", 2]);
  });

  it("opens on the module that took a refused one's place", () => {
    const old = [1, 2, 3].map((n) => listed("old", n, { rejected: true }));
    const now = listed("new", 1, { merged: true });
    expect(at(chooseView(listing(...old, now), NONE))).toEqual(["new", 1]);
  });

  it("opens on the later module where neither merged, and still on one that sealed a record", () => {
    const old = listed("old", 1, { rejected: true });
    expect(at(chooseView(listing(old, listed("new", 1)), NONE))).toEqual(["new", 1]);
    expect(at(chooseView(listing(old, listed("new", 1, { records: [] })), NONE))).toEqual([
      "old",
      1,
    ]);
  });
});

describe("a try's tag says where it stands", () => {
  it("a merge a later merge replaced is not the one in the design", () => {
    const first = listed("s", 1, { merged: true });
    const second = listed("s", 2, { merged: true });
    expect(attemptTag(first, [first, second], false)).toBe("merged-earlier");
    expect(attemptTag(second, [first, second], false)).toBe("merged");
    // A follow-up that did not merge replaces nothing.
    expect(attemptTag(first, [first, listed("s", 2)], false)).toBe("merged");
  });

  const last = listed("s", 1);
  const tried = {
    kind: "session_ended",
    subtask_id: "s",
    attempt: 1,
    session_id: "x",
    outcome: "infrastructure",
    cause: "usage_limit",
  };
  const escalated = { kind: "escalated", subtask_id: "s", item_id: "i" };
  const decided = {
    kind: "decision_taken",
    subtask_id: "s",
    item_id: "i",
    verb: "reject",
    resolved_by: "kari",
    acts: true,
  };

  it("a try set aside for a decision is not in progress while the run goes on elsewhere", () => {
    const wait = waitOf("s", log(tried, escalated), status({}));
    expect(attemptTag(last, [last], true, wait)).toBe("set-aside");
    // Nor is it over while the whole run waits for that decision.
    const waiting = waitOf("s", log(tried, escalated), status({ kind: "wait" }));
    expect(attemptTag(last, [last], false, waiting)).toBe("set-aside");
  });

  it("is not set aside once decided, nor in a run where no decision acts", () => {
    expect(waitOf("s", log(tried, escalated, decided), status({}))).toBeNull();
    expect(waitOf("other", log(tried, escalated), status({}))).toBeNull();
    const records = status({ kind: "escalated", acts: false });
    expect(waitOf("s", log(tried, escalated), records)).toBeNull();
    // Nor while such a run still goes on, nor in one that has ended.
    expect(waitOf("s", log(tried, escalated), status({ acts: false }))).toBeNull();
    expect(waitOf("s", log(tried, escalated), status({ kind: "done" }))).toBeNull();
  });

  it("only the latest try waits: an earlier one is over", () => {
    const later = listed("s", 2);
    const wait = waitOf("s", log(tried, escalated), status({}));
    expect(attemptTag(last, [last, later], true, wait)).toBe("not-merged");
  });

  it("a try the usage limit stopped waits for the reset, and is not over", () => {
    const halted = status({
      kind: "halted",
      subtask: null,
      halted: { reason: "usage_limit", detail: "d" },
    });
    const events = log(tried, { kind: "halted", reason: "usage_limit", detail: "d" });
    expect(waitOf("s", events, halted)).toBe("waiting-limit");
    expect(attemptTag(last, [last], false, waitOf("s", events, halted))).toBe("waiting-limit");
    expect(waitOf("s", events, null)).toBeNull();
  });
});
