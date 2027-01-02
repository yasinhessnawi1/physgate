// @vitest-environment happy-dom
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import {
  type GraphDiff,
  nodeAt,
  type NodeGate,
  type NodeRecord,
  type Writer,
} from "../../api/graph";
import type { RunConfig } from "../../api/records";
import type { GateCheck } from "../../api/run";
import { GraphNode } from "../../design/components/graph/GraphNode";
import type { Quantity } from "../../design/quantity";
import { quantityRows, recordedPairDiffers } from "./compare";
import { DiffView } from "./DiffView";
import { edgesOf, missingTargets } from "./edges";
import { currentAttempt, NodeInspector } from "./NodeInspector";
import { GATE_NOTES, NodesTable } from "./NodesTable";
import { checksOf, nodeVerdicts, noVerdict, TOGETHER, verdictWords } from "./verdicts";

const SOURCE = { id: "run r-1", commit: "0123456789abcdef" };

/** The markup with every fold taken out: what a person sees before opening one. */
const unfolded = (html: string) => html.replace(/<details[\s\S]*?<\/details>/g, "");

function node(
  id: string,
  constrains: string[],
  quantities: [string, Quantity][],
  revision = 3,
  domain: NodeRecord["domain"] = "electrical",
): NodeRecord {
  return {
    id,
    kind: "component",
    domain,
    owner: "electrical",
    revision,
    provenance: Object.fromEntries(
      quantities.map(([name]) => [
        name,
        { source: "datasheet", writtenBy: "electrical", series: null },
      ]),
    ),
    constrains,
    quantities,
  };
}

const CONFIG: RunConfig = {
  manifestId: "m",
  runId: "r-1",
  gateMode: "on",
  harnessCommit: "0123456789abcdef",
  auth: "api_key",
  briefSha256: "a",
  seed: 7,
  roleModels: { electrical: "claude-sonnet-5" },
  decompositionModel: "claude-sonnet-5",
  reviewerModels: {},
  osLayer: null,
  repairBudget: null,
};

function check(seq: number, node: string | null, outcome: GateCheck["outcome"]): GateCheck {
  return {
    seq,
    subtask: "s1",
    attempt: 1,
    name: "power",
    check: 4,
    ts: null,
    scope: "module",
    mode: "on",
    outcome,
    blocking: true,
    value: null,
    node,
    evaluated: null,
    reviewerHadPassed: null,
    expected: null,
    message: "power drawn exceeds the supply",
    details: { form: "power", evaluated: null, quantities: [], low: null, high: null },
  };
}

const DRIVE = node(
  "electrical.drive",
  ["electrical.battery", "electrical.typo"],
  [["power_draw", { value: 7.5, unit: "W" }]],
);
const NODES: NodeRecord[] = [
  DRIVE,
  node("electrical.battery", [], [["energy_capacity", { value: 20, unit: "W*h" }]]),
  node("electrical.motor", ["electrical.drive"], [["power_draw", { value: 7.5, unit: "W" }]]),
];

describe("a node's edges, both ways", () => {
  it("lists what it constrains and what constrains it, and a target the graph lacks", () => {
    const edges = edgesOf("electrical.drive", NODES);
    expect(edges.constrains.map((e) => [e.id, e.node === null])).toEqual([
      ["electrical.battery", false],
      ["electrical.typo", true],
    ]);
    expect(edges.constrainedBy.map((e) => e.id)).toEqual(["electrical.motor"]);
    expect(missingTargets(NODES)).toEqual([["electrical.drive", "electrical.typo"]]);
  });
});

