// @vitest-environment happy-dom
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { RULES_SIGN_AS, type RunEvent, runEvent } from "../../api/events";
import type { QueueListing } from "../../api/queue";
import { type LedgerLine, ledgerLine } from "../../api/records";
import type { RunStatus } from "../../api/run";
import { LedgerTable } from "./Ledger";
import { attemptsWords, foldLedger, stateWords, type SubtaskRow } from "./ledgerRows";

/** The ledger's lines as the harness writes them: a field a line does not hold is left out. */
function ledger(id: string, attempts: number, more: Record<string, unknown> = {}): LedgerLine {
  return ledgerLine({
    id,
    spec_path: `specs/${id}.md`,
    assigned_role: "electrical",
    attempt_count: attempts,
    gate_result: null,
    review_result: null,
    merge_commit: null,
    ...more,
  });
}

const FIRST = "a".repeat(40);
const SECOND = "b".repeat(40);
const ITEM = "run-1-s1";
const passed = { gate_result: "pass", review_result: "pass" };

/** The log's lines in order, each read by the page's own guard. */
function log(...lines: readonly Record<string, unknown>[]): readonly RunEvent[] {
  return lines.map((line, seq) => runEvent({ seq, ts: "2026-12-01T10:00:00.000000Z", ...line }));
}
const planned = (id: string) => ({
  kind: "subtask_planned",
  subtask_id: id,
  assigned_role: "electrical",
});
const merged = (id: string, attempt: number, commit: string) => ({
  kind: "merged",
  subtask_id: id,
  attempt,
  merge_commit: commit,
});
const followUp = (id: string, attempt: number) => ({
  kind: "subtask_reopened",
  subtask_id: id,
  attempt,
  merge_commit: FIRST,
  cause: "follow_up",
  owed: [{ source: "a", target: "b" }],
});

const status = (over: Partial<RunStatus>): RunStatus => ({
  kind: "done",
  subtask: null,
  halted: null,
  owedHalt: null,
  completion: { owner: false, modules: [] },
  waiting: [],
  superseded: {},
  ...over,
});
const working = (subtask: string) => status({ kind: "attempt", subtask });
const decidedAs = (decision: string, resolvedBy = "kari"): QueueListing => ({
  open: [],
  decided: [
    {
      itemId: ITEM,
      ts: "t",
      decision,
      resolvedBy,
      flag: null,
      taken: null,
      reviewTime: null,
      decompositionDefect: false,
    },
  ],
});

function only(
  lines: readonly LedgerLine[],
  events: readonly RunEvent[],
  over: { status?: RunStatus; queue?: QueueListing | null; budget?: number | null } = {},
): SubtaskRow {
  const [row] = foldLedger(lines, {
    events,
    status: status({}),
    queue: null,
    budget: 3,
    ...over,
  });
  if (row === undefined) throw new Error("no row");
  return row;
}

function drawn(row: SubtaskRow): HTMLElement {
  const host = document.createElement("div");
  host.innerHTML = renderToStaticMarkup(
    <LedgerTable rows={[row]} lines={row.history.length} mode="on" run="0/run" />,
  );
  return host;
}
const cell = (host: HTMLElement, n: number) =>
  host.querySelector(`tr[data-subtask] > td:nth-child(${String(n)})`)?.textContent ?? "";

const ACCEPTED = [
  ledger("s1", 0),
  ledger("s1", 1),
  ledger("s1", 1, { ...passed, merge_commit: FIRST }),
];

