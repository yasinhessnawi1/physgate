// @vitest-environment happy-dom
/**
 * The Design files screen over the answers the server's design-files routes send.
 *
 * The files in ``api/served/design-files-*.json`` are those routes' own answers for the files a
 * scripted run of the real loop left when its mechanical and its electrical module merged,
 * planted in a run, with the run's module names and its merge commit made neutral: as made; with
 * the STEP's bytes changed after its record was written; with a picture that holds a
 * script (refused); and ``-doctored``, whose report was given findings and exclusions by hand, a
 * parts list with a part-number column and a plain image, since the real module has none of
 * these. The screen is mounted over a stand-in ``fetch`` that answers exactly those.
 *
 * ``-bom-joined`` and ``-bom-unmatched`` are the module route's own answers for the wiring's
 * files planted in a run that asked which parts a person has, whose plan counts its one part to
 * find, with a parts list given a part-number column and a price sheet written for that run's
 * node id put where the server loads its one sheet: in the first the plan names the part's
 * number and a line of the list carries it; in the second the plan names none, so the failing
 * line is joined to no line of the list. Only their parts lists are used here.
 */
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  moduleDetail,
  MODULE_PATTERN,
  modulesListing,
  schematicImageRoute,
} from "../../api/designFiles";
import bracketChanged from "../../api/served/design-files-bracket-changed.json";
import bracket from "../../api/served/design-files-bracket.json";
import listingChanged from "../../api/served/design-files-listing-changed.json";
import listing from "../../api/served/design-files-listing.json";
import bomJoined from "../../api/served/design-files-wiring-bom-joined.json";
import bomUnmatched from "../../api/served/design-files-wiring-bom-unmatched.json";
import wiringDoctored from "../../api/served/design-files-wiring-doctored.json";
import wiringRefused from "../../api/served/design-files-wiring-image-refused.json";
import wiring from "../../api/served/design-files-wiring.json";
import DesignFiles from "./DesignFiles";
import { bomFlag, bomRegion, bomRowState, bomVerdict, fileKind, standingWords } from "./words";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const BASE = "/api/runs/0/run-7";
const BRACKET = "bracket-a93072";
const WIRING = "sensor-wiring-cb9c76";
const RUNS = {
  runs: [
    { root: 0, name: "run-7", run_id: "r-7", manifest_id: "m", gate_mode: "on", os_layer: null },
  ],
};
const CONFIG = {
  manifest_id: "m",
  config: {
    run_id: "r-7",
    gate_mode: "on",
    harness: { commit: "fedcba9876543210" },
    auth: "api_key",
    brief_sha256: "a",
    seed: 7,
    models: { roles: { mechanical: "model-x" }, decomposition: "model-x" },
    os_layer: null,
  },
};
const GOING = {
  next_step: { kind: "session", subtask_id: "s1" },
  halted: null,
  owed_halt: null,
  completion: { owner: false, modules: [] },
};

type Answer = readonly [number, unknown];
let answers: Record<string, Answer> = {};
let asked: string[] = [];

const copy = <T,>(value: T): T => structuredClone(value);

function serve(
  modules: { readonly bracket?: unknown; readonly wiring?: unknown } = {},
  rows: unknown = listing,
) {
  answers = {
    "/api/runs": [200, RUNS],
    [`${BASE}/config`]: [200, CONFIG],
    [`${BASE}/status`]: [200, GOING],
    [`${BASE}/design-files`]: [200, rows],
    [`${BASE}/design-files/${BRACKET}`]: [200, modules.bracket ?? bracket],
    [`${BASE}/design-files/${WIRING}`]: [200, modules.wiring ?? wiring],
  };
}

let root: Root | null = null;

beforeEach(() => {
  asked = [];
  serve();
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string) => {
      asked.push(input);
      const [status, body] = answers[input] ?? [404, { error: "no such route" }];
      return Promise.resolve(new Response(JSON.stringify(body), { status }));
    }),
  );
});