describe("a node's verdict is the gate's latest record of it, and none is never a pass", () => {
  it("reads the latest gate line that names the node", () => {
    const checks = [
      check(10, "electrical.drive", "pass"),
      check(20, "electrical.drive", "fail"),
      check(20, "electrical.drive", "unchecked"),
      check(20, "electrical.battery", "unchecked"),
      check(30, null, "pass"),
    ];
    const verdicts = nodeVerdicts(checks);
    expect(verdicts.get("electrical.drive")).toEqual({ verdict: "fail", partUnchecked: true });
    expect(verdicts.get("electrical.battery")).toEqual({
      verdict: "unchecked",
      partUnchecked: false,
    });
    expect(verdicts.has("electrical.motor")).toBe(false);
    const latest = checksOf("electrical.drive", checks);
    if (noVerdict(latest)) throw new Error("no call was named");
    expect(latest.map((c) => c.seq)).toEqual([20, 20]);
  });

  it("a pass over records of which some were left unchecked is a pass over part of the node", () => {
    const verdicts = nodeVerdicts([
      check(5, "electrical.drive", "pass"),
      check(5, "electrical.drive", "unchecked"),
      check(5, "electrical.battery", "pass"),
    ]);
    expect(verdicts.get("electrical.drive")).toEqual({ verdict: "pass", partUnchecked: true });
    expect(verdicts.get("electrical.battery")).toEqual({ verdict: "pass", partUnchecked: false });
    const drive = verdicts.get("electrical.drive");
    const battery = verdicts.get("electrical.battery");
    if (drive === undefined || battery === undefined) throw new Error("verdicts missing");
    // The card says so beside its badge; a whole pass says nothing more.
    const html = renderToStaticMarkup(
      <GraphNode
        id="electrical.drive"
        label="Drive"
        domain="electrical"
        verdict="pass"
        partUnchecked
      />,
    );
    expect(html).toContain("part unchecked");
    expect(
      renderToStaticMarkup(
        <GraphNode id="electrical.battery" label="Battery" domain="electrical" verdict="pass" />,
      ),
    ).not.toContain("part unchecked");
    // The command palette says what the gate would have done under observe, never a plain pass.
    expect(verdictWords(drive, "on")).toBe("pass · part unchecked");
    expect(verdictWords(drive, "observe")).toBe("would pass · part unchecked");
    expect(verdictWords(battery, "observe")).toBe("would pass");
    expect(verdictWords({ verdict: "unchecked", partUnchecked: false }, "observe")).toBe(
      "unchecked",
    );
  });
});

