// @vitest-environment happy-dom
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { RunEvent } from "../../api/events";
import type { QueueItem } from "../../api/queue";
import type { ModuleCompletion, RunStatus } from "../../api/run";
import { costRecord, type LedgerLine } from "../../api/records";
import { namesACommand } from "../../rules/commands";
import { EngineWords } from "../common/engine";
import { haltOwedWords, inProgress } from "../common/runs";
import type { RunRead } from "./data";
import { CostSoFar, NeedsYou, StripLegend, statusWords } from "./Home";
import { runEnd, runEndWords, waitingFor } from "./runEnd";
import { NoRunsYet } from "./NoRunsYet";
import { STRIP_STATES, STRIP_WORDS, strip, stripCounts } from "./strip";

/** A status with no halt owed, in a run that plans no subtask declaring completion. */
const NOT_DECLARING = {
  owedHalt: null,
  completion: { owner: false, modules: [] },
  waiting: [],
  superseded: {},
} as const;

const line = (id: string, attempts: number, mergeCommit: string | null = null): LedgerLine => ({
  id,
  role: "electrical",
  attempts,
  gate: null,
  review: null,
  mergeCommit,
});

describe("Home with no run yet", () => {
  it("leads with starting a project, drawn disabled and said to be coming", () => {
    const html = renderToStaticMarkup(<NoRunsYet />);
    expect(html).toContain("No runs yet");
    expect(html.indexOf("Start a project")).toBeLessThan(html.indexOf("Coming soon"));
    expect(html).toMatch(/<button[^>]*disabled/);
  });

  it("names no terminal command", () => {
    expect(namesACommand(renderToStaticMarkup(<NoRunsYet />))).toBe(false);
  });
});

describe("the active run's subtask strip reads each subtask's state from the records", () => {
  const events: RunEvent[] = [{ seq: 9, ts: "t", kind: "escalated", subtask: "s2", itemId: "q" }];
  const lines = [
    line("s1", 0),
    line("s2", 0),
    line("s3", 0),
    line("s1", 1),
    line("s1", 1, "abc1234"),
    line("s2", 3),
    line("s3", 1),
    line("s4", 0),
    line("s5", 2),
  ];
  const cells = strip(lines, events, {
    kind: "attempt",
    subtask: "s3",
    halted: null,
    ...NOT_DECLARING,
  });

  it("one cell per subtask, in the order they first appear, each in one state", () => {
    expect(cells.map((c) => [c.subtask, c.state])).toEqual([
      ["s1", "merged"],
      ["s2", "set-aside"],
      ["s3", "running"],
      ["s4", "not-started"],
      ["s5", "tried"],
    ]);
  });

  it("counts every state as k of n, never as a percentage", () => {
    expect(stripCounts(cells)).toEqual({
      merged: 1,
      "merged-unapproved": 0,
      rejected: 0,
      "rejected-by-rule": 0,
      "set-aside": 1,
      running: 1,
      tried: 1,
      "not-started": 1,
    });
    expect(STRIP_WORDS["set-aside"]).toBe("set aside for a decision");
  });

  it("the legend as drawn reads each state as k of n, labelled a view, and never a percentage", () => {
    const html = renderToStaticMarkup(<StripLegend cells={cells} counts={stripCounts(cells)} />);
    const text = html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
    // A state no subtask is in that only some runs have (rejected) is left out of the legend.
    for (const state of STRIP_STATES.filter((s) => cells.some((c) => c.state === s)))
      expect(text).toContain(`${STRIP_WORDS[state]} 1 of 5`);
    for (const state of ["merged-unapproved", "rejected", "rejected-by-rule"] as const)
      expect(text).not.toContain(STRIP_WORDS[state]);
    expect(text).not.toMatch(/%|percent|per cent/i);
    expect(html).toContain('aria-label="View: subtasks by state, counted from the ledger"');
  });
});

