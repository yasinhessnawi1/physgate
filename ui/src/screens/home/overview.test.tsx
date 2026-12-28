/**
 * The run overview over a recorded run: the records of a finished show run, trimmed to the lines
 * the overview reads (`show-run.fixture.json`), parsed by the app's own readers. Its figures are
 * the ones the other screens show in full, and its block diagram names each design area, how
 * its work ended, and the agreed values between them.
 */
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { RULES_SIGN_AS, type RunEvent, runEvent } from "../../api/events";
import type { Decided } from "../../api/queue";
import { type LedgerLine, ledgerLine } from "../../api/records";
import { runStatus } from "../../api/run";
import type { AttemptRecords, SeriesListing } from "../../api/series";
import type { Verdict } from "../../design/components/verdict/verdict";
import { AreaMap, BOX_CHARS, boxLines, placeAreas, shortCarries, sideToSide } from "./AreaMap";
import {
  areaMap,
  checkCounts,
  completingRole,
  fallsOf,
  interfaceWords,
  keyAttempt,
  keyRecord,
  keyTrace,
  notDeclared,
  partCounts,
  spanOf,
  stopAngle,
  workOf,
} from "./glance";
import { linePoints, withDegrees } from "./KeyResult";
import { buildFilesListing } from "../../api/buildFiles";
import { kilobytes, kindOf, manualOf } from "./MadeFiles";
import recorded from "./show-run.fixture.json" with { type: "json" };
import { escalations, strip } from "./strip";
import { dollarsWords, durationWords, MODULE_STATE } from "./words";

const events = recorded.events.map(runEvent);
const ledger = recorded.ledger.map(ledgerLine);
const status = runStatus(recorded.status);
const checks = recorded.checks as readonly { outcome: Verdict; evaluated: number | null }[];
const map = areaMap(events, strip(ledger, events, status), status.completion.modules);

/** The integration attempt's records as the overview reads them: the parts it judges, no more. */
const integration = {
  subtaskId: recorded.integration.subtask,
  attempt: recorded.integration.attempt,
  records: recorded.integration.records.map((r) => ({
    kind: "shown",
    recordId: r.recordId,
    group: r.group,
    axis: r.axis,
    inputs: r.inputs.map((name) => [name, { value: 0, unit: "1" }]),
    traces: [{ name: "tilt", ...r.tilt, samples: 0, first: 0, last: 0 }],
  })),
} as unknown as AttemptRecords;

describe("the overview's figures, from the recorded run", () => {
  it("counts the plan's parts by the choice that released each: 12, 2 to make, 10 to buy", () => {
    expect(partCounts(events)).toEqual({ total: 12, make: 2, buy: 10, have: 0 });
  });

  it("counts 54 checks passed on real values, none failed, and 242 values not checked", () => {
    expect(checkCounts(checks)).toEqual({ passed: 54, failed: 0, warned: 0, notChecked: 242 });
  });

  it("never counts a pass that looked at nothing as a check passed", () => {
    expect(checkCounts([{ outcome: "pass", evaluated: 0 }]).passed).toBe(0);
    expect(checkCounts([{ outcome: "pass", evaluated: 3 }]).passed).toBe(1);
    expect(checkCounts([{ outcome: "pass", evaluated: null }]).passed).toBe(1);
  });

  it("counts 7 design tasks and 14 tries from the ledger's latest lines", () => {
    expect(workOf(ledger)).toEqual({ tasks: 7, tries: 14 });
  });

  it("spans 8 h 30 min from the log's first line to its last", () => {
    const span = spanOf(events);
    expect(span).not.toBeNull();
    expect(durationWords(span ?? 0)).toBe("8 h 30 min");
  });

  it("finds no parts when no release is recorded, and no span from one line", () => {
    expect(partCounts(events.filter((e) => e.kind !== "parts_released"))).toBeNull();
    expect(spanOf(events.slice(0, 1))).toBeNull();
  });
});

describe("the figures' words", () => {
  it("says a span in hours and minutes, or minutes alone under an hour", () => {
    expect(durationWords(42 * 60_000)).toBe("42 min");
    expect(durationWords(2 * 3_600_000)).toBe("2 h");
    expect(durationWords(30_600_000)).toBe("8 h 30 min");
  });

  it("rounds a lower bound down, so 'at least' never claims more than the record", () => {
    expect(dollarsWords(140.799, true)).toBe("140 USD");
    expect(dollarsWords(140.799, false)).toBe("141 USD");
  });
});