describe("a part is read from the call that judged it as the graph holds it", () => {
  // The drive failed at one try and was repaired at the next, whose call passed and named nothing.
  const REPAIRED = [check(10, "electrical.drive", "fail"), check(20, null, "pass")];
  const by = (seq: number, named: boolean): ReadonlyMap<string, NodeGate> =>
    new Map([["electrical.drive", { seq, named }]]);
  const words = "checked together with others, nothing found on it";
  const inspect = (checks: GateCheck[], judged: ReadonlyMap<string, NodeGate>, config = CONFIG) =>
    renderToStaticMarkup(
      <NodeInspector
        node={DRIVE}
        nodes={NODES}
        checks={checks}
        judged={judged}
        config={config}
        history={null}
        historyRoute={null}
        onHistoryAgain={() => undefined}
        source={SOURCE}
        runLabel="Run 1"
        diffHref={() => "#"}
        nodeHref={() => "#"}
      />,
    );
  const table = (checks: GateCheck[], judged: ReadonlyMap<string, NodeGate>, mode = CONFIG) =>
    renderToStaticMarkup(
      <NodesTable
        nodes={NODES}
        all={NODES}
        verdicts={nodeVerdicts(checks, judged)}
        gateMode={mode.gateMode}
        source={SOURCE}
        hrefFor={(id) => `#${id}`}
      />,
    );

  it("no record of that call names it: said in words, with no verdict, in every view", () => {
    const judged = by(20, false);
    expect(nodeVerdicts(REPAIRED, judged).get("electrical.drive")).toBe(TOGETHER);
    for (const mode of ["on", "observe"] as const) {
      expect(verdictWords(TOGETHER, mode)).toBe(words);
      const config = { ...CONFIG, gateMode: mode };
      const panel = inspect(REPAIRED, judged, config);
      expect(panel).toContain("Checked together with others, nothing found on it.");
      const list = table(REPAIRED, judged, config);
      expect(list).toContain(words);
      expect(list.match(/no check on record/g)).toHaveLength(NODES.length - 1);
      expect(list).not.toContain(GATE_NOTES.unchecked);
      // The column's own explanation is the glossary's, so only the rows are read.
      for (const html of [panel, list.slice(list.indexOf("<tbody>"))]) {
        expect(html).not.toContain("pg-verdict-");
        expect(html).not.toContain("pg-gate-");
        expect(html).not.toContain("✓");
        expect(html).not.toMatch(/\bpass(ed)?\b/i);
      }
    }
    const card = renderToStaticMarkup(
      <GraphNode id="electrical.drive" label="Drive" domain="electrical" note={words} />,
    );
    expect(card).toContain(words);
    expect(card).not.toMatch(/pg-verdict|✓|\bpass/i);
  });

  it("no record names it and no call is known for it: no check of it is on record", () => {
    const panel = inspect([check(20, null, "pass")], new Map());
    expect(panel).toContain("No check of these values is on record.");
    expect(panel).not.toContain("does not check these values");
    // The gate has no rule for it: its own unchecked record says so, with the reason.
    const unchecked = inspect([check(20, "electrical.drive", "unchecked")], new Map());
    expect(unchecked).toContain("Why not checked?");
    expect(unchecked).not.toContain("on record");
    const off = inspect([], new Map(), { ...CONFIG, gateMode: "off" });
    expect(off).toContain("The physics gate was off in this run.");
    expect(off).not.toContain("on record");
  });

  it("a record of that call names it: that record is shown, not a later try's", () => {
    const checks = [
      check(10, "electrical.drive", "warn"),
      check(10, "electrical.drive", "unchecked"),
      check(30, "electrical.drive", "fail"),
    ];
    expect(nodeVerdicts(checks, by(10, true)).get("electrical.drive")).toEqual({
      verdict: "warn",
      partUnchecked: true,
    });
    const panel = inspect(checks, by(10, true));
    expect(panel).toContain("pg-verdict-warn");
    expect(panel).not.toContain("pg-verdict-fail");
  });

  it("no call is known for it: the latest record that names it stays, a fail among them", () => {
    expect(nodeVerdicts(REPAIRED, new Map()).get("electrical.drive")).toEqual({
      verdict: "fail",
      partUnchecked: false,
    });
    expect(inspect(REPAIRED, new Map())).toContain("pg-verdict-fail");
    expect(table(REPAIRED, new Map())).toContain("pg-verdict-fail");
  });

  it("the records read do not hold the call, or say otherwise of it: the same", () => {
    const fail = { verdict: "fail", partUnchecked: false };
    const seen = (seq: number, named: boolean) =>
      nodeVerdicts(REPAIRED, by(seq, named)).get("electrical.drive");
    expect(seen(40, false)).toEqual(fail);
    expect(seen(40, true)).toEqual(fail);
    expect(seen(20, true)).toEqual(fail);
    expect(seen(10, false)).toEqual(fail);
  });

  it("the gate was off: nothing is said of a part", () => {
    const off = { ...CONFIG, gateMode: "off" as const };
    expect(inspect(REPAIRED, by(20, false), off)).not.toContain("ogether with others");
    expect(table(REPAIRED, by(20, false), off)).not.toContain(words);
  });
});