describe("the active run's cost so far", () => {
  const LINE = {
    usd: "0.25",
    nok: "2.37",
    basis: "list_price_estimate",
    prices_date: "2026-10-16",
    partial: false,
    rows: [{ model: "claude-sonnet-5", tokens: { output_tokens: 4 }, usd: "0.25" }],
    reconciliation: { unread: ["reviewer:b"], ttl_unread: ["reviewer:b", "session:a"] },
    lower_bound: true,
  };
  const SOURCE = { id: "run r-1", commit: "0123456789abcdef" };

  it("says it is a lower bound, and by how many calls, when the server could not price every call", () => {
    const html = renderToStaticMarkup(<CostSoFar cost={costRecord(LINE)} source={SOURCE} />);
    expect(html).toContain("Lower bound: the cost may be higher.");
    expect(html).toContain(
      "2 calls counted at the lowest rate, since what they paid could not be read",
    );
    expect(html).not.toContain("not priced at the rate");
    expect(html).toContain("price sheet of 2026-10-16");
    // The figure itself reads "at least", before its number.
    expect(html).toMatch(/class="pg-at-least">at least<\/span>.*0\.25/s);
  });

  it("says a response was cut off, and counts no call unpriced, when that alone bounds it", () => {
    const cut = costRecord({
      ...LINE,
      reconciliation: { unread: [], ttl_unread: [] },
      not_in_binary_totals_billing_unknown: {
        "reviewer:b": {
          input_tokens: 2,
          output_tokens: 1,
          cache_read_input_tokens: 0,
          cache_creation_input_tokens: 55515,
        },
      },
    });
    const html = renderToStaticMarkup(<CostSoFar cost={cut} source={SOURCE} />);
    expect(html).toContain(
      "A response was cut off by a connection error; its tokens are listed separately and the cost shown is a lower bound.",
    );
    expect(html).not.toContain("0 calls");
    expect(html).toMatch(/class="pg-at-least">at least<\/span>.*0\.25/s);
  });

  it("says nothing of a bound when every call was priced", () => {
    const whole = costRecord({ ...LINE, lower_bound: false, reconciliation: null });
    expect(renderToStaticMarkup(<CostSoFar cost={whole} source={SOURCE} />)).not.toContain(
      "Lower bound",
    );
    expect(renderToStaticMarkup(<CostSoFar cost={whole} source={SOURCE} />)).not.toContain(
      "at least",
    );
  });
});

describe("the engine a run ran on", () => {
  it("is not recorded by any run today, and the cell says so rather than naming one", () => {
    const html = renderToStaticMarkup(<EngineWords auth="api_key" />);
    expect(html).toContain("not recorded by this run");
    expect(html).toContain("api_key");
    expect(html).not.toMatch(/claude|code/i);
  });
});

describe("a run that ended is Complete only when everything merged, the whole design passed and nothing waits", () => {
  const planned = (seq: number, subtask: string): RunEvent => ({
    seq,
    ts: "t",
    kind: "subtask_planned",
    subtask,
    role: "control",
  });
  const merged = (seq: number, subtask: string): RunEvent => ({
    seq,
    ts: "t",
    kind: "merged",
    subtask,
    attempt: 1,
    mergeCommit: null,
  });
  const decomposed = (n: number): RunEvent => ({
    seq: 0,
    ts: "t",
    kind: "decomposed",
    model: "m",
    subtasks: n,
    interfaceNodes: [],
  });
  const gate = (verdict: string): RunEvent => ({
    seq: 20,
    ts: "t",
    kind: "integration_gate_ran",
    verdict,
    mode: "on",
  });
  const skipped: RunEvent = {
    seq: 20,
    ts: "t",
    kind: "integration_gate_skipped",
    reason: "not_all_merged",
  };
  const escalated: RunEvent = { seq: 15, ts: "t", kind: "escalated", subtask: "c", itemId: "q" };
  const all = [decomposed(2), planned(1, "c"), planned(2, "f"), merged(3, "c"), merged(4, "f")];
  const words = (events: RunEvent[], open: number | null) =>
    runEndWords(runEnd(events, open, NOT_DECLARING.completion));

  it("without a subtask declaring completion, everything merged and passed is never Complete", () => {
    expect(runEnd([...all, gate("pass")], 0, NOT_DECLARING.completion)).toEqual({
      kind: "all-merged",
    });
    expect(words([...all, gate("pass")], 0)).toBe("All merged · gate passed");
  });

  it("one subtask escalated and the design not gated: Ended, with what waits for the person", () => {
    const events = [
      decomposed(2),
      planned(1, "c"),
      planned(2, "f"),
      escalated,
      merged(4, "f"),
      skipped,
    ];
    expect(words(events, 1)).toBe("Ended · 1 waiting for you");
  });

  it("everything merged but the whole-design gate failed, with an item open: not Complete", () => {
    expect(words([...all, gate("fail")], 1)).toBe("Ended · 1 waiting for you");
  });

  it("a whole-design verdict that is not a pass, such as warn, is not Complete", () => {
    expect(words([...all, gate("warn")], 0)).toBe("Ended · the whole-design gate did not pass");
  });

  it("everything merged and passed but the queue could not be read: not Complete", () => {
    expect(words([...all, gate("pass")], null)).toBe("Ended · its queue was not read");
  });

  it("everything merged but the whole design never gated is not Complete", () => {
    expect(words([...all, skipped], 0)).toBe("Ended · the whole design was not gated");
  });

  it("fewer subtasks planned in the log than the decomposition announced is never Complete", () => {
    const events = [
      decomposed(3),
      planned(1, "c"),
      planned(2, "f"),
      merged(3, "c"),
      merged(4, "f"),
      gate("pass"),
    ];
    expect(words(events, 0)).toBe("Ended · log incomplete: 2 of 3 subtasks planned");
  });

  it("subtasks not merged and none open says how many merged, and how many were set aside and decided", () => {
    const events = [
      decomposed(2),
      planned(1, "c"),
      planned(2, "f"),
      escalated,
      merged(4, "f"),
      skipped,
    ];
    expect(words(events, 0)).toBe("Ended · 1 of 2 merged · 1 set aside, decided");
    expect(
      words([decomposed(2), planned(1, "c"), planned(2, "f"), merged(3, "f"), skipped], 0),
    ).toBe("Ended · 1 of 2 merged");
  });

  it("a queue that could not be read counts the subtasks the log set aside", () => {
    const events = [
      decomposed(2),
      planned(1, "c"),
      planned(2, "f"),
      escalated,
      merged(4, "f"),
      skipped,
    ];
    expect(words(events, null)).toBe("Ended · 1 set aside for a person");
  });

  it("a log with nothing planned is never Complete", () => {
    expect(words([], 0)).toBe("Ended · nothing was planned");
  });
});

