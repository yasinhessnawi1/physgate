import { describe, expect, it } from "vitest";

import { graphAt, nodeAt, nodeHistory } from "./graph";

const node = (quantity: Record<string, unknown>) => ({
  revision: 4,
  node: {
    id: "control.loop",
    kind: "component",
    domain: "control",
    owner_role: "control",
    constrains: [],
    quantities: { phase_margin: quantity },
  },
});

const PHASE = {
  value: 0.5534885189031078,
  unit: "rad",
  source: "read off the session's own record",
  written_by: "control",
};

describe("a quantity's record, as the node names it", () => {
  it("is read when the quantity names one", () => {
    const read = nodeAt(
      node({ ...PHASE, series: { record: "loop_nominal", extract: "phase_margin" } }),
    );
    expect(read.provenance.phase_margin?.series).toEqual({
      record: "loop_nominal",
      extract: "phase_margin",
      trace: null,
    });
    const timed = nodeAt(
      node({ ...PHASE, series: { record: "step_nominal", extract: "max_abs", trace: "position" } }),
    );
    expect(timed.provenance.phase_margin?.series?.trace).toBe("position");
  });

  it("is none when the quantity names none", () => {
    expect(nodeAt(node(PHASE)).provenance.phase_margin?.series).toBeNull();
  });

  it("is none, and the node still read, when the reference is malformed", () => {
    for (const series of [
      "loop_nominal",
      { extract: "phase_margin" },
      { record: 7, extract: "phase_margin" },
      { record: "loop_nominal" },
      { record: "loop_nominal", extract: "max", trace: 3 },
      [],
    ]) {
      const read = nodeAt(node({ ...PHASE, series }));
      expect(read.quantities).toEqual([
        ["phase_margin", { value: 0.5534885189031078, unit: "rad" }],
      ]);
      expect(read.provenance.phase_margin?.series).toBeNull();
    }
  });

  it("ignores a field it does not draw, and the graph still reads", () => {
    const graph = graphAt({
      head_revision: 4,
      nodes: {
        "control.loop": node({
          ...PHASE,
          series: { record: "loop_nominal", extract: "phase_margin", later: { a: 1 } },
          a_field_added_later: true,
        }),
      },
    });
    expect(graph.nodes[0]?.provenance.phase_margin?.series?.record).toBe("loop_nominal");
  });
});

describe("the gate call that judged each node", () => {
  const graph = (more: object) =>
    graphAt({ head_revision: 4, nodes: { "control.loop": node(PHASE) }, ...more });

  it("is read by node, and is none for a node or a graph that names none", () => {
    const judged = { "control.loop": { seq: 12, named: false } };
    expect([...graph({ judged }).judged]).toEqual([["control.loop", { seq: 12, named: false }]]);
    expect(graph({ judged: {} }).judged.size).toBe(0);
    expect(graph({}).judged.size).toBe(0);
  });

  it("the checks at the parts' release are read beside it, and are none where a graph names none", () => {
    const line = {
      event: {
        seq: 12,
        subtask_id: "parts",
        attempt: null,
        name: "units",
        check: 1,
        ts: null,
        scope: "subtask",
        gate_mode: "on",
        outcome: "pass",
        blocking: true,
        value: null,
        node: null,
        evaluated: 1,
        reviewer_had_passed: null,
      },
      expected: null,
      message: "every unit is consistent",
      details: { form: "pass", evaluated: 1 },
    };
    expect(graph({ release_checks: [line] }).releaseChecks.map((c) => [c.seq, c.outcome])).toEqual([
      [12, "pass"],
    ]);
    expect(graph({ release_checks: [] }).releaseChecks).toEqual([]);
    expect(graph({}).releaseChecks).toEqual([]);
    expect(() => graph({ release_checks: [{}] })).toThrow();
  });

  it("is refused when it is not a line's number and a yes or no", () => {
    for (const raw of [null, { seq: -1, named: true }, { seq: 3 }, { seq: 3, named: "no" }])
      expect(() => graph({ judged: { "control.loop": raw } })).toThrow();
  });
});

describe("the parts the release's check left open", () => {
  const graph = (more: object) => graphAt({ head_revision: 1, nodes: {}, ...more });

  it("are read by name, and none where the answer names none", () => {
    expect([...graph({ left_open: ["electrical.driver"] }).leftOpen]).toEqual([
      "electrical.driver",
    ]);
    expect(graph({ left_open: [] }).leftOpen.size).toBe(0);
    expect(graph({}).leftOpen.size).toBe(0);
    expect(() => graph({ left_open: [1] })).toThrow();
  });
});

describe("who wrote a revision in a node's history", () => {
  const writers = (...by: unknown[]) =>
    nodeHistory({
      node_id: "control.loop",
      baseline: 1,
      history: by.map((written_by, i) => ({
        revision: i + 1,
        op: "write",
        version: i + 1,
        written_by,
        node: node(PHASE).node,
      })),
    }).history.map((h) => h.writtenBy);

  it("is a person, or a rule of the run, where the server says so", () => {
    expect(writers("person", "rule")).toEqual(["person", "rule"]);
  });

  it("reads an answer that knows no person as before, and no writer it does not know", () => {
    expect(writers("decomposition", { subtask_id: "s1", attempt: 2 }, null)).toEqual([
      "decomposition",
      { subtask: "s1", attempt: 2 },
      null,
    ]);
    expect(() => writers("somebody")).toThrow();
  });
});