describe("a part a person stated is read from the gate's check at its release", () => {
  const by = (seq: number, named: boolean): ReadonlyMap<string, NodeGate> =>
    new Map([["electrical.drive", { seq, named }]]);
  const clean = [check(5, null, "pass")];
  const found = [check(5, null, "pass"), check(5, "electrical.drive", "warn")];
  const inspect = (
    checks: GateCheck[],
    judged: ReadonlyMap<string, NodeGate>,
    release: GateCheck[],
  ) =>
    renderToStaticMarkup(
      <NodeInspector
        node={DRIVE}
        nodes={NODES}
        checks={checks}
        judged={judged}
        releaseChecks={release}
        config={CONFIG}
        history={null}
        historyRoute={null}
        onHistoryAgain={() => undefined}
        source={SOURCE}
        runLabel="Run 1"
        diffHref={() => "#"}
        nodeHref={() => "#"}
      />,
    );

  it("nothing found on it: said as of any part, never as a pass", () => {
    expect(nodeVerdicts([], by(5, false), clean).get("electrical.drive")).toBe(TOGETHER);
    const panel = inspect([], by(5, false), clean);
    expect(panel).toContain("Checked together with others, nothing found on it.");
    expect(panel).not.toContain("pg-verdict-");
  });

  it("a finding on it is shown as any other finding", () => {
    expect(nodeVerdicts([], by(5, true), found).get("electrical.drive")).toEqual({
      verdict: "warn",
      partUnchecked: false,
    });
    expect(inspect([], by(5, true), found)).toContain("pg-verdict-warn");
  });

  it("a part the server names no such call of is never read from it", () => {
    expect(nodeVerdicts([], new Map(), found).has("electrical.drive")).toBe(false);
    expect(inspect([], new Map(), found)).toContain("No check of these values is on record.");
    const tried = [check(3, "electrical.drive", "fail")];
    expect(nodeVerdicts(tried, new Map(), found).get("electrical.drive")).toEqual({
      verdict: "fail",
      partUnchecked: false,
    });
  });
});

describe("the try that wrote a part's present values", () => {
  const wrote = (writtenBy: Writer) =>
    currentAttempt(
      {
        ok: true,
        value: {
          nodeId: DRIVE.id,
          baseline: 0,
          history: [{ revision: DRIVE.revision, op: "write", version: 1, writtenBy, node: DRIVE }],
        },
      },
      DRIVE,
    );

  it("is no try where a person or a rule stated them, the plan gave them, or nobody is recorded", () => {
    expect(wrote({ subtask: "s1", attempt: 2 })).toEqual({ subtask: "s1", attempt: 2 });
    for (const writer of ["person", "rule", "decomposition", null] as const)
      expect(wrote(writer)).toBeNull();
  });
});

describe("the node inspector", () => {
  const html = renderToStaticMarkup(
    <NodeInspector
      node={DRIVE}
      nodes={NODES}
      checks={[check(20, "electrical.drive", "fail"), check(20, "electrical.drive", "unchecked")]}
      config={CONFIG}
      history={{
        ok: true,
        value: {
          nodeId: "electrical.drive",
          baseline: 1,
          history: [
            { revision: 1, op: "create", version: 1, writtenBy: "decomposition", node: DRIVE },
            {
              revision: 3,
              op: "write",
              version: 2,
              writtenBy: { subtask: "s1", attempt: 2 },
              node: DRIVE,
            },
          ],
        },
      }}
      historyRoute="/x"
      onHistoryAgain={() => undefined}
      source={SOURCE}
      runLabel="Run 16 Oct, 13:58"
      diffHref={(a, b) => `#d${String(a)}-${String(b)}`}
      nodeHref={(id) => `#${id}`}
    />,
  );

  it("leads with the label, the key copyable in the technical details", () => {
    expect(html.indexOf("Drive")).toBeLessThan(html.indexOf("electrical.drive"));
    expect(html).toContain("Copy electrical.drive");
    expect(html).toContain("Technical details");
    expect(unfolded(html)).not.toContain("electrical.drive");
    expect(unfolded(html)).not.toContain("seq 20");
  });

  it("names each value in words with its figure; who set it, from what, behind a fold", () => {
    expect(unfolded(html)).toContain("Power draw");
    expect(unfolded(html)).toContain("pg-quantity");
    expect(html).toContain("<summary>Why this value?</summary>");
    expect(html).toContain("Set by");
    expect(html).toContain("Electrical agent");
    expect(html).toContain("claude-sonnet-5");
    expect(html).toContain("pg-source");
    expect(unfolded(html)).not.toContain("Set by");
    expect(unfolded(html)).not.toContain("power_draw");
  });

  it("lists its gate checks, unchecked after the separator, a fail never folded", () => {
    expect(html.indexOf("pg-verdict-fail")).toBeLessThan(html.indexOf("pg-sep"));
    expect(html.indexOf("pg-sep")).toBeLessThan(html.indexOf("pg-verdict-unchecked"));
    expect(unfolded(html)).toContain("pg-verdict-fail");
  });

  it("shows the limits both ways, and a target not in the graph", () => {
    expect(html).toContain("Sets a limit on");
    expect(html).toContain("Limited by");
    expect(html).toContain("not in the graph at this revision");
    expect(html).toContain("Motor");
  });

  it("shows its history, newest first, each with its writer and what changed", () => {
    expect(html.indexOf("r3")).toBeLessThan(html.indexOf("Created at revision r1"));
    expect(html).toContain("What changed r1 → r3");
    expect(html).toContain("Decomposition agent");
  });
});

