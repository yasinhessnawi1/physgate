/**
 * The design pairs a run plans, a builder held until the design it implements is merged, and its
 * release: each line reads as its own plain sentence, said by the orchestrator, never as an
 * unnamed line.
 */
import { describe, expect, it } from "vitest";

import { runEvent } from "../../api/events";
import { bannedIn } from "../../words/queue";
import { type Row, rowsOf } from "../common/rows";

const MODELS = {
  roleModels: { control: "claude-sonnet-5" },
  decompositionModel: "claude-sonnet-5",
  reviewerModels: {},
};

let next = 0;
/** One event line as the Python loop writes it, with the next sequence number. */
function written(fields: Record<string, unknown>): Record<string, unknown> {
  const seq = next++;
  return {
    seq,
    ts: `2026-11-21T09:00:${String(seq).padStart(2, "0")}.000000Z`,
    run_id: "r",
    gate_mode: "on",
    ...fields,
  };
}

const PLANNED = [
  written({ kind: "subtask_planned", subtask_id: "control", assigned_role: "control" }),
  written({ kind: "subtask_planned", subtask_id: "firmware", assigned_role: "firmware" }),
  written({ kind: "subtask_planned", subtask_id: "third", assigned_role: "firmware" }),
];
const PAIRS = written({
  kind: "design_pairs_planned",
  pairs: [
    { designer: "control", builder: "firmware", nodes: ["control.law"] },
    { designer: "firmware", builder: "third", nodes: ["firmware.law"] },
  ],
});
const MUTUAL = written({
  kind: "design_pairs_planned",
  pairs: [{ designer: "control", builder: "firmware", nodes: ["control.law"] }],
  mutual: [{ designer: "firmware", builder: "control", nodes: ["firmware.timing"] }],
});

const MISORDERED = written({
  kind: "design_pairs_planned",
  pairs: [],
  misordered: [{ designer: "firmware", builder: "control", nodes: ["firmware.timing"] }],
});

function held(why: string, extra: Record<string, unknown> = {}): Record<string, unknown> {
  return written({
    kind: "builder_held",
    subtask_id: "firmware",
    designer: "control",
    nodes: ["control.law"],
    why,
    ...extra,
  });
}

const HELD = {
  escalated: held("escalated", { item_id: "r-control-3" }),
  ended_unmerged: held("ended_unmerged"),
  designer_held: written({
    kind: "builder_held",
    subtask_id: "third",
    designer: "firmware",
    nodes: ["firmware.law"],
    why: "designer_held",
    chain: ["firmware", "control"],
  }),
  not_merged: held("not_merged"),
};
const RELEASED = written({
  kind: "builder_released",
  subtask_id: "firmware",
  designer: "control",
  nodes: ["control.law"],
});

const LINES = [...PLANNED, PAIRS, MUTUAL, MISORDERED, ...Object.values(HELD), RELEASED];

function rows(): readonly Row[] {
  return rowsOf(LINES.map(runEvent), MODELS);
}

function rowOfLine(line: Record<string, unknown>): Row | undefined {
  return rows().find((r) => r.seq === line.seq);
}

const ORCHESTRATOR = { kind: "deterministic", name: "System" };

describe("a builder held until its design is merged reads as its own sentence", () => {
  it("the planned pairs name each builder, its designer and the design's nodes", () => {
    const row = rowOfLine(PAIRS);
    expect(row?.sentence).toBe("Planned 2 design hand-offs between design tasks");
    expect(row?.meta).toBe("");
    expect(row?.moreLabel).toBe("Which ones");
    expect(row?.more).toBe(
      "Firmware task 1 builds the control task's design (Control law); Firmware task 2 builds the firmware task 1's design (Firmware law)",
    );
    // A plan that holds no warning is a planning step the timeline may fold.
    expect(row?.plumbing).toBe(true);
    expect(row?.actor).toEqual(ORCHESTRATOR);
  });

  it("a naming the other way round is shown beside its pair, holding nothing", () => {
    const row = rowOfLine(MUTUAL);
    expect(row?.sentence).toBe("Planned 1 design hand-off between design tasks");
    expect(row?.more).toBe(
      "Firmware task 1 builds the control task's design (Control law); Control task also names Firmware timing of the firmware task 1's, which holds nothing",
    );
  });

  it("a suspected misorder is said as a plain sentence naming both modules and asks for a check", () => {
    const row = rowOfLine(MISORDERED);
    expect(row?.sentence).toBe(
      "The plan lists the control task before the firmware task 1, whose design it may build: check the order",
    );
    expect(row?.more).toBe("Firmware timing of the firmware task 1's");
    // A warning is never folded away with the planning steps.
    expect(row?.plumbing).toBe(false);
    expect(row?.actor).toEqual(ORCHESTRATOR);
    expect(runEvent(MISORDERED).kind).toBe("design_pairs_planned");
  });

  it.each([
    [
      "escalated",
      "Firmware task 1 is held until the control task's design is accepted: the control task is with a person",
      "builds Control law",
    ],
    [
      "ended_unmerged",
      "Firmware task 1 is held for good: the control task ended without being accepted, so there is no design to build",
      "builds Control law",
    ],
    [
      "designer_held",
      "Firmware task 2 is held for good: the firmware task 1 is itself held for good, through Firmware task 1, then Control task",
      "builds Firmware law",
    ],
    [
      "not_merged",
      "Firmware task 1 is held until the control task's design is accepted",
      "builds Control law",
    ],
  ] as const)("held as %s", (why, says, meta) => {
    const row = rowOfLine(HELD[why]);
    expect(row?.sentence).toBe(says);
    expect(row?.meta).toBe(meta);
    expect(row?.depth).toBe(1);
    expect(row?.actor).toEqual(ORCHESTRATOR);
  });

  it("the release says the design was accepted", () => {
    const row = rowOfLine(RELEASED);
    expect(row?.sentence).toBe("Firmware task 1 released: the control task's design was accepted");
    expect(row?.meta).toBe("builds Control law");
    expect(row?.subtask).toBe("firmware");
    expect(row?.actor).toEqual(ORCHESTRATOR);
  });

  it("no line of the three reads as an unnamed line", () => {
    const kinds = [PAIRS, ...Object.values(HELD), RELEASED].map((l) => runEvent(l).kind);
    expect(kinds).not.toContain("other");
  });

  it("a reason the loop does not write is refused, not shown", () => {
    expect(() => runEvent(held("approved"))).toThrow();
  });

  it("no row uses a word that claims more than the record", () => {
    const said = rows()
      .map((r) => `${r.sentence} ${r.meta}`)
      .join("\n");
    expect(bannedIn(said)).toEqual([]);
  });
});