describe("a run that declares completion reads Complete only as its record says", () => {
  const module = (
    subtask: string,
    state: ModuleCompletion["state"],
    open: ModuleCompletion["open"] = [],
    sizing = false,
  ): ModuleCompletion => ({ subtask, sizing, state, open });
  const declaring = (...modules: ModuleCompletion[]) => ({ owner: true, modules });
  const words = (completion: RunStatus["completion"], open: number | null = 0) =>
    runEndWords(runEnd([], open, completion));
  const pair = { name: "contract", reason: "drive to fw: its latest contract result failed" };
  const scope = { name: "system_scope", reason: "the system-scope result failed at power" };

  it("every module but sizing's completed and nothing open: Complete", () => {
    const sizing = module("budget", "not_declared", [], true);
    expect(words(declaring(sizing, module("drive", "complete"), module("fw", "complete")))).toBe(
      "Complete",
    );
  });

  it("a module merged but not completed is not Complete, and says why", () => {
    expect(words(declaring(module("drive", "complete"), module("fw", "not_declared")))).toBe(
      "Ended · fw not complete: integration did not declare it complete",
    );
  });

  it("a failed pair withholds completion, named by the registry's own reason", () => {
    const end = declaring(module("drive", "withheld", [pair]), module("fw", "withheld", [pair]));
    expect(words(end)).toBe(`Ended · drive not complete: ${pair.reason}`);
  });

  it("under observe a failed system-scope result withholds completion, and says so", () => {
    expect(words(declaring(module("drive", "withheld", [scope])))).toBe(
      `Ended · drive not complete: ${scope.reason}`,
    );
  });

  it("under off completion has no system-scope precondition: Complete with no gate line", () => {
    expect(words(declaring(module("drive", "complete")))).toBe("Complete");
  });

  it("an open item, or a queue not read, keeps a completed run from Complete", () => {
    expect(words(declaring(module("drive", "complete")), 1)).toBe("Ended · 1 waiting for you");
    expect(words(declaring(module("drive", "complete")), null)).not.toBe("Complete");
  });
});