describe("the design areas, from the recorded run", () => {
  it("has one box per role the plan assigned, in the plan's order, the two sizing tasks as one", () => {
    expect(map.areas.map((a) => a.role)).toEqual([
      "sizing",
      "mechanical",
      "electrical",
      "control",
      "firmware",
      "integration",
    ]);
    expect(map.areas.find((a) => a.role === "sizing")?.subtasks).toHaveLength(2);
  });

  it("colours done only the areas the whole robot declared complete, and the whole robot itself", () => {
    const states = Object.fromEntries(map.areas.map((a) => [a.role, a.state]));
    expect(states).toEqual({
      sizing: "built-not-declared",
      mechanical: "merged",
      electrical: "merged",
      control: "built-not-declared",
      firmware: "built-not-declared",
      integration: "merged",
    });
    expect(MODULE_STATE.merged).toEqual({ word: "Done", tone: "pass" });
    expect(MODULE_STATE["built-not-declared"]).toEqual({
      word: "Built, not declared complete",
      tone: "warn",
    });
  });

  it("gives a built area not declared complete the reason the run's status records", () => {
    const reason = (role: string) => map.areas.find((a) => a.role === role)?.reason;
    expect(reason("control")).toBe("sizing to control: its latest contract result failed");
    expect(reason("sizing")).toContain("sizing to firmware: its latest contract result failed");
    expect(reason("mechanical")).toBeNull();
  });

  it("calls no area undeclared in a run with no completing subtask", () => {
    const plain = areaMap(
      events.filter((e) => e.kind !== "completion_declared" && e.kind !== "module_completed"),
      strip(ledger, events, status),
      status.completion.modules,
    );
    expect(new Set(plain.areas.map((a) => a.state))).toEqual(new Set(["merged"]));
  });

  it("links each contract pair by the values it carries, a two-way pair as one link", () => {
    const links = map.links.map((l) => [l.from, l.to, l.carries.join(", "), l.both]);
    expect(links).toContainEqual(["control", "firmware", "Balance limits, Loop timing", true]);
    expect(links).toContainEqual(["sizing", "control", "Drive plant", false]);
    expect(links).toContainEqual(["sizing", "firmware", "Drive plant", false]);
    expect(links.filter(([from, to]) => from === "firmware" && to === "control")).toEqual([]);
  });

  it("links each module integration declared complete into the whole robot, which is drawn last", () => {
    expect(map.links.filter((l) => l.to === "integration").map((l) => l.from)).toEqual([
      "mechanical",
      "electrical",
    ]);
    expect(map.last).toBe("integration");
    const placed = placeAreas(map);
    const x = (role: string) => placed.boxes.find((b) => b.role === role)?.x ?? -1;
    for (const role of ["sizing", "mechanical", "electrical", "control", "firmware"])
      expect(x(role)).toBeLessThan(x("integration"));
    expect(x("sizing")).toBeLessThan(x("control"));
  });

  it("an area takes the state of its subtasks that needs attention first", () => {
    const cells = [
      { subtask: "sizing-a", state: "merged", attempts: 1 },
      { subtask: "sizing-b", state: "set-aside", attempts: 2 },
      { subtask: "control-a", state: "tried", attempts: 3 },
    ] as const;
    const planned = [
      { seq: 1, ts: "t", kind: "subtask_planned", subtask: "sizing-a", role: "sizing" },
      { seq: 2, ts: "t", kind: "subtask_planned", subtask: "sizing-b", role: "sizing" },
      { seq: 3, ts: "t", kind: "subtask_planned", subtask: "control-a", role: "control" },
      { seq: 4, ts: "t", kind: "subtask_planned", subtask: "firmware-a", role: "firmware" },
    ] as const;
    const states = areaMap(planned, cells).areas.map((a) => [a.role, a.state]);
    expect(states).toEqual([
      ["sizing", "set-aside"],
      ["control", "tried"],
      ["firmware", "not-started"],
    ]);
  });

  it("drops an interface's first segment when it names the producing area", () => {
    expect(interfaceWords("sizing.drive_plant", "sizing")).toBe("Drive plant");
    expect(interfaceWords("firmware.loop_timing", "control")).toBe("Firmware loop timing");
  });

  it("draws every area as a link with its name and word, and lists the same for a reader", () => {
    const html = renderToStaticMarkup(
      <AreaMap
        map={map}
        details={new Map([["mechanical", "Sensor bracket"]])}
        hrefOf={(role) => `#/x/${role}`}
      />,
    );
    expect(html.match(/<a href="#\/x\//g)).toHaveLength(6);
    expect(html).toContain("Whole robot");
    expect(html).toContain("Done · Sensor bracket");
    expect(html).toContain("<li>Control and Firmware: Balance limits, Loop timing</li>");
    expect(html).toMatch(
      /role="group" aria-label="Design areas and how they connect\. Sizing: Built, not declared complete;/,
    );
  });

  it("cuts a long label on its arrow, and keeps it whole in the list", () => {
    expect(shortCarries(["A very long agreed value", "and another one besides"])).toMatch(/…$/);
    expect(shortCarries(["Drive plant"])).toBe("Drive plant");
  });

  it("an arrow that runs forward leaves by the right side and enters by the left", () => {
    const points = [
      { x: 100, y: 50 },
      { x: 300, y: 80 },
      { x: 500, y: 100 },
    ];
    expect(sideToSide(points, { x: 88, y: 40 }, { x: 600, y: 100 })).toEqual([
      { x: 188, y: 40 },
      { x: 300, y: 80 },
      { x: 500, y: 100 },
    ]);
    // Backwards, or between areas in one column, the layout's own ends are kept.
    expect(sideToSide(points, { x: 600, y: 40 }, { x: 88, y: 100 })).toBe(points);
  });
});

describe("the key result", () => {
  const listing: SeriesListing = {
    tolerance: "1e-9",
    attempts: [
      attempt("integration-1", 1, false, "integration", 3),
      attempt("control-1", 2, true, "control", 9),
      attempt("integration-1", 2, true, "integration", 4),
    ],
  };

  it("is the completing area's merged attempt, the role read from the recorded plan", () => {
    expect(completingRole(events)).toBe("integration");
    expect(keyAttempt(listing, "integration")).toEqual({ subtask: "integration-1", attempt: 2 });
    expect(keyAttempt(listing, null)).toBeNull();
    expect(keyAttempt(listing, "mechanical")).toBeNull();
  });

  it("shows the nominal case on a time axis, else the first on a time axis", () => {
    const records = (ids: readonly [string, "time" | "frequency"][]) => ({
      subtaskId: "s",
      attempt: 1,
      records: ids.map(
        ([recordId, axis]) => ({ kind: "shown", recordId, axis, group: null, inputs: [] }) as never,
      ),
    });
    expect(
      keyRecord(
        records([
          ["chain_push_high", "time"],
          ["loop_nominal", "frequency"],
          ["chain_push_nominal_1425", "time"],
        ]),
      ),
    ).toBe("chain_push_nominal_1425");
    expect(keyRecord(records([["chain_push_high", "time"]]))).toBe("chain_push_high");
    expect(keyRecord(records([["loop", "frequency"]]))).toBeNull();
  });

  it("draws the trace named tilt, else the first", () => {
    expect(keyTrace([{ name: "speed" }, { name: "tilt" }])?.name).toBe("tilt");
    expect(keyTrace([{ name: "speed" }])?.name).toBe("speed");
    expect(keyTrace([])).toBeNull();
  });

  it("keeps a one-sample spike when it thins a long line", () => {
    const xs = Array.from({ length: 4000 }, (_, i) => i);
    const ys = xs.map((i) => (i === 2345 ? 1 : 0));
    const { points } = linePoints(xs, ys);
    const drawnY = points.split(" ").map((p) => Number(p.split(",")[1]));
    expect(Math.min(...drawnY)).toBeLessThan(20);
    expect(drawnY.length).toBeLessThanOrEqual(640);
  });

  it("says an angle in degrees beside radians", () => {
    expect(withDegrees(0.12, "rad")).toBe("0.12 rad (6.88°)");
    expect(withDegrees(1.5, "m/s")).toBe("1.5 m/s");
  });
});

describe("the whole robot's check, from the recorded run", () => {
  it("reads the stop angle the design graph records", () => {
    expect(recorded.stopAngle.value).toBe(1.2217);
    expect(
      stopAngle([
        { quantities: [["stop_angle", { value: recorded.stopAngle.value, unit: "rad" }]] },
      ]),
    ).toBe(1.2217);
    expect(stopAngle([{ quantities: [["stop_angle", { value: 70, unit: "deg" }]] }])).toBeNull();
  });

  it("finds the built design falling over in 21 of its 22 pushes, the what-ifs aside", () => {
    const falls = fallsOf(integration, recorded.stopAngle.value);
    expect(falls).toMatchObject({ falls: 21, of: 22, pushed: true });
    expect(falls?.first).toMatch(/^integration_chain_push_/);
  });

  it("finds none falling when the stop angle is above every tilt", () => {
    expect(fallsOf(integration, 2)).toMatchObject({ falls: 0, of: 22 });
  });

  it("shows the built design's nominal push as the key result, not a what-if that recovers", () => {
    expect(keyRecord(integration)).toBe("integration_chain_push_nominal_1425");
  });

  it("opens a built area's reason from its box, and says it to a reader", () => {
    const html = renderToStaticMarkup(
      <AreaMap map={map} details={new Map()} hrefOf={(role) => `#/x/${role}`} />,
    );
    expect(html).toContain('aria-expanded="false"');
    expect(html).toContain("Control: Built, not declared complete. sizing to control:");
  });
});

describe("what the run made", () => {
  it("finds the assembly manual in the build-file listing, and nothing in a listing without it", () => {
    const sha = "a".repeat(64);
    const listing = {
      files: [
        { file: "manual/manual.md", sha256: sha, kind: "manual" },
        { file: "manual/manual.inputs.json", sha256: sha, kind: "manual" },
        { file: "bad", sha256: "short", kind: "manual" },
      ],
    };
    expect(manualOf(buildFilesListing(listing))?.file).toBe("manual/manual.md");
    expect(manualOf(buildFilesListing({ files: [] }))).toBeNull();
  });

  it("makes a tile for a model, a mesh, a schematic and a parts list, and none for the rest", () => {
    expect(kindOf("exports/sensor_bracket.step")?.name).toBe("3D model (STEP)");
    expect(kindOf("exports/sensor_bracket.stl")?.name).toBe("Mesh for 3D printing (STL)");
    expect(kindOf("sensor_connection.kicad_sch")?.name).toBe("Schematic (KiCad)");
    expect(kindOf("exports/sensor_connection.csv")?.name).toBe("Parts list (CSV)");
    expect(kindOf("exports/sensor_connection.net")).toBeNull();
  });

  it("gives sizes in whole kilobytes, never below one", () => {
    expect(kilobytes(29934)).toBe("30 kB");
    expect(kilobytes(292)).toBe("1 kB");
  });
});

function attempt(subtaskId: string, n: number, merged: boolean, role: string, records: number) {
  return {
    kind: "attempt" as const,
    subtaskId,
    attempt: n,
    ownerRole: role,
    merged,
    rejected: !merged,
    refusedBy: null,
    sessions: [],
    records: Array.from({ length: records }, (_, i) => ({ recordId: `r${String(i)}` }) as never),
    superseded: [],
    setAside: [],
    checks: [],
  };
}

describe("an escalation a person decided is shown as decided, never as waiting", () => {
  const at = (kind: string, subtask: string, more: Record<string, unknown> = {}) =>
    ({ seq: 0, ts: "t", kind, subtask, attempt: 1, ...more }) as unknown as RunEvent;
  // Escalated, then rejected by a person: the electrical module of a show run, as its log has it.
  const rejected = [
    at("escalated", "electrical", { itemId: "run-electrical-1" }),
    at("subtask_rejected", "electrical", { by: "person", itemId: "run-electrical-1" }),
  ];
  const line = (id: string) => ({ id, attempts: 2, mergeCommit: null }) as unknown as LedgerLine;
  const idle = { ...status, subtask: null };

  it("a rejected escalation is rejected by a person, not delivered, in red", () => {
    expect(escalations(rejected).get("electrical")).toBe("rejected");
    const cells = strip([line("electrical")], rejected, idle);
    expect(cells.map((c) => c.state)).toEqual(["rejected"]);
    const planned = [at("subtask_planned", "electrical", { role: "electrical" }), ...rejected];
    const area = areaMap(planned, cells).areas.find((a) => a.role === "electrical");
    expect(area?.state).toBe("rejected");
    expect(MODULE_STATE.rejected).toEqual({
      word: "Rejected by a person, not delivered",
      tone: "fail",
    });
  });

  it("an undecided escalation still waits for a person; an approved one shows what came of it", () => {
    expect(strip([line("electrical")], rejected.slice(0, 1), idle)[0]?.state).toBe("set-aside");
    const approved = [
      rejected[0] as RunEvent,
      at("attempt_returned", "electrical", { itemId: "i" }),
    ];
    expect(escalations(approved).has("electrical")).toBe(false);
    expect(strip([line("electrical")], approved, idle)[0]?.state).toBe("tried");
    const merged = { id: "electrical", attempts: 2, mergeCommit: "abc" } as unknown as LedgerLine;
    expect(strip([merged], [...approved, at("merged", "electrical")], idle)[0]?.state).toBe(
      "merged",
    );
  });

  it("in a run that only records decisions, the queue's decision settles the escalation", () => {
    const sent = [at("escalated", "electrical", { itemId: "run-electrical-1" })];
    const decision = (word: string) =>
      [{ itemId: "run-electrical-1", decision: word }] as unknown as Decided[];
    expect(escalations(sent, decision("reject: rejected")).get("electrical")).toBe("rejected");
    expect(escalations(sent, decision("approve: recorded, merges nothing")).has("electrical")).toBe(
      false,
    );
    // Approved and merged nothing: the subtask reads as its ledger has it, never as waiting.
    expect(strip([line("electrical")], sent, idle, decision("approve: ok"))[0]?.state).toBe(
      "tried",
    );
    // Another item's decision settles nothing here.
    const other = [{ itemId: "other", decision: "reject" }] as unknown as Decided[];
    expect(escalations(sent, other).get("electrical")).toBe("set-aside");
  });

  const signed = (by: string) =>
    at("decision_taken", "electrical", {
      itemId: "run-electrical-1",
      verb: "reject",
      position: null,
      note: null,
      resolvedBy: by,
      acts: true,
      held: false,
    });

  it("a rejection a fixed rule signed is told as the rule's, never as a person's", () => {
    const [escalated, ended] = rejected as [RunEvent, RunEvent];
    const byRule = [escalated, signed(RULES_SIGN_AS), ended];
    const cells = strip([line("electrical")], byRule, idle);
    expect(cells.map((c) => c.state)).toEqual(["rejected-by-rule"]);
    expect(MODULE_STATE["rejected-by-rule"].word).toBe("Rejected by a fixed rule, not delivered");
    expect(strip([line("electrical")], [escalated, signed("kari"), ended], idle)[0]?.state).toBe(
      "rejected",
    );
    // In a run that only records decisions, the queue names who signed.
    const queued = [
      { itemId: "run-electrical-1", decision: "reject: x", resolvedBy: RULES_SIGN_AS },
    ] as unknown as Decided[];
    expect(escalations([escalated], queued).get("electrical")).toBe("rejected-by-rule");
  });

  it("a module a rule accepted although no review passed it is not simply done", () => {
    const merged = { id: "electrical", attempts: 5, mergeCommit: "abc" } as unknown as LedgerLine;
    const rule = at("rule_applied", "electrical", {
      rule: "merge_unapproved",
      itemId: null,
      verb: null,
      position: null,
    });
    const log = [
      at("subtask_planned", "electrical", { role: "electrical" }),
      rule,
      at("merged", "electrical"),
    ];
    const cells = strip([merged], log, idle);
    expect(cells[0]?.state).toBe("merged-unapproved");
    expect(areaMap(log, cells).areas[0]?.state).toBe("merged-unapproved");
    expect(MODULE_STATE["merged-unapproved"]).toEqual({
      word: "In the design, not approved by a reviewer",
      tone: "warn",
    });
    // Nor one whose review was switched off: it is in the design on the gate's result alone.
    const skipped = { ...merged, review: "skipped" } as LedgerLine;
    expect(strip([skipped], [at("merged", "electrical")], idle)[0]?.state).toBe(
      "merged-unapproved",
    );
    // An area with one approved and one unapproved module is not done either.
    const two = [...log, at("subtask_planned", "electrical-b", { role: "electrical" })];
    const both = [...cells, { subtask: "electrical-b", state: "merged" as const, attempts: 1 }];
    expect(areaMap(two, both).areas[0]?.state).toBe("merged-unapproved");
    expect(strip([merged], [log[0] as RunEvent, at("merged", "electrical")], idle)[0]?.state).toBe(
      "merged",
    );
  });

  it("an unapproved module not declared complete says both, with the reason", () => {
    const line = { id: "electrical", attempts: 2, mergeCommit: "abc" } as unknown as LedgerLine;
    const log = [
      at("subtask_planned", "electrical", { role: "electrical" }),
      at("subtask_planned", "integration", { role: "integration" }),
      at("completion_declared", "integration", { modules: ["electrical"] }),
      at("merged", "electrical"),
    ];
    const completion = [
      { subtask: "electrical", open: [{ reason: "a contract test fails" }] },
    ] as unknown as Parameters<typeof areaMap>[2];
    const mapped = (review: string, more: readonly RunEvent[] = []) => {
      const all = [...log, ...more];
      const cells = strip([{ ...line, review } as LedgerLine], all, idle);
      return areaMap(all, cells, completion);
    };
    const [area] = mapped("skipped").areas;
    expect(area).toMatchObject({
      state: "unapproved-not-declared",
      reason: "a contract test fails",
    });
    expect(MODULE_STATE["unapproved-not-declared"]).toEqual({
      word: "Not approved by a reviewer, not declared complete",
      tone: "warn",
    });
    expect(notDeclared(mapped("skipped"))).toBe(1);
    expect(notDeclared(mapped("pass"))).toBe(1);
    expect(mapped("pass").areas[0]?.state).toBe("built-not-declared");
    // Once declared complete, only the missing approval is left to say.
    const declared = mapped("skipped", [at("module_completed", "electrical")]);
    expect(declared.areas[0]).toMatchObject({ state: "merged-unapproved", reason: null });
    expect(notDeclared(declared)).toBe(0);
    const html = renderToStaticMarkup(
      <AreaMap map={mapped("skipped")} details={new Map()} hrefOf={() => "#"} />,
    );
    expect(html).toContain(
      "Electrical: Not approved by a reviewer, not declared complete. a contract test fails",
    );
  });

  it("a later try that passed its review stands approved, and one that did not does not", () => {
    const merge = (attempt: number, mergeCommit: string) =>
      at("merged", "electrical", { attempt, mergeCommit });
    const rule = at("rule_applied", "electrical", {
      rule: "merge_unapproved",
      itemId: null,
      verb: null,
      position: null,
    });
    const line = (attempts: number, mergeCommit: string, review: string) =>
      ({ id: "electrical", attempts, mergeCommit, review }) as unknown as LedgerLine;
    const state = (held: LedgerLine, log: readonly RunEvent[]) =>
      strip([held], log, idle)[0]?.state;
    const first = [rule, merge(3, "one")];
    expect(state(line(3, "one", "fail"), first)).toBe("merged-unapproved");
    // A review that passed says nothing of the merge the rule made: no later try took its place.
    expect(state(line(3, "one", "pass"), first)).toBe("merged-unapproved");
    const again = [...first, merge(4, "two")];
    expect(state(line(4, "two", "pass"), again)).toBe("merged");
    expect(state(line(4, "two", "fail"), again)).toBe("merged-unapproved");
    // A refused later try leaves the one the rule accepted in the design.
    const refused = [
      ...first,
      at("follow_up_ended", "electrical", { attempt: 4, why: "rejected" }),
    ];
    expect(state(line(4, "one", "pass"), refused)).toBe("merged-unapproved");
    // A rule that accepted the later one is the last word.
    expect(state(line(4, "two", "pass"), [...first, rule, merge(4, "two")])).toBe(
      "merged-unapproved",
    );
  });

  it("a long word stands on two lines inside its box, and a short one on one", () => {
    expect(boxLines("Done")).toEqual(["Done"]);
    for (const { word } of Object.values(MODULE_STATE)) {
      const lines = boxLines(word);
      expect(lines.join(" ")).toBe(word);
      expect(lines.length).toBeLessThanOrEqual(2);
      for (const line of lines) expect(line.length).toBeLessThanOrEqual(BOX_CHARS);
    }
  });

  it("a module started again stands where the task that took its place stands", () => {
    const log = [
      at("subtask_planned", "electrical", { role: "electrical" }),
      ...rejected,
      at("subtask_restarted", "electrical", { successor: "electrical-2", alsoReplaced: [] }),
    ];
    const lines = [
      line("electrical"),
      { id: "electrical-2", attempts: 1, mergeCommit: "abc" } as unknown as LedgerLine,
    ];
    const cells = strip(lines, log, idle);
    expect(cells.map((c) => [c.subtask, c.state])).toEqual([["electrical-2", "merged"]]);
    expect(areaMap(log, cells).areas.map((a) => [a.subtasks, a.state])).toEqual([
      [["electrical-2"], "merged"],
    ]);
  });

  it("a rejection that is not a person's leaves the escalation as it stands", () => {
    const closing = [
      rejected[0] as RunEvent,
      at("subtask_rejected", "electrical", { by: "closing_pass", itemId: null }),
    ];
    expect(escalations(closing).get("electrical")).toBe("set-aside");
  });
});
