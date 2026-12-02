// @vitest-environment happy-dom
/**
 * The timeline read at once by someone who knows parts and loads: a lane per design task with a
 * bar per try, identical passes counted on one line, a seal that holds said nowhere a person reads
 * and one that does not hold said loudly, outside every fold.
 */
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { type RunEvent } from "../../api/events";
import type { GateCheck } from "../../api/run";
import { rowsOf, taskNames } from "../common/rows";
import { groupPasses, SealView } from "./AttemptInspector";
import { Lanes, lanesOf, tryWords } from "./Lanes";

const at = (seq: number) => ({
  seq,
  ts: `2026-12-01T12:${String(seq).padStart(2, "0")}:00.000000Z`,
});

const MODELS = { roleModels: {}, decompositionModel: null, reviewerModels: {} };

const LOG: RunEvent[] = [
  { ...at(0), kind: "run_started", runId: "r", mode: "on" },
  { ...at(1), kind: "subtask_planned", subtask: "s1", role: "sizing" },
  { ...at(2), kind: "subtask_planned", subtask: "c1", role: "control" },
  { ...at(3), kind: "subtask_planned", subtask: "s2", role: "sizing" },
  { ...at(4), kind: "stage_entered", subtask: "s1", attempt: 1, stage: "spawn" },
  {
    ...at(5),
    kind: "attempt_rejected",
    subtask: "s1",
    attempt: 1,
    findingSource: "review",
    finding: "too hot",
  },
  { ...at(6), kind: "stage_entered", subtask: "s1", attempt: 2, stage: "spawn" },
  { ...at(8), kind: "merged", subtask: "s1", attempt: 2, mergeCommit: "3d06f00aaaa" },
  { ...at(9), kind: "stage_entered", subtask: "c1", attempt: 1, stage: "spawn" },
  {
    ...at(10),
    kind: "attempt_rejected",
    subtask: "c1",
    attempt: 1,
    findingSource: "gate",
    finding: "x",
  },
  { ...at(11), kind: "stage_entered", subtask: "s2", attempt: 1, stage: "spawn" },
  // A module recorded complete names that module and the declaring task's try: it is no line of
  // the module's own try 1, so it does not stretch or make a bar.
  { ...at(30), kind: "module_completed", subtask: "c1", declaredBy: "s2", attempt: 1 },
  { ...at(31), kind: "module_completed", subtask: "s1", declaredBy: "s2", attempt: 3 },
];

describe("a design task is named by its area, numbered only when its area has two", () => {
  it("names", () => {
    expect([...taskNames(LOG).values()]).toEqual([
      "Sizing task 1",
      "Control task",
      "Sizing task 2",
    ]);
  });

  it("the rows use those names and never a task's id", () => {
    const merged = rowsOf(LOG, MODELS).find((r) => r.seq === 8);
    expect(merged?.sentence).toBe("Sizing task 1: try 2 accepted into the design");
    expect(merged?.meta).toBe("");
    expect(merged?.more).toBe("commit 3d06f00");
    expect(merged?.moreLabel).toBe("Technical details");
  });
});