describe("a value a person stated for a part", () => {
  const stated = (declared: unknown) =>
    nodeAt({
      revision: 2,
      node: {
        id: "electrical.battery",
        kind: "component",
        domain: "electrical",
        owner_role: "electrical",
        constrains: [],
        quantities: {
          nominal_voltage: {
            value: 7.4,
            unit: "V",
            source: "declared by the person",
            written_by: "electrical",
            ...(declared === undefined ? {} : { declared }),
          },
        },
      },
    });
  const inspected = (declared: unknown): string => {
    const battery = stated(declared);
    const host = document.createElement("div");
    host.innerHTML = renderToStaticMarkup(
      <NodeInspector
        node={battery}
        nodes={[battery]}
        checks={[]}
        config={CONFIG}
        history={null}
        historyRoute={null}
        onHistoryAgain={() => undefined}
        source={SOURCE}
        runLabel="Run 1"
        diffHref={() => "#"}
        nodeHref={() => "#"}
        itemHref={(id) => `#item=${id}`}
      />,
    );
    return host.querySelector(".pg-why")?.innerHTML ?? "";
  };

  it("names the person and links the item, with no agent and no model", () => {
    const why = inspected({
      item_id: "run-part-1",
      decision_sha256: "a".repeat(64),
      operator: "kari",
    });
    expect(why).toContain("Stated by kari");
    expect(why).toContain('href="#item=run-part-1"');
    expect(why).not.toContain("Electrical agent");
    expect(why).not.toContain("claude-sonnet-5");
  });

  it("reads as the role's own where the record names no person", () => {
    expect(inspected(undefined)).toContain("Electrical agent");
    // One it cannot read claims neither a person nor an agent it is sure of.
    const unread = inspected({ item_id: "run-part-1", operator: 7 });
    expect(unread).toContain("whose name could not be read");
    expect(unread).not.toContain("Stated by");
    expect(unread).not.toContain("Electrical agent");
  });
});