describe("an item a reopen superseded waits for no one", () => {
  const status: RunStatus = {
    kind: "done",
    subtask: null,
    halted: null,
    owedHalt: null,
    completion: {
      owner: true,
      modules: [{ subtask: "drive", sizing: false, state: "complete", open: [] }],
    },
    waiting: [],
    superseded: { "r-contract-2": "r-contract-1" },
  };
  const item = (itemId: string) => ({ itemId }) as QueueItem;
  const read = (...open: QueueItem[]) =>
    ({
      status: { ok: true, value: status },
      events: { ok: true, value: [] },
      queue: { ok: true, value: { open, decisions: [] } },
    }) as unknown as RunRead;
  const said = (r: RunRead) => renderToStaticMarkup(<>{statusWords(r)}</>);

  it("a completed run whose only open item is superseded reads Complete", () => {
    expect(said(read(item("r-contract-2")))).toBe(said(read()));
    expect(said(read())).toContain("Complete");
    expect(said(read())).not.toContain("Ended");
  });

  it("an open item a decision can act on still waits, beside a superseded one", () => {
    expect(said(read(item("r-contract-2"), item("r-fw-1")))).toContain("Ended · 1 waiting for you");
  });

  it("only the items the status names as superseded are not counted", () => {
    expect(waitingFor([item("r-contract-2"), item("r-fw-1")], status.superseded)).toBe(1);
    expect(waitingFor([item("r-contract-2")], {})).toBe(1);
    expect(waitingFor(null, status.superseded)).toBeNull();
  });
});

describe("a run that owes a halt", () => {
  const owing: RunStatus = {
    kind: "halt",
    subtask: null,
    halted: null,
    owedHalt: { cause: "declaration_mismatch", subtask: null },
    completion: NOT_DECLARING.completion,
    waiting: [],
    superseded: {},
  };

  it("is not in progress, and says a halt is owed with its cause", () => {
    expect(inProgress(owing)).toBe(false);
    expect(haltOwedWords(owing)).toBe("Halt owed · declaration_mismatch");
    expect(haltOwedWords({ ...owing, owedHalt: null })).toBeNull();
  });
});

describe("a run halted on the account's usage limit", () => {
  const halted = (reason: string): RunRead =>
    ({
      status: {
        ok: true,
        value: { kind: "halted", subtask: null, halted: { reason, detail: "d" }, ...NOT_DECLARING },
      },
      events: { ok: true, value: [] },
      queue: { ok: true, value: { open: [], decisions: [] } },
    }) as unknown as RunRead;
  const said = (r: RunRead) => renderToStaticMarkup(<>{statusWords(r)}</>);

  it("says it waits for the limit to reset, in plain words; any other halt by its reason", () => {
    expect(said(halted("usage_limit"))).toContain("Waiting for the usage limit to reset");
    expect(said(halted("usage_limit"))).not.toContain("usage_limit");
    expect(said(halted("infrastructure_exhausted"))).toContain("every retry was used");
  });
});

describe("Home's list of what needs a person", () => {
  const waits = (id: string, source: string) => ({ itemId: id, source }) as unknown as QueueItem;
  const drawn = (open: readonly QueueItem[], told: Partial<RunStatus> | null) => {
    const read = {
      run: { root: 0, name: "bench" },
      queue: { ok: true, value: { open, decided: [] } },
      status:
        told === null
          ? { ok: false, refusal: { status: 500, error: "no", context: {} } }
          : { ok: true, value: { ...NOT_DECLARING, kind: "done", halted: null, ...told } },
    } as unknown as RunRead;
    const host = document.createElement("div");
    host.innerHTML = renderToStaticMarkup(<NeedsYou reads={[read]} labels={new Map()} />);
    return {
      items: [...host.querySelectorAll(".pg-need-link")].map((a) =>
        new URLSearchParams(a.getAttribute("href")?.split("?")[1]).get("item"),
      ),
      text: host.textContent,
    };
  };
  const both = [waits("review", "review_unavailable"), waits("drawing", "drawing_release")];

  it("leaves out an item another decision superseded", () => {
    expect(drawn(both, { superseded: { review: "x" } }).items).toEqual(["drawing"]);
  });

  it("leaves out a run's own items once it ended where decisions are only recorded", () => {
    const { items, text } = drawn(both, { acts: false });
    expect(items).toEqual(["drawing"]);
    expect(text).toMatch(/^Needs youView: 1 queue item.* waiting/s);
    expect(drawn(both.slice(0, 1), { acts: false }).text).toContain(
      "No queue item is waiting in the runs read.",
    );
  });

  it("keeps every item where the status was not read or does not say", () => {
    expect(drawn(both, null).items).toEqual(["review", "drawing"]);
    expect(drawn(both, {}).items).toEqual(["review", "drawing"]);
  });
});