afterEach(() => {
  act(() => {
    root?.unmount();
  });
  root = null;
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

async function mount(search = "run=0/run-7"): Promise<HTMLElement> {
  const host = document.createElement("main");
  document.body.append(host);
  root = createRoot(host);
  act(() => {
    root?.render(<DesignFiles setHeader={() => undefined} query={new URLSearchParams(search)} />);
  });
  for (let i = 0; i < 8; i += 1)
    await act(async () => {
      await Promise.resolve();
    });
  return host;
}

const onWiring = `run=0/run-7&module=${WIRING}`;

interface ServedParts {
  circuits: { parts_list: unknown }[];
}
interface ServedBom {
  state: string;
  rows: { state: string; line: Record<string, unknown> | null }[];
  unmatched: unknown[];
}

/** The wiring module's answer with the parts list of ``captured``, and that list's BOM note. */
function withPartsOf(captured: unknown): [unknown, ServedBom] {
  const answer = copy(wiring) as unknown as ServedParts;
  const from = copy(captured) as ServedParts;
  const target = answer.circuits[0];
  const source = from.circuits[0];
  if (target === undefined || source === undefined) throw new Error("no circuit");
  target.parts_list = source.parts_list;
  const bom = (source.parts_list as { bill_of_materials: ServedBom }).bill_of_materials;
  return [answer, bom];
}
const text = (el: Element | null): string => (el?.textContent ?? "").replace(/\s+/g, " ").trim();
const section = (host: Element, label: string): Element | null =>
  host.querySelector(`section[aria-label="${label}"]`);
const table = (host: Element, label: string): Element | null =>
  host.querySelector(`table[aria-label="${label}"]`);
const rowsOf = (found: Element | null): Element[] => [
  ...(found?.querySelectorAll("tbody tr") ?? []),
];

describe("the design-files answers are read as the server sends them", () => {
  it("the listing names each module with what it holds", () => {
    const rows = modulesListing(listing);
    expect(rows.map((row) => row.kind)).toEqual(["read", "read"]);
    const [first, second] = rows;
    if (first?.kind !== "read" || second?.kind !== "read") throw new Error("not read");
    expect([first.subtask, first.name, first.role]).toEqual([BRACKET, "bracket", "mechanical"]);
    expect([first.parts, first.circuits, first.changed]).toEqual([["sensor_bracket"], [], 0]);
    expect([second.parts, second.circuits]).toEqual([[], ["sensor_wiring"]]);
    expect(first.merge?.attempt).toBe(1);
    expect(MODULE_PATTERN.test(first.subtask)).toBe(true);
    for (const bad of ["../x", "a/b", ".hidden", "", "a b"])
      expect(MODULE_PATTERN.test(bad), bad).toBe(false);
  });

  it("a line that is not a module's is its own unread row, and the others are still listed", () => {
    const answer = copy(listing) as { modules: unknown[] };
    answer.modules.unshift({ subtask: "../outside", state: "read" });
    const rows = modulesListing(answer);
    expect(rows.map((row) => row.kind)).toEqual(["unread", "read", "read"]);
    expect(() => modulesListing({ modules: "none" })).toThrow();
  });

  it("a part is read with every quantity's unit, and a quantity without one refuses the module", () => {
    const read = moduleDetail(bracket);
    const [part] = read.parts;
    if (part?.kind !== "read") throw new Error("not read");
    const mass = part.values.find((q) => q.name === "mass");
    expect([mass?.value, mass?.unit]).toEqual([0.003937393885370021, "kg"]);
    const inertia = part.values.find((q) => q.name === "inertia");
    expect(inertia?.unit).toBe("kg*m**2");
    expect((inertia?.value as number[][]).length).toBe(3);
    expect(inertia?.notes).toEqual([
      ["about", "the centre of mass"],
      ["axes", "parallel to the x, y and z the shape was built in"],
    ]);
    for (const unit of ["", " ", null, undefined]) {
      const answer = copy(bracket) as unknown as { parts: { values: { unit: unknown }[] }[] };
      const first = answer.parts[0]?.values[0];
      if (first === undefined) throw new Error("no value");
      first.unit = unit;
      expect(() => moduleDetail(answer), String(unit)).toThrow();
    }
    const bare = copy(bracket) as unknown as { parts: { values: { value: unknown }[] }[] };
    const first = bare.parts[0]?.values[0];
    if (first === undefined) throw new Error("no value");
    first.value = "heavy";
    expect(() => moduleDetail(bare)).toThrow();
  });

  it("a schematic's exports are read, and one that was not read carries no table", () => {
    const [circuit] = moduleDetail(wiring).circuits;
    expect(circuit?.image.state).toBe("none");
    expect(circuit?.rulesCheck.read?.dateIsFixed).toBe(true);
    expect(circuit?.netlist.read?.nets.map((net) => net.name)).toEqual([
      "/5V",
      "/GND",
      "/SENSOR_OUT",
    ]);
    expect(circuit?.partsList.read?.partNumberColumn).toBeNull();
    const answer = copy(wiring) as unknown as { circuits: { netlist: unknown }[] };
    const first = answer.circuits[0];
    if (first === undefined) throw new Error("no circuit");
    first.netlist = { file: "exports/sensor_wiring.net", state: "refused", reason: "not one" };
    expect(moduleDetail(answer).circuits[0]?.netlist.read).toBeNull();
    // A line of the parts list that is not as wide as its header refuses the module.
    const ragged = copy(wiring) as unknown as { circuits: { parts_list: { rows: string[][] } }[] };
    ragged.circuits[0]?.parts_list.rows[0]?.pop();
    expect(() => moduleDetail(ragged)).toThrow();
  });

  it("a joined parts list carries one answer for each line, and a verdict only on a matched one", () => {
    const [answer] = withPartsOf(bomJoined);
    const bom = moduleDetail(answer).circuits[0]?.partsList.read?.billOfMaterials;
    expect(bom?.state).toBe("joined");
    expect(bom?.label).toBe("example prices");
    expect(bom?.rows.map((row) => row.state)).toEqual(["matched", "no_line", "no_part_number"]);
    expect(bom?.rows[0]?.line).toEqual({
      node: "electrical.wheel_encoder",
      label: "Wheel encoder",
      partNumber: "AS5600-ASOM",
      verdict: "fails",
      shipsFrom: "non_eea",
      importVat: "flagged",
      customs: "flagged",
      failed: ["6 week to Norway is above the four-week limit"],
      comparedWithSheet: "same",
    });
    expect(bom?.rows[1]?.line).toBeNull();
    expect(bom?.unmatched).toEqual([]);
    expect(bom?.linesTotal).toBe(1);
    expect(bom?.unmatchedTotal).toBe(0);
  });

  it("refuses a joined list whose answers are not one for each line, or put a verdict on an unmatched line", () => {
    const [short, shortBom] = withPartsOf(bomJoined);
    shortBom.rows.pop();
    expect(() => moduleDetail(short)).toThrow();
    const [planted, plantedBom] = withPartsOf(bomJoined);
    const [matched, unmatched] = plantedBom.rows;
    if (matched === undefined || unmatched === undefined) throw new Error("no rows");
    unmatched.line = matched.line;
    expect(() => moduleDetail(planted)).toThrow();
    const [bare, bareBom] = withPartsOf(bomJoined);
    const first = bareBom.rows[0];
    if (first === undefined) throw new Error("no rows");
    first.line = null;
    expect(() => moduleDetail(bare)).toThrow();
    // A list the server did not join carries no answer for a line at all.
    const [stray, strayBom] = withPartsOf(bomJoined);
    strayBom.state = "not_joined";
    expect(() => moduleDetail(stray)).toThrow();
  });

  it("a line of the check joined to no line of the list is read with what it failed", () => {
    const [answer] = withPartsOf(bomUnmatched);
    const bom = moduleDetail(answer).circuits[0]?.partsList.read?.billOfMaterials;
    expect(bom?.rows.map((row) => row.state)).toEqual(["no_line", "no_line", "no_part_number"]);
    expect(bom?.unmatched).toEqual([
      {
        node: "electrical.wheel_encoder",
        label: "Wheel encoder",
        partNumber: null,
        verdict: "fails",
        shipsFrom: "non_eea",
        importVat: "flagged",
        customs: "flagged",
        failed: ["6 week to Norway is above the four-week limit"],
        comparedWithSheet: "not chosen",
      },
    ]);
    expect(bom?.unmatchedTotal).toBe(1);
    // Fewer lines counted than are listed is refused: the list is some of those counted.
    const [over, overBom] = withPartsOf(bomUnmatched);
    (overBom as unknown as Record<string, unknown>).unmatched_total = 0;
    expect(() => moduleDetail(over)).toThrow();
  });

  it("says each word of the check in words, and shows a word it does not know as written", () => {
    expect(["passes", "incomplete", "fails"].map((word) => bomVerdict(word))).toEqual([
      "Passes",
      "Incomplete",
      "Fails",
    ]);
    expect(["flagged", "not flagged", "unknown"].map((word) => bomFlag(word))).toEqual([
      "Flagged",
      "Not flagged",
      "Unknown",
    ]);
    expect(["norway", "eea", "non_eea", "unknown"].map((word) => bomRegion(word))).toEqual([
      "Norway",
      "EEA",
      "Outside the EEA",
      "Unknown",
    ]);
    expect(bomRowState("ambiguous")).toBe("Two lines of the check have this part number");
    for (const word of ["cleared", "toString", "constructor"]) {
      expect(bomVerdict(word)).toBe(word);
      expect(bomFlag(word)).toBe(word);
      expect(bomRegion(word)).toBe(word);
      expect(bomRowState(word)).toBe(word);
    }
  });
});

describe("the Design files screen", () => {
  it("lists the run's modules and reads only the run's routes and its design-files routes", async () => {
    const host = await mount();
    const list = host.querySelector('nav[aria-label="Modules with design files"]');
    expect([...(list?.querySelectorAll("a") ?? [])].map((a) => text(a))).toEqual([
      "Module bracket",
      "Module sensor-wiring",
    ]);
    expect(text(list)).toContain("Part sensor_bracket");
    expect(text(list)).toContain("Schematic sensor_wiring");
    expect(list?.querySelector('a[aria-current="page"]')?.getAttribute("href")).toBe(
      `#/orchestration/design-files?run=0%2Frun-7&module=${BRACKET}`,
    );
    expect(new Set(asked)).toEqual(
      new Set([
        "/api/runs",
        `${BASE}/config`,
        `${BASE}/status`,
        `${BASE}/design-files`,
        `${BASE}/design-files/${BRACKET}`,
      ]),
    );
  });

  it("says at the module's head that the page shows records, and where the gate's judgements are", async () => {
    const host = await mount();
    const article = host.querySelector('article[aria-label="Module bracket"]');
    expect(text(article?.querySelector(".pg-design-head") ?? null)).toContain(
      "As the module recorded it",
    );
    const said = article?.querySelector('[data-as-recorded="yes"]') ?? null;
    expect(text(said)).toContain("as the module recorded it");
    // The gate does hold some values to a range, so the page never says that it held none.
    expect(text(said)).not.toContain("leaves the magnitudes unchecked");
    expect(text(said)).not.toContain("checked none of it");
    expect(text(said)).toContain("Most values here have no sourced range yet");
    expect(text(said)).toContain("Gate checks shows which ones the gate judged");
    expect(said?.querySelector("a")?.getAttribute("href")).toBe(
      "#/orchestration/gate-checks?run=0%2Frun-7",
    );
    // Nothing is drawn as a verdict: no pass, no fail, anywhere on the screen.
    expect(host.querySelectorAll(".pg-verdict").length).toBe(0);
    expect(text(section(host, "Part sensor_bracket"))).toContain("As the module recorded it");
  });

  it("shows a part's mass properties as an engineer reads them, the exact figure on hover and in the fold", async () => {
    const host = await mount();
    const rows = rowsOf(table(host, "Mass properties"));
    expect(rows.map((row) => text(row.querySelector("th")))).toEqual([
      "Bounding box, high corner",
      "Bounding box, low corner",
      "Centre of mass",
      "Inertia",
      "Mass",
      "Volume",
    ]);
    const mass = rows.find((row) => row.getAttribute("data-quantity") === "mass");
    // 0.003937 kg reads 3.94 g; the exact recorded figure is the hover.
    expect(text(mass?.querySelector(".pg-quantity-value") ?? null)).toBe("3.94");
    expect(text(mass?.querySelector(".pg-quantity-unit") ?? null)).toBe("g");
    expect(mass?.querySelector(".pg-quantity")?.getAttribute("title")).toBe(
      "0.003937393885370021 kg as recorded",
    );
    const inertia = rows.find((row) => row.getAttribute("data-quantity") === "inertia");
    const units = [...(inertia?.querySelectorAll(".pg-quantity-unit") ?? [])].map((u) => text(u));
    // One unit for the whole matrix, chosen by its largest figure, written with symbols.
    expect(units).toEqual(Array(9).fill("g·mm²"));
    expect(text(inertia ?? null)).toContain("About the centre of mass");
    const centre = rows.find((row) => row.getAttribute("data-quantity") === "centre_of_mass");
    expect(centre?.querySelectorAll(".pg-quantity").length).toBe(3);
    // Every figure of the table is a value with its unit.
    for (const row of rows)
      for (const q of row.querySelectorAll(".pg-quantity"))
        expect(text(q.querySelector(".pg-quantity-unit"))).not.toBe("");
    const given = rowsOf(table(host, "What the record took as given"));
    expect(text(given[0] ?? null)).toContain("Density");
    expect(text(given[0] ?? null)).toContain("kg/m³");
    expect(given[0]?.querySelector(".pg-quantity-unit")?.textContent).toBe("kg/m³");
    const part = section(host, "Part sensor_bracket");
    // The fingerprints and the exact figures are in the part's technical details, closed.
    const fold = part?.querySelector("details.pg-technical") ?? null;
    expect(fold?.hasAttribute("open")).toBe(false);
    expect(text(fold)).toContain("Geometry hash");
    expect(text(fold)).toContain("sha256:0eef3b71f9e2");
    expect(text(fold)).toContain("0.003937393885370021 kg");
    expect(text(part)).toContain("build123d 0.13.0");
  });

  it("names the STEP and the STL by size; their sha256 and their match are in the fold, not the row", async () => {
    const host = await mount();
    const exported = table(host, "Exported files of sensor_bracket");
    expect([...(exported?.querySelectorAll("thead th") ?? [])].map((th) => text(th))).toEqual([
      "What it is",
      "File",
      "Size",
    ]);
    const rows = rowsOf(exported);
    expect(rows.map((row) => text(row.querySelector("th")))).toEqual(["STEP model", "STL mesh"]);
    expect(rows.map((row) => row.getAttribute("data-standing"))).toEqual(["matches", "matches"]);
    expect(text(rows[0] ?? null)).toContain("exports/sensor_bracket.step");
    expect(text(rows[0] ?? null)).toContain("30.0kB");
    expect(rows[0]?.querySelector('[title="30034 byte as recorded"]')).not.toBeNull();
    // A match is the normal case: the row says nothing of it and draws no fingerprint.
    expect(text(rows[0] ?? null)).not.toContain("3365faf179df");
    expect(text(rows[0] ?? null)).not.toContain("Matches its record");
    expect(rows[0]?.querySelector(".pg-design-warning")).toBeNull();
    const facts = section(host, "Part sensor_bracket")?.querySelector(
      '[data-file-facts="exports/sensor_bracket.step"]',
    );
    expect(text(facts ?? null)).toContain("3365faf179df");
    expect(text(facts ?? null)).toContain("Matches its record");
    expect(host.querySelector('[role="alert"]')).toBeNull();
    expect(text(section(host, "Part sensor_bracket"))).toContain(
      "No drawing of this part has been made.",
    );
  });

  it("a file changed since recorded is marked in the list, at the head and on its line", async () => {
    serve({ bracket: bracketChanged }, listingChanged);
    const host = await mount();
    const list = host.querySelector('nav[aria-label="Modules with design files"]');
    expect(text(list)).toContain("Changed since recorded");
    const banner = host.querySelector('article[aria-label="Module bracket"] > [role="alert"]');
    expect(text(banner)).toContain("Changed since recorded");
    expect(text(banner)).toContain("One file of this module is not the bytes its record names");
    const rows = rowsOf(table(host, "Exported files of sensor_bracket"));
    expect(rows.map((row) => row.getAttribute("data-standing"))).toEqual(["changed", "matches"]);
    const step = rows[0] ?? null;
    expect(text(step)).toContain("Changed since recorded");
    expect(text(step)).not.toContain("Matches its record");
    // Said in red on its own row.
    expect(step?.querySelector('.pg-design-warning[data-warning="yes"]')).not.toBeNull();
    // Both are shown: the bytes as they lie now, and what the record names.
    expect(text(step)).toContain("Its record names");
    expect(step?.querySelector('[title="30034 byte as recorded"]')).not.toBeNull();
    expect(text(step)).toContain("3365faf179df");
  });

  it("a file two records disagree about is said to be that, with the reason, never a match", async () => {
    const torn = copy(bracket) as unknown as {
      files: { state: string; reason: string | null }[];
    };
    const first = torn.files[0];
    if (first === undefined) throw new Error("no file");
    first.state = "conflict";
    first.reason =
      "records of the module name different bytes for it (another.result.json, sensor_bracket.result.json), so none is believed";
    serve({ bracket: torn });
    const host = await mount();
    const step = rowsOf(table(host, "Exported files of sensor_bracket"))[0] ?? null;
    expect(step?.getAttribute("data-standing")).toBe("conflict");
    expect(text(step)).toContain("Its records disagree");
    expect(text(step)).toContain("another.result.json");
    expect(text(step)).toContain("so none is believed");
    expect(text(step)).not.toContain("Matches its record");
    expect(step?.querySelector(".pg-status-strong")).not.toBeNull();
  });

  it("links a part's drawing by the Drawings view's route when the run holds one", async () => {
    const drawn = copy(bracket) as unknown as { parts: { drawing: { exists: boolean } }[] };
    const first = drawn.parts[0];
    if (first === undefined) throw new Error("no part");
    first.drawing.exists = true;
    serve({ bracket: drawn });
    const host = await mount();
    const link = [...(section(host, "Part sensor_bracket")?.querySelectorAll("a") ?? [])].find(
      (a) => text(a) === "Open this part's drawing",
    );
    expect(link?.getAttribute("href")).toBe(
      "#/orchestration/drawings?run=0%2Frun-7&part=sensor_bracket",
    );
  });

  it("says no image was exported, names the KiCad file, and draws nothing of it", async () => {
    const host = await mount(onWiring);
    const schematic = section(host, "Schematic sensor_wiring");
    expect(text(schematic)).toContain(
      "The schematic is in the module as a KiCad file; no image was exported.",
    );
    expect(host.querySelectorAll("img, svg image, object, iframe, embed").length).toBe(0);
    const line = schematic?.querySelector('[data-file="sensor_wiring.kicad_sch"]') ?? null;
    expect(text(line)).toContain("sensor_wiring.kicad_sch");
    expect(line?.querySelector('[title="9655 byte as recorded"]')).not.toBeNull();
    expect(line?.getAttribute("data-standing")).toBe("not_recorded");
    // Not named by a record is said on the line, in grey: it is not a mismatch.
    expect(text(line)).toContain("No record names its bytes");
    expect(line?.querySelector('[data-warning="no"]')).not.toBeNull();
    // Its sha256 is in the technical details of every file of the module.
    const every = section(host, "Every file of this module's design");
    expect(
      text(every?.querySelector('[data-file-facts="sensor_wiring.kicad_sch"]') ?? null),
    ).toContain("606353deb381");
    expect(text(line)).not.toContain("Matches its record");
  });

  it("shows the rules check's result and says its date is a fixed one", async () => {
    const host = await mount(onWiring);
    const rules = section(host, "Rules check");
    const facts = [...(rules?.querySelectorAll(".pg-design-fact") ?? [])].map((f) => text(f));
    expect(facts[0]).toBe("Errors0");
    expect(facts[1]).toBe("Warnings0");
    expect(facts[2]).toBe("Exclusions0");
    expect(facts[3]).toContain("2000-01-01T00:00:00");
    expect(facts[3]).toContain("a fixed date the export helper writes");
    expect(facts[3]).toContain("not the time the check ran");
    expect(text(rules)).toContain("The report lists no error and no warning.");
    expect(text(rules)).toContain("The report lists no exclusion.");
    expect(text(rules)).toContain("Checks the report says it left out");
    expect(rules?.querySelectorAll(".pg-design-list li").length).toBe(4);
    // A report with no finding is not drawn as a pass: the screen judges nothing.
    expect(rules?.querySelectorAll(".pg-verdict").length).toBe(0);
  });

  /** The wiring's answer with its rules check or its netlist changed as ``change`` says. */
  const changed = (which: "rules_check" | "netlist", change: Record<string, unknown>) => {
    const answer = copy(wiring) as unknown as { circuits: Record<string, object>[] };
    const [first] = answer.circuits;
    if (first === undefined) throw new Error("the served wiring holds a circuit");
    first[which] = { ...first[which], ...change };
    return answer;
  };

  it("says how many findings of a long report are shown, and never none beside an error", async () => {
    serve({ wiring: changed("rules_check", { total: 1001, errors: 1 }) });
    const rules = section(await mount(onWiring), "Rules check");
    expect(text(rules)).toContain("Errors1");
    expect(text(rules)).not.toContain("The report lists no error and no warning.");
    expect(text(rules)).toContain("0 of the report's 1001 findings and exclusions are listed here");
  });

  it("never says that a report lists no warning beside a count of warnings", async () => {
    serve({ wiring: changed("rules_check", { total: 1001, errors: 0, warnings: 1 }) });
    const rules = section(await mount(onWiring), "Rules check");
    expect(text(rules)).toContain("Warnings1");
    expect(text(rules)).not.toContain("The report lists no error and no warning.");
  });

  it("says how many pin connections of a long netlist are shown, and names a net with none", async () => {
    const nets = [
      {
        name: "/5V",
        code: "1",
        connections: [{ reference: "J1", pin: "1", function: "", type: "passive" }],
        connections_total: 100,
      },
      { name: "/GND", code: "2", connections: [], connections_total: 3 },
    ];
    serve({ wiring: changed("netlist", { nets, nets_total: 2, connections_total: 103 }) });
    const list = section(await mount(onWiring), "Netlist");
    expect(text(list)).toContain("The first 1 of 103 pin connections are shown.");
    expect(text(list?.querySelector('tr[data-net="/GND"]') ?? null)).toContain(
      "its 3 pins are not listed here",
    );
  });

  it("a server that sent no count of pins claims none, and still names a net with no pin", async () => {
    const nets = [{ name: "/GND", code: "2", connections: [] }];
    serve({ wiring: changed("netlist", { nets, nets_total: 1 }) });
    const list = section(await mount(onWiring), "Netlist");
    expect(text(list)).not.toContain("pin connections are shown");
    expect(text(list?.querySelector('tr[data-net="/GND"]') ?? null)).toContain("no pin listed");
  });

  it("shows the netlist as a connection table and the parts list as recorded", async () => {
    const host = await mount(onWiring);
    const nets = rowsOf(table(host, "Netlist"));
    expect(nets.length).toBe(8);
    expect(nets.map((row) => row.getAttribute("data-net"))).toEqual([
      ...Array<string>(3).fill("/5V"),
      ...Array<string>(3).fill("/GND"),
      ...Array<string>(2).fill("/SENSOR_OUT"),
    ]);
    expect([...(nets[1]?.querySelectorAll("td") ?? [])].map((cell) => text(cell))).toEqual([
      "J1",
      "3",
      "Pin_3_3",
      "passive",
    ]);
    expect(text(section(host, "Netlist"))).toContain("3 nets joining 3 components");
    const parts = table(host, "Parts list");
    expect([...(parts?.querySelectorAll("thead th") ?? [])].map((th) => text(th))).toEqual([
      "Reference",
      "Value",
      "Footprint",
      "Quantity",
      "DNP",
    ]);
    expect(rowsOf(parts).map((row) => text(row.querySelector("th")))).toEqual([
      "Reference C1",
      "Reference J1",
      "Reference J2",
    ]);
    expect(text(rowsOf(parts)[0] ?? null)).toContain("10u");
    const panel = section(host, "Parts list");
    expect(text(panel)).toContain("The parts list records no part number.");
    const bom = panel?.querySelector('[data-bill-of-materials="not_joined"]') ?? null;
    expect(text(bom)).toContain("No purchasing verdict");
    expect(text(bom)).toContain("no record joins the two");
  });

  it("shows a matched line's verdict and flags beside the list, labelled as example prices", async () => {
    const [answer] = withPartsOf(bomJoined);
    serve({ wiring: answer });
    const host = await mount(onWiring);
    const parts = table(host, "Parts list");
    expect([...(parts?.querySelectorAll("thead th") ?? [])].map((th) => text(th))).toEqual([
      "Reference",
      "Value",
      "MPN",
      "Quantity",
      "Verdict (example prices)",
      "Import VAT",
      "Customs",
    ]);
    const [matched, noLine, noNumber] = rowsOf(parts);
    expect(matched?.querySelector("[data-bom-verdict]")?.getAttribute("data-bom-verdict")).toBe(
      "fails",
    );
    expect(
      [...(matched?.querySelectorAll("td") ?? [])].slice(-3).map((cell) => text(cell)),
    ).toEqual(["Fails", "Flagged", "Flagged"]);
    // A line the server joined to nothing says why, and carries no verdict and no flag.
    expect(text(noLine ?? null)).toContain("No line of the check has this part number");
    expect(text(noNumber ?? null)).toContain("No part number on this line");
    for (const row of [noLine, noNumber]) {
      expect(row?.querySelector("[data-bom-verdict]") ?? null).toBeNull();
      expect(row?.querySelector("[data-bom-import-vat]") ?? null).toBeNull();
      expect(row?.querySelector("[data-bom-customs]") ?? null).toBeNull();
    }
    const panel = section(host, "Parts list");
    const note = panel?.querySelector('[data-bill-of-materials="joined"]') ?? null;
    expect(text(note)).toContain("Purchasing verdicts, example prices:");
    expect(text(note)).toContain("not live distributor data");
    expect(text(note)).toContain("nothing is ordered");
    expect(text(note)).toContain("maker's part number");
    expect(panel?.querySelector('[data-bill-of-materials="not_joined"]') ?? null).toBeNull();
  });

  it("lists a failing line no line of the list is joined to, with its failing fact", async () => {
    const [answer] = withPartsOf(bomUnmatched);
    serve({ wiring: answer });
    const host = await mount(onWiring);
    const lines = rowsOf(
      table(
        host,
        "Lines of the bill-of-materials check that no line of this list is joined to (example prices)",
      ),
    );
    expect(lines.map((row) => row.getAttribute("data-bom-unmatched"))).toEqual([
      "electrical.wheel_encoder",
    ]);
    expect([...(lines[0]?.querySelectorAll("td") ?? [])].map((cell) => text(cell))).toEqual([
      "part number not chosen",
      "Fails",
      "Outside the EEA",
      "Flagged",
      "Flagged",
      "6 week to Norway is above the four-week limit",
    ]);
    // No line of the list carries a verdict that is not its own.
    expect(table(host, "Parts list")?.querySelector("[data-bom-verdict]") ?? null).toBeNull();
  });

  it("shows an unknown region's flags as unknown, never as not flagged", async () => {
    const [answer, bom] = withPartsOf(bomJoined);
    const line = bom.rows[0]?.line;
    if (line === null || line === undefined) throw new Error("no matched line");
    Object.assign(line, {
      verdict: "incomplete",
      ships_from: "unknown",
      import_vat: "unknown",
      customs: "unknown",
      failed: [],
    });
    serve({ wiring: answer });
    const host = await mount(onWiring);
    const [matched] = rowsOf(table(host, "Parts list"));
    expect(
      [...(matched?.querySelectorAll("td") ?? [])].slice(-3).map((cell) => text(cell)),
    ).toEqual(["Incomplete", "Unknown", "Unknown"]);
    expect(text(matched ?? null)).not.toContain("Not flagged");
  });

  it("says beside a matched line's verdict that its part number was not compared, where the sheet states none", async () => {
    const [answer, bom] = withPartsOf(bomJoined);
    const line = bom.rows[0]?.line;
    if (line === null || line === undefined) throw new Error("no matched line");
    line.compared_with_sheet = "sheet names none";
    serve({ wiring: answer });
    const host = await mount(onWiring);
    const [matched] = rowsOf(table(host, "Parts list"));
    const verdict = matched?.querySelector("[data-bom-verdict]") ?? null;
    expect(text(verdict)).toContain("Fails");
    expect(text(verdict)).toContain(
      "not compared: the sheet's entry states no part number, so the verdict is of the sheet's " +
        "figures for the line's node",
    );
    expect(verdict?.getAttribute("data-bom-compared")).toBe("sheet names none");
  });

  it("says nothing of a comparison where the sheet states the plan's own number", async () => {
    const [answer] = withPartsOf(bomJoined);
    serve({ wiring: answer });
    const host = await mount(onWiring);
    const [matched] = rowsOf(table(host, "Parts list"));
    expect(text(matched ?? null)).not.toContain("not compared");
  });

  it("says a listed line's part number was not compared, where the sheet states none", async () => {
    const [answer, bom] = withPartsOf(bomUnmatched);
    const [line] = bom.unmatched as Record<string, unknown>[];
    if (line === undefined) throw new Error("no unmatched line");
    Object.assign(line, { part_number: "JGA25-370", compared_with_sheet: "sheet names none" });
    serve({ wiring: answer });
    const host = await mount(onWiring);
    const lines = rowsOf(
      table(
        host,
        "Lines of the bill-of-materials check that no line of this list is joined to (example prices)",
      ),
    );
    const [number] = [...(lines[0]?.querySelectorAll("td") ?? [])];
    expect(text(number ?? null)).toContain("JGA25-370");
    expect(text(number ?? null)).toContain("not compared");
  });

  it("says how many lines of the check it does not list, past its bound", async () => {
    const [answer, bom] = withPartsOf(bomUnmatched);
    (bom as unknown as Record<string, unknown>).unmatched_total = 70;
    serve({ wiring: answer });
    const host = await mount(onWiring);
    expect(text(section(host, "Parts list"))).toContain(
      "The first 1 of 70 lines of the check joined to no line of this list are listed.",
    );
  });

  it("draws no verdict column for a list the server did not join", async () => {
    const [answer, bom] = withPartsOf(bomJoined);
    bom.state = "joined_in_part";
    bom.rows = [];
    serve({ wiring: answer });
    const host = await mount(onWiring);
    const parts = table(host, "Parts list");
    expect([...(parts?.querySelectorAll("thead th") ?? [])].map((th) => text(th))).toEqual([
      "Reference",
      "Value",
      "MPN",
      "Quantity",
    ]);
    expect(parts?.querySelector("[data-bom-verdict]") ?? null).toBeNull();
    expect(
      section(host, "Parts list")?.querySelector('[data-bill-of-materials="joined_in_part"]'),
    ).not.toBeNull();
  });

  it("lists findings and each exclusion with its reason, and a real date is not called fixed", async () => {
    serve({ wiring: wiringDoctored });
    const host = await mount(onWiring);
    const rules = section(host, "Rules check");
    const facts = [...(rules?.querySelectorAll(".pg-design-fact") ?? [])].map((f) => text(f));
    expect(facts.slice(0, 3)).toEqual(["Errors1", "Warnings1", "Exclusions2"]);
    expect(facts[3]).toContain("2026-11-30T19:54:00");
    expect(facts[3]).not.toContain("fixed");
    const found = rowsOf(table(host, "Findings"));
    expect(found.map((row) => row.getAttribute("data-severity"))).toEqual(["error", "warning"]);
    expect(text(found[0] ?? null)).toContain("Pin not connected");
    expect(text(found[0] ?? null)).toContain("Symbol J1 Pin 1");
    const excluded = rowsOf(table(host, "Exclusions, each with its reason"));
    expect(excluded.map((row) => row.getAttribute("data-reasoned"))).toEqual(["yes", "no"]);
    expect(text(excluded[0] ?? null)).toContain("the supply comes in on J2");
    expect(text(excluded[1] ?? null)).toContain("No reason is recorded in the report");
    expect(text(section(host, "Parts list"))).toContain(
      "Part numbers are recorded in the column MPN.",
    );
  });

  it("draws a served picture only as an image from the server's route, and says what made it", async () => {
    serve({ wiring: wiringDoctored });
    const host = await mount(onWiring);
    const images = [...host.querySelectorAll("img")];
    expect(images.map((img) => img.getAttribute("src"))).toEqual([
      schematicImageRoute(BASE, WIRING),
    ]);
    expect(images[0]?.getAttribute("alt")).toContain("The schematic sensor_wiring");
    const schematic = section(host, "Schematic sensor_wiring");
    expect(text(schematic)).not.toContain("no image was exported");
    expect(text(schematic)).toContain(
      "Picture made after the run from the committed schematic, by KiCad 10.0.8.",
    );
    expect(text(schematic)).toContain("The run did not make this picture");
    const line = schematic?.querySelector("[data-image-line]") ?? null;
    expect(line?.getAttribute("data-file")).toBe(
      "schematics/modules/sensor-wiring/sensor_wiring.svg",
    );
    expect(text(line)).toContain("cccccccccccc");
  });

  it("a picture the server refuses is not drawn at all, and its reason is shown in its place", async () => {
    serve({ wiring: wiringRefused });
    const host = await mount(onWiring);
    expect(host.querySelectorAll("img").length).toBe(0);
    const alert = section(host, "Schematic sensor_wiring")?.querySelector('[role="alert"]');
    expect(text(alert ?? null)).toContain("The picture of the schematic is not shown");
    expect(text(alert ?? null)).toContain("it holds the element script");
    expect(text(host)).not.toContain("Picture made after the run");
  });

  it("a picture whose bytes are not the ones its record names says changed since recorded and is not drawn", async () => {
    const changed = copy(wiringDoctored) as unknown as {
      circuits: { image: { state: string; reason: string | null } }[];
    };
    const first = changed.circuits[0];
    if (first === undefined) throw new Error("no circuit");
    first.image = {
      ...first.image,
      state: "changed",
      reason: "the picture's bytes are not the ones its record names, so it is not shown",
    };
    serve({ wiring: changed });
    const host = await mount(onWiring);
    expect(host.querySelectorAll("img").length).toBe(0);
    const alert = section(host, "Schematic sensor_wiring")?.querySelector('[role="alert"]');
    expect(text(alert ?? null)).toContain("Changed since recorded");
    expect(text(alert ?? null)).toContain("not the ones its record names");
    expect(text(host)).not.toContain("Picture made after the run");
  });

  it("a served picture whose record gave no version is not drawn", async () => {
    const odd = copy(wiringDoctored) as unknown as {
      circuits: { image: { kicad_version: string | null } }[];
    };
    const first = odd.circuits[0];
    if (first === undefined) throw new Error("no circuit");
    first.image = { ...first.image, kicad_version: null };
    serve({ wiring: odd });
    const host = await mount(onWiring);
    expect(host.querySelectorAll("img").length).toBe(0);
  });

  it("a word the screen does not know is shown as written and never as a match or an image", async () => {
    const odd = copy(wiring) as unknown as {
      files: { state: string }[];
      circuits: { image: { state: string; reason: string | null } }[];
    };
    for (const row of odd.files) row.state = "verified_elsewhere";
    const first = odd.circuits[0];
    if (first === undefined) throw new Error("no circuit");
    first.image = { ...first.image, state: "pending_review", reason: null };
    serve({ wiring: odd });
    const host = await mount(onWiring);
    expect(host.querySelectorAll("img").length).toBe(0);
    expect(text(host)).toContain("Verified elsewhere");
    expect(text(host)).not.toContain("Matches its record");
    expect(text(section(host, "Schematic sensor_wiring"))).toContain("Pending review");
    expect(standingWords("matches")).toBe("Matches its record");
    expect(standingWords("verified")).toBe("Verified");
    expect(fileKind("exports/a.step")).toBe("STEP model");
    expect(fileKind("exports/a.bin")).toBe("Other file");
  });

  it("markup in a file's text is drawn as text", async () => {
    const marked = copy(wiring) as unknown as {
      circuits: { netlist: { nets: { name: string }[] }; parts_list: { rows: string[][] } }[];
    };
    const first = marked.circuits[0];
    const net = first?.netlist.nets[0];
    const row = first?.parts_list.rows[0];
    if (net === undefined || row === undefined) throw new Error("no net");
    net.name = '<img src=x onerror="window.pwned=1">';
    row[1] = "<script>window.pwned=1</script>";
    serve({ wiring: marked });
    const host = await mount(onWiring);
    expect(host.querySelectorAll("img, script").length).toBe(0);
    expect(text(table(host, "Netlist"))).toContain('<img src=x onerror="window.pwned=1">');
    expect(text(table(host, "Parts list"))).toContain("<script>window.pwned=1</script>");
  });

  it("a part whose record is refused shows the reason and none of its values", async () => {
    const refused = copy(bracket) as unknown as { parts: unknown[] };
    refused.parts = [
      {
        part: "sensor_bracket",
        record_file: "sensor_bracket.result.json",
        state: "refused",
        reason: "mass is a bare value: every quantity is a value with its unit",
      },
    ];
    serve({ bracket: refused });
    const host = await mount();
    const part = section(host, "Part sensor_bracket");
    expect(text(part?.querySelector('[role="alert"]') ?? null)).toContain("mass is a bare value");
    expect(table(host, "Mass properties")).toBeNull();
  });

  it("a module the server refused, and a line the page cannot read, are rows of their own", async () => {
    const rows = copy(listing) as { modules: Record<string, unknown>[] };
    const first = rows.modules[0];
    if (first === undefined) throw new Error("no row");
    rows.modules[0] = {
      ...first,
      state: "refused",
      reason: "a link in a module's folder is not followed",
    };
    rows.modules.push({ subtask: "x y", state: "read" });
    answers[`${BASE}/design-files`] = [200, rows];
    answers[`${BASE}/design-files/${BRACKET}`] = [
      422,
      { error: "a link in a module's folder is not followed" },
    ];
    const host = await mount();
    const list = host.querySelector('nav[aria-label="Modules with design files"]');
    expect(list?.querySelectorAll("li").length).toBe(3);
    expect(text(list)).toContain("could not be read: a link in a module's folder is not followed");
    expect(text(list)).toContain("A module the page could not read");
    expect(text(host)).toContain("This module's design files could not be read");
    expect(host.querySelector('article[aria-label="Module bracket"]')).toBeNull();
  });

  it("a run with no design files says so, and a refused list shows nothing in part", async () => {
    answers[`${BASE}/design-files`] = [200, { folder: "worktrees/_integration", modules: [] }];
    let host = await mount();
    expect(text(host)).toContain("No design files in this run");
    act(() => {
      root?.unmount();
    });
    document.body.replaceChildren();
    answers[`${BASE}/design-files`] = [422, { error: "the run-event log holds a line" }];
    host = await mount();
    expect(text(host)).toContain("The run's design files could not be read");
    expect(host.querySelector('nav[aria-label="Modules with design files"]')).toBeNull();
  });

  it("offers nothing that decides or changes anything", async () => {
    const host = await mount(onWiring);
    expect(host.querySelectorAll("form, textarea, input, select").length).toBe(0);
    const buttons = [...host.querySelectorAll("button")].map((b) => text(b));
    expect(buttons.filter((b) => /approve|reject|release|decide|sign|order|buy/i.test(b))).toEqual(
      [],
    );
  });
});

describe("the screen's own sources", () => {
  const here = dirname(fileURLToPath(import.meta.url));
  const sources = readdirSync(here)
    .filter((name) => /\.(ts|tsx)$/.test(name) && !name.includes(".test."))
    .map((name) => readFileSync(join(here, name), "utf8"));

  it("has sources to read", () => {
    expect(sources.length).toBeGreaterThan(1);
  });

  it("uses no raw markup, no object, frame or embed, and fetches nothing itself", () => {
    for (const source of sources) {
      expect(source).not.toMatch(/dangerouslySetInnerHTML|innerHTML|<object|<iframe|<embed/);
      expect(source).not.toMatch(/\bfetch\(|XMLHttpRequest|WebSocket|EventSource/);
    }
  });

  it("draws exactly one image, whose source is the schematic image route", () => {
    const images = sources.join("\n").match(/<img\b/g) ?? [];
    expect(images.length).toBe(1);
    expect(sources.join("\n")).toMatch(/src=\{schematicImageRoute\(base, module\.subtask\)\}/);
  });

  it("imports no other screen: the Drawings view is linked by its route alone", () => {
    for (const source of sources) expect(source).not.toMatch(/from "\.\.\/drawings|registry"/);
  });
});