describe("a quantity read off a simulation record links to that record", () => {
  const LOOP: NodeRecord = {
    ...node("control.loop", [], [["phase_margin", { value: 0.5534885189031078, unit: "rad" }]], 4),
    domain: "control",
    owner: "control",
    provenance: {
      phase_margin: {
        source: "read off the session's own record",
        writtenBy: "control",
        series: { record: "loop_nominal", extract: "phase_margin", trace: null },
      },
    },
  };
  const inspect = (writtenBy: Writer, revision = 4) =>
    renderToStaticMarkup(
      <NodeInspector
        node={LOOP}
        nodes={[LOOP]}
        checks={[]}
        config={CONFIG}
        history={{
          ok: true,
          value: {
            nodeId: "control.loop",
            baseline: 1,
            history: [{ revision, op: "write", version: 2, writtenBy, node: LOOP }],
          },
        }}
        historyRoute="/x"
        onHistoryAgain={() => undefined}
        source={SOURCE}
        runLabel="Run 16 Oct, 13:58"
        diffHref={(a, b) => `#d${String(a)}-${String(b)}`}
        nodeHref={(id) => `#${id}`}
        recordHref={(w, s) =>
          `#/simulation/series?subtask=${w.subtask}&attempt=${String(w.attempt)}&record=${s.record}`
        }
      />,
    );

  it("when the attempt that wrote its current revision is known, at that attempt and record", () => {
    const html = inspect({ subtask: "s1-af41ca", attempt: 3 });
    expect(html).toContain("Show the record it was read off");
    expect(html).toContain(
      'href="#/simulation/series?subtask=s1-af41ca&amp;attempt=3&amp;record=loop_nominal"',
    );
  });

  it("not for a revision the decomposition wrote, nor when the history does not reach it", () => {
    expect(inspect("decomposition")).not.toContain("Show the record it was read off");
    expect(inspect({ subtask: "s1-af41ca", attempt: 3 }, 2)).not.toContain(
      "Show the record it was read off",
    );
  });

  it("not for a quantity that names no record", () => {
    const html = renderToStaticMarkup(
      <NodeInspector
        node={DRIVE}
        nodes={NODES}
        checks={[]}
        config={CONFIG}
        history={{
          ok: true,
          value: {
            nodeId: "electrical.drive",
            baseline: 1,
            history: [
              {
                revision: 3,
                op: "write",
                version: 2,
                writtenBy: { subtask: "s1", attempt: 2 },
                node: DRIVE,
              },
            ],
          },
        }}
        historyRoute="/x"
        onHistoryAgain={() => undefined}
        source={SOURCE}
        runLabel="Run 16 Oct, 13:58"
        diffHref={(a, b) => `#d${String(a)}-${String(b)}`}
        nodeHref={(id) => `#${id}`}
        recordHref={() => "#/simulation/series"}
      />,
    );
    expect(html).not.toContain("Show the record it was read off");
  });
});

describe("under a domain filter the table still resolves every edge over the whole graph", () => {
  it("never calls a node of another design area missing, and keeps its incoming edges", () => {
    const all = [
      node("firmware.main", ["electrical.loop"], [], 2, "firmware"),
      node("electrical.loop", ["mechanical.plant"], []),
      node("mechanical.plant", [], [], 2, "mechanical"),
    ];
    const html = renderToStaticMarkup(
      <NodesTable
        nodes={all.filter((n) => n.domain === "electrical")}
        all={all}
        verdicts={new Map()}
        gateMode="on"
        source={SOURCE}
        hrefFor={(id) => `#${id}`}
      />,
    );
    expect(html).not.toContain("not in the graph");
    // Each edge is named in words, its key on hover.
    expect(html).toContain('title="firmware.main"');
    expect(html).toContain('title="mechanical.plant"');
    expect(html).toContain(">Plant<");
    expect(html.match(/<tr>/g)).toHaveLength(2);
  });
});