describe("a lane per design task, a bar per try, coloured by how the try ended", () => {
  const lanes = lanesOf(LOG, taskNames(LOG), [], "on", false);

  it("one lane per task that has a try, in plan order", () => {
    expect(lanes.lanes.map((l) => l.name)).toEqual([
      "Sizing task 1",
      "Control task",
      "Sizing task 2",
    ]);
  });

  it("redone, accepted, rejected and no result, as the log records them", () => {
    expect(lanes.lanes.map((l) => l.tries.map((t) => t.end))).toEqual([
      ["redone", "accepted"],
      ["refused"],
      ["none"],
    ]);
  });

  it("each try spans its own lines only, never a later line that names its number", () => {
    expect(lanes.lanes.map((l) => l.tries.length)).toEqual([2, 1, 1]);
    const minute = 60_000;
    expect(lanes.lanes[1]?.tries[0]).toMatchObject({ from: 9 * minute, to: 10 * minute });
    expect(lanes.lanes[0]?.tries.map((t) => t.attempt)).toEqual([1, 2]);
  });

  it("with no time to place them along, there is no strip", () => {
    const flat = LOG.map((e) => ({ ...e, ts: "2026-12-01T12:00:00Z" }));
    expect(lanesOf(flat, taskNames(flat), [], "on", false).lanes).toEqual([]);
  });

  it("a try with no recorded end is still going only while the run is going", () => {
    const going = lanesOf(LOG, taskNames(LOG), [], "on", true);
    expect(going.lanes[2]?.tries[0]?.end).toBe("going");
  });

  it("each bar names its task, its try and its end in words, and opens the try", () => {
    const html = renderToStaticMarkup(
      <Lanes lanes={lanes} observed={false} selected={null} onOpen={() => undefined} />,
    );
    expect(html).toContain('aria-label="Sizing task 1, try 1: rejected, then tried again"');
    expect(html).toContain('aria-label="Control task, try 1: rejected"');
    expect(html).toContain('aria-label="Sizing task 2, try 1: no result recorded"');
    expect(html.match(/<button/g)?.length).toBe(4);
  });

  it("under observe a failed gate is what it would have done, never a filled failure", () => {
    const check = { subtask: "c1", attempt: 1, outcome: "fail", blocking: true } as GateCheck;
    const observed = lanesOf(LOG, taskNames(LOG), [check], "observe", false);
    const lane = observed.lanes[1];
    const t = lane?.tries[0];
    expect(lane === undefined || t === undefined ? "" : tryWords(lane, t, true)).toBe(
      "Control task, try 1: rejected; the physics gate would have failed it (not enforced)",
    );
    const html = renderToStaticMarkup(
      <Lanes lanes={observed} observed selected={null} onOpen={() => undefined} />,
    );
    expect(html).toContain("pg-lanes-observed");
  });
});

describe("identical passes are counted on one line; a failure keeps its own", () => {
  const check = (outcome: GateCheck["outcome"], name = "closed_form"): GateCheck =>
    ({
      seq: 84,
      subtask: "s1",
      attempt: 1,
      name,
      check: 8,
      ts: null,
      scope: "module",
      mode: "on",
      outcome,
      blocking: true,
      value: null,
      node: null,
      evaluated: 1,
      reviewerHadPassed: null,
      expected: null,
      message: "m",
      details: { form: null, evaluated: 1, quantities: [], low: null, high: null },
    }) as unknown as GateCheck;

  it("eight identical passes are one line counted eight", () => {
    const groups = groupPasses(Array.from({ length: 8 }, () => check("pass")));
    expect(groups.length).toBe(1);
    expect(groups[0]).toMatchObject({ count: 8 });
  });

  it("a failure among them is not counted in", () => {
    const groups = groupPasses([check("pass"), check("fail"), check("pass")]);
    expect(groups.map((g) => ("count" in g ? `pass ${String(g.count)}` : g.check.outcome))).toEqual(
      ["pass 2", "fail"],
    );
  });
});

describe("a seal that holds is quiet; one that does not is loud and never folded", () => {
  const drawn = (read: Parameters<typeof SealView>[0]["read"]) => {
    const host = document.createElement("div");
    host.innerHTML = renderToStaticMarkup(
      <div>
        <SealView read={read} place="loud" />
        <details>
          <SealView read={read} place="quiet" />
        </details>
      </div>,
    );
    return host;
  };

  it("holds: nothing outside the fold, a quiet tag inside it", () => {
    const host = drawn({ ok: true });
    expect(host.querySelectorAll('[data-status-kind="seal-holds"]').length).toBe(1);
    expect(host.querySelector('details [data-status-kind="seal-holds"]')).not.toBeNull();
    host.querySelector("details")?.remove();
    expect(host.textContent).toBe("");
  });

  it("broken: said in plain words, outside every fold", () => {
    const host = drawn({ ok: false, error: "the transcript does not match its seal" });
    const tag = host.querySelector('[data-status-kind="seal-tampered"]');
    expect(tag).not.toBeNull();
    expect(tag?.closest("details")).toBeNull();
    expect(host.querySelector('details [data-status-kind="seal-tampered"]')).toBeNull();
    host.querySelector("details")?.remove();
    expect(host.textContent).toContain("damaged or changed");
  });

  it("missing: said outside every fold, never as a seal that holds", () => {
    const host = drawn({ ok: false, error: "no sealed trajectory for this session" });
    expect(host.querySelector('[data-status-kind="seal-none"]')?.closest("details")).toBeNull();
    expect(host.querySelector('[data-status-kind="seal-holds"]')).toBeNull();
  });
});