describe("a module accepted once and put back to work", () => {
  const waits = [...ACCEPTED, ledger("s1", 1, { reopened_by: "follow_up" })];
  const events = log(planned("s1"), merged("s1", 1, FIRST), followUp("s1", 2));

  it("says it was accepted and is to be done again, and keeps the accepted try's results", () => {
    const row = only(waits, events, { status: working("s2") });
    expect(stateWords(row.state)).toBe(
      "Accepted at try 1; to be done again, since sizing changed a value it uses",
    );
    expect(row.gate).toEqual({ kind: "recorded", result: "pass" });
    expect(row.review).toEqual({ kind: "recorded", result: "pass" });
    const host = drawn(row);
    expect(cell(host, 4)).toContain("try 1");
    expect(host.textContent).not.toContain("not run");
  });

  it("keeps the accepted try's results while the run is on the next one and it has not begun", () => {
    const row = only(waits, events, { status: working("s1") });
    expect(row.state).toMatchObject({ kind: "in-progress", attempt: 2 });
    expect(row.gate).toEqual({ kind: "recorded", result: "pass" });
    expect(row.review).toEqual({ kind: "recorded", result: "pass" });
    expect(row.resultsOf).toBe(1);
  });

  it("names nothing that ordered it where its line does not say what did", () => {
    const row = only([...ACCEPTED, ledger("s1", 1)], events, { status: working("s2") });
    expect(row.state).toMatchObject({ kind: "reopened", why: "unsaid" });
    expect(stateWords(row.state)).toBe("Accepted at try 1; to be done again");
  });

  it("is in progress once the run is on its follow-up, with nothing of the accepted try", () => {
    const row = only([...waits, ledger("s1", 2, { reopened_by: "follow_up" })], events, {
      status: working("s1"),
    });
    expect(row.state).toMatchObject({ kind: "in-progress", attempt: 2 });
    expect(row.gate).toEqual({ kind: "not-yet" });
  });

  it("names a decision, and not sizing, where a decision reopened it", () => {
    const reopened = log(planned("s1"), merged("s1", 1, FIRST), {
      kind: "subtask_reopened",
      subtask_id: "s1",
      attempt: 2,
      merge_commit: FIRST,
      item_id: ITEM,
    });
    const row = only([...ACCEPTED, ledger("s1", 1, { reopened_by: ITEM })], reopened);
    expect(stateWords(row.state)).toBe(
      "Accepted at try 1; to be done again, as a queue decision ordered",
    );
  });

  it("says that the try after it has not been accepted where the run stopped on it", () => {
    const row = only([...waits, ledger("s1", 2, { reopened_by: "follow_up" })], events, {
      status: status({ kind: "halted", halted: { reason: "incident", detail: "d" } }),
    });
    expect(stateWords(row.state)).toBe(
      "Accepted at try 1; try 2, ordered since sizing changed a value it uses, has not been accepted",
    );
    expect(row.gate).toEqual({ kind: "not-run" });
  });

  it("a line of an older run, which names no reopen, reads as it did", () => {
    const old = ledger("s1", 1);
    expect(old.reopenedBy ?? null).toBeNull();
    expect(only([ledger("s1", 0), old], log(planned("s1"))).state).toEqual({
      kind: "attempted",
      attempt: 1,
    });
  });
});

describe("a follow-up that was refused", () => {
  const standing = {
    ...passed,
    merge_commit: FIRST,
    reopened_by: "follow_up",
    follow_up_gate_result: "pass",
    follow_up_review_result: "fail",
  };
  const lines = [
    ...ACCEPTED,
    ledger("s1", 1, { reopened_by: "follow_up" }),
    ledger("s1", 2, { reopened_by: "follow_up", gate_result: "pass" }),
    ledger("s1", 2, standing),
  ];
  const events = log(planned("s1"), merged("s1", 1, FIRST), followUp("s1", 2), {
    kind: "follow_up_ended",
    subtask_id: "s1",
    attempt: 2,
    why: "rejected",
  });

  it("says which try stands and shows the refused try's own results", () => {
    const row = only(lines, events);
    expect(stateWords(row.state)).toBe(
      "Accepted into the design at try 1, which stands: try 2 was not accepted",
    );
    const host = drawn(row);
    expect(cell(host, 5)).toMatch(/pass.*try 1.*fail.*try 2/i);
    expect(cell(host, 4)).toMatch(/pass.*try 1.*pass.*try 2/i);
  });

  it("shows them also where the log could not be read, naming no try it does not know", () => {
    const host = drawn(only(lines, []));
    expect(cell(host, 5)).toMatch(/fail.*follow-up/i);
  });

  it("shows them in the history, on the line that holds them", () => {
    const row = only(lines, events);
    expect(row.history.at(-1)?.line.followUpReview).toBe("fail");
  });

  it("says nothing of a refused try once a later try was accepted", () => {
    const later = [...lines, ledger("s1", 3, { ...standing, merge_commit: SECOND })];
    const row = only(later, [
      ...events,
      { ...log(merged("s1", 3, SECOND))[0], seq: 5 } as RunEvent,
    ]);
    expect(stateWords(row.state)).toBe("Accepted into the design");
    expect(cell(drawn(row), 5)).not.toMatch(/fail/i);
  });
});

