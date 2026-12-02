/**
 * The run overview over a recorded run: the records of a finished show run, trimmed to the lines
 * the overview reads (`show-run.fixture.json`), parsed by the app's own readers. Its figures are
 * the ones the other screens show in full, and its block diagram names each design area, how
 * its work ended, and the agreed values between them.
 */
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { runEvent } from "../../api/events";
import { ledgerLine } from "../../api/records";
import { runStatus } from "../../api/run";
import type { SeriesListing } from "../../api/series";
import type { Verdict } from "../../design/components/verdict/verdict";
import { AreaMap, placeAreas, shortCarries, sideToSide } from "./AreaMap";
import {
  areaMap,
  checkCounts,
  completingRole,
  interfaceWords,
  keyAttempt,
  keyRecord,
  keyTrace,
  partCounts,
  spanOf,
  workOf,
} from "./glance";
import { linePoints, withDegrees } from "./KeyResult";
import { kilobytes, kindOf } from "./MadeFiles";
import recorded from "./show-run.fixture.json" with { type: "json" };
import { strip } from "./strip";
import { dollarsWords, durationWords, MODULE_STATE } from "./words";

const events = recorded.events.map(runEvent);
const ledger = recorded.ledger.map(ledgerLine);
const status = runStatus(recorded.status);
const checks = recorded.checks as readonly { outcome: Verdict; evaluated: number | null }[];
const map = areaMap(events, strip(ledger, events, status));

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

  it("colours every area done, since every subtask of the run merged", () => {
    expect(new Set(map.areas.map((a) => a.state))).toEqual(new Set(["merged"]));
    expect(MODULE_STATE.merged).toEqual({ word: "Done", tone: "pass" });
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
      /role="group" aria-label="Design areas and how they connect\. Sizing: Done;/,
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
      { x: 176, y: 40 },
      { x: 300, y: 80 },
      { x: 512, y: 100 },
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
      records: ids.map(([recordId, axis]) => ({ kind: "shown", recordId, axis }) as never),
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

describe("what the run made", () => {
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