describe("the table's gate column says something or is not there", () => {
  const all = [
    node("electrical.drive", [], []),
    node("electrical.battery", [], []),
    node("electrical.motor", [], []),
  ];
  const table = (
    verdicts: Map<string, { verdict: GateCheck["outcome"]; partUnchecked: boolean }>,
  ) =>
    renderToStaticMarkup(
      <NodesTable
        nodes={all}
        all={all}
        verdicts={verdicts}
        gateMode="on"
        source={SOURCE}
        hrefFor={(id) => `#${id}`}
      />,
    );

  it("every row unchecked: one sentence above the table, no grey pill on each row", () => {
    const html = table(
      new Map([
        ["electrical.drive", { verdict: "unchecked", partUnchecked: false }],
        ["electrical.battery", { verdict: "unchecked", partUnchecked: false }],
        ["electrical.motor", { verdict: "unchecked", partUnchecked: false }],
      ]),
    );
    expect(html).toContain(GATE_NOTES.unchecked);
    expect(html.match(/The physics gate does not check these values yet/g)).toHaveLength(1);
    expect(html).not.toContain("pg-verdict-unchecked");
    expect(html).not.toContain("Physics gate</button></th>");
  });

  it("no record names any row: no check of them is on record, not that the gate has no rule", () => {
    const html = table(new Map());
    expect(html).toContain("No check of these values is on record.");
    expect(html).not.toContain(GATE_NOTES.unchecked);
    expect(html).not.toContain("Physics gate</button></th>");
  });

  it("some rows unchecked and the others named nowhere: one sentence says both", () => {
    const html = table(
      new Map([["electrical.drive", { verdict: "unchecked", partUnchecked: false }]]),
    );
    expect(html).toContain(
      "The physics gate does not check some of these values yet, and no check of the others is on record.",
    );
    expect(html).not.toContain(GATE_NOTES.unchecked);
    expect(html).not.toContain(GATE_NOTES.unrecorded);
  });

  it("one fail among unchecked rows: the fail shows loudly on its row, never folded", () => {
    const html = table(
      new Map([
        ["electrical.drive", { verdict: "fail", partUnchecked: false }],
        ["electrical.battery", { verdict: "unchecked", partUnchecked: false }],
      ]),
    );
    expect(html).not.toContain(GATE_NOTES.unchecked);
    expect(unfolded(html)).toContain("pg-verdict-fail");
    expect(html).toContain("pg-verdict-unchecked");
  });

  it("the gate off: says so once, and shows no verdict", () => {
    const html = renderToStaticMarkup(
      <NodesTable
        nodes={all}
        all={all}
        verdicts={new Map([["electrical.drive", { verdict: "fail", partUnchecked: false }]])}
        gateMode="off"
        source={SOURCE}
        hrefFor={(id) => `#${id}`}
      />,
    );
    expect(html).toContain(GATE_NOTES.off);
    expect(html).not.toContain("pg-verdict-");
  });
});

describe("the diff", () => {
  it("marks a recorded pair that differs, by value or by unit, and converts nothing", () => {
    expect(recordedPairDiffers({ value: 2, unit: "V" }, { value: 2, unit: "V" })).toBe(false);
    expect(recordedPairDiffers({ value: 2, unit: "V" }, { value: 2000, unit: "mV" })).toBe(true);
    expect(recordedPairDiffers(undefined, { value: 1, unit: "A" })).toBe(true);
    const rows = quantityRows(
      node(
        "a.b",
        [],
        [
          ["x", { value: 1, unit: "A" }],
          ["y", { value: 2, unit: "A" }],
        ],
      ),
      node(
        "a.b",
        [],
        [
          ["x", { value: 1, unit: "A" }],
          ["y", { value: 3, unit: "A" }],
        ],
      ),
    );
    expect(rows.map((r) => [r.name, r.differs])).toEqual([
      ["x", false],
      ["y", true],
    ]);
  });

  it("shows the change list, led by the part's name, and labels its marks as a view", () => {
    const diff: GraphDiff = {
      from: 1,
      to: 3,
      changes: [{ revision: 3, nodeId: "a.b", version: 2, op: "write" }],
      nodes: [
        {
          id: "a.b",
          before: node("a.b", [], [["y", { value: 2, unit: "A" }]], 1),
          after: node("a.b", [], [["y", { value: 3, unit: "A" }]], 3),
        },
      ],
    };
    const html = renderToStaticMarkup(<DiffView diff={diff} source={SOURCE} />);
    expect(html).toContain("What changed from r1 → r3");
    expect(html).toContain("Every change between the two revisions");
    expect(html).toContain("View: rows are marked");
    expect(html.match(/pg-differs"/g)).toHaveLength(1);
    // The key, the version and the journal are technical details.
    expect(unfolded(html)).not.toContain(">a.b<");
    expect(unfolded(html)).not.toContain("journal");
    expect(html).toContain("journal r1 → r3");
  });
});