describe("a try ordered by a decision", () => {
  const events = log(
    planned("s1"),
    { kind: "stage_entered", subtask_id: "s1", attempt: 1, stage: "review" },
    { kind: "escalated", subtask_id: "s1", item_id: ITEM },
    {
      kind: "decision_taken",
      subtask_id: "s1",
      item_id: ITEM,
      verb: "reject",
      position: null,
      note: "again",
      resolved_by: "kari",
      acts: true,
    },
  );
  const lines = [
    ledger("s1", 1, { gate_result: "pass", review_result: "blocked" }),
    ledger("s1", 2),
  ];

  it("reads in progress while the run is on it, and names who ordered it", () => {
    const row = only(lines, events, { status: working("s1"), queue: decidedAs("reject: again") });
    expect(stateWords(row.state)).toBe("In progress: try 2, ordered by kari");
    expect(row.gate).toEqual({ kind: "not-yet" });
  });

  it("names the try to come before the run has begun it", () => {
    const row = only(lines.slice(0, 1), events, {
      status: working("s1"),
      queue: decidedAs("reject: again"),
    });
    expect(row.state).toMatchObject({ kind: "in-progress", attempt: 2 });
  });

  it("reads decided while the run is on another module", () => {
    const row = only(lines, events, { status: working("s2"), queue: decidedAs("reject: again") });
    expect(row.state.kind).toBe("decided");
  });

  it("an item still open waits, whatever the run is on", () => {
    const open = { ...decidedAs("reject"), decided: [], open: [{ itemId: ITEM }] };
    const row = only(lines, events, {
      status: working("s1"),
      queue: open as unknown as QueueListing,
    });
    expect(row.state.kind).toBe("waiting");
  });

  it("a fixed rule is never told as a person by its signature", () => {
    const row = only(lines, events, { queue: decidedAs("reject: x", RULES_SIGN_AS) });
    expect(stateWords(row.state)).toBe(
      "Decided by a fixed rule of the run: rejected. Not accepted.",
    );
  });
});

describe("a try past the tries a module gets", () => {
  const at4 = [ledger("s1", 3, { ...passed, merge_commit: FIRST }), ledger("s1", 4)];

  it("names the follow-up the harness ordered, and no person", () => {
    const row = only(at4, log(planned("s1"), merged("s1", 3, FIRST), followUp("s1", 4)));
    expect(attemptsWords(row)).toBe("3 of 3, then a follow-up after sizing's change");
  });

  it("names a person's fix where a person's decision ordered it", () => {
    const row = only(
      [ledger("s1", 3), ledger("s1", 4)],
      log(
        planned("s1"),
        { kind: "stage_entered", subtask_id: "s1", attempt: 3, stage: "spawn" },
        { kind: "escalated", subtask_id: "s1", item_id: ITEM },
        {
          kind: "decision_taken",
          subtask_id: "s1",
          item_id: ITEM,
          verb: "reject",
          resolved_by: "kari",
          acts: true,
        },
      ),
    );
    expect(attemptsWords(row)).toBe("3 of 3, then the one fix a person ordered");
  });

  it("does not credit a person with a try begun before the decision", () => {
    const enters = (attempt: number) => ({
      kind: "stage_entered",
      subtask_id: "s1",
      attempt,
      stage: "spawn",
    });
    const ended = {
      kind: "decision_taken",
      subtask_id: "s1",
      item_id: ITEM,
      verb: "reject",
      resolved_by: "kari",
      acts: true,
    };
    const row = only(
      [ledger("s1", 4), ledger("s1", 5)],
      log(planned("s1"), enters(3), enters(4), enters(5), ended),
    );
    expect(attemptsWords(row)).toBe("3 of 3, then 2 more");
  });

  it("credits a decision with the try after it alone", () => {
    const enters = (attempt: number) => ({
      kind: "stage_entered",
      subtask_id: "s1",
      attempt,
      stage: "spawn",
    });
    const ordered = {
      kind: "decision_taken",
      subtask_id: "s1",
      item_id: ITEM,
      verb: "reject",
      resolved_by: "kari",
      acts: true,
    };
    const row = only(
      [ledger("s1", 4), ledger("s1", 5)],
      log(planned("s1"), enters(3), ordered, enters(4), enters(5)),
    );
    expect(attemptsWords(row)).toBe("3 of 3, then the one fix a person ordered, then 1 more");
  });

  it("says no more than that there was one more where the log does not say who ordered it", () => {
    expect(attemptsWords(only(at4, []))).toBe("3 of 3, then 1 more");
  });
});

describe("a try the usage limit stopped", () => {
  const halted = status({
    kind: "halted",
    halted: { reason: "usage_limit", detail: "waits" },
  });
  const ended = (last: Record<string, unknown>) =>
    log(planned("s1"), last, { kind: "halted", reason: "usage_limit", detail: "waits" });
  const session = {
    kind: "session_ended",
    subtask_id: "s1",
    attempt: 1,
    session_id: "x",
    outcome: "infrastructure",
    cause: "usage_limit",
  };

  it("waits for the reset, and its stages are not called not run", () => {
    const row = only([ledger("s1", 1)], ended(session), { status: halted });
    expect(stateWords(row.state)).toBe("Try 1 waits for the usage limit to reset");
    expect(row.gate).toEqual({ kind: "not-yet" });
    expect(row.review).toEqual({ kind: "not-yet" });
  });

  it("a review the limit cut off is still owed, and is no review without a verdict", () => {
    const cut = {
      kind: "review_unavailable",
      subtask_id: "s1",
      attempt: 1,
      cause: "infrastructure",
    };
    const row = only([ledger("s1", 1, { gate_result: "pass" })], ended(cut), { status: halted });
    expect(row.review).toEqual({ kind: "not-yet" });
    expect(row.gate).toEqual({ kind: "recorded", result: "pass" });
  });

  it("is the try before the halt, whatever the log holds after it", () => {
    const after = [
      ...ended(session),
      ...log({ ...session, subtask_id: "s2" }).map((e) => ({ ...e, seq: 9 })),
    ];
    const row = only([ledger("s1", 1)], after, { status: halted });
    expect(stateWords(row.state)).toBe("Try 1 waits for the usage limit to reset");
  });

  it("only the module it stopped on waits, and only for the limit", () => {
    const other = only([ledger("s1", 1)], ended({ ...session, subtask_id: "s2" }), {
      status: halted,
    });
    expect(other.state.kind).toBe("attempted");
    const incident = only([ledger("s1", 1)], ended(session), {
      status: status({ kind: "halted", halted: { reason: "incident", detail: "d" } }),
    });
    expect(incident.state.kind).toBe("attempted");
  });
});

describe("a module that was started again", () => {
  const events = log(planned("s1"), planned("s2"), {
    kind: "subtask_restarted",
    subtask_id: "s1",
    successor: "s1b",
    number: 1,
    by: "kari",
    superseded: [{ subtask_id: "s2", successor: "s2b" }],
  });
  const lines = [
    ledger("s1", 0),
    ledger("s2", 0),
    ledger("s1", 1, { gate_result: "fail" }),
    ledger("s1b", 0),
    ledger("s2b", 0),
    ledger("s1b", 1, { ...passed, merge_commit: FIRST }),
  ];
  const rows = foldLedger(lines, { events, status: status({}), queue: null, budget: 3 });

  it("is one row, at its place in the plan, with where its latest round stands", () => {
    expect(rows.map((r) => [r.id, r.position, r.of])).toEqual([
      ["s1b", 1, 2],
      ["s2b", 2, 2],
    ]);
    expect(rows[0]?.state.kind).toBe("merged");
    expect(rows[1]?.state.kind).toBe("not-started");
    expect(rows[0]?.attempts).toBe(1);
  });

  it("keeps every line of the round before in its history, marked as that round's", () => {
    expect(rows[0]?.history.map((h) => [h.position, h.line.id])).toEqual([
      [1, "s1"],
      [3, "s1"],
      [4, "s1b"],
      [6, "s1b"],
    ]);
    expect(rows.flatMap((r) => r.history)).toHaveLength(lines.length);
    expect(rows[0]?.restarts).toBe(1);
    expect(drawn(rows[0] as SubtaskRow).textContent).toContain("started again");
  });

  it("follows a module started again twice to its last round", () => {
    const twice = [
      ...events,
      ...log({
        kind: "subtask_restarted",
        subtask_id: "s1b",
        successor: "s1c",
        number: 2,
        by: "kari",
        superseded: [],
      }),
    ];
    const folded = foldLedger([...lines, ledger("s1c", 0)], {
      events: twice,
      status: status({}),
      queue: null,
      budget: 3,
    });
    expect(folded.map((r) => r.id)).toEqual(["s1c", "s2b"]);
    expect(folded[0]?.restarts).toBe(2);
  });
});
