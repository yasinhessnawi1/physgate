// @vitest-environment happy-dom
/**
 * The Drawings screen over the answers the server's drawings routes send.
 *
 * The files in ``api/served/drawing*.json`` are those routes' own answers for the committed
 * chassis plate's drawing planted in a finished run: as made, with the part changed in the run's
 * merged module after the drawing was made (stale), with an SVG that holds a script (its sheet
 * refused), with a release file beside it that the queue holds no approval for, and with a
 * person's approve of its release item in the run's queue (released). A later
 * record layout's answer is one of them with fields added here, since no such record is written
 * yet. The screen is mounted over a stand-in ``fetch`` that answers exactly those.
 */
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { drawingDetail, drawingsListing, PART_PATTERN, sheetRoute } from "../../api/drawings";
import { queueListing } from "../../api/queue";
import released from "../../api/served/drawing-plate-released.json";
import releaseApproved from "../../api/served/drawing-release-queue-approved.json";
import releaseOpen from "../../api/served/drawing-release-queue-open.json";
import refusedSheet from "../../api/served/drawing-plate-sheet-refused.json";
import signed from "../../api/served/drawing-plate-signed.json";
import stale from "../../api/served/drawing-plate-stale.json";
import plate from "../../api/served/drawing-plate.json";
import listing from "../../api/served/drawings-listing.json";
import { bannedIn, FINDING_VERDICT, queueHeadline, SOURCE_WORDS } from "../../words/queue";
import Drawings from "./Drawings";
import { CHECK_NAMES, releaseWord, releaseWords } from "./words";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const BASE = "/api/runs/0/run-7";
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

function serve(detail: unknown = plate, rows: unknown = listing) {
  answers = {
    "/api/runs": [200, RUNS],
    [`${BASE}/config`]: [200, CONFIG],
    [`${BASE}/status`]: [200, GOING],
    [`${BASE}/drawings`]: [200, rows],
    [`${BASE}/drawings/plate`]: [200, detail],
    // The models route's answer for a run whose drawings hold no 3D view.
    [`${BASE}/models`]: [200, { folder: "drawings", models: [] }],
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
    root?.render(<Drawings setHeader={() => undefined} query={new URLSearchParams(search)} />);
  });
  for (let i = 0; i < 8; i += 1)
    await act(async () => {
      await Promise.resolve();
    });
  return host;
}

const text = (el: Element | null): string => (el?.textContent ?? "").replace(/\s+/g, " ").trim();
const section = (host: Element, label: string): Element | null =>
  host.querySelector(`section[aria-label="${label}"]`);

/** A later record layout's answer: the served one with fields this module has no name for. */
function laterLayout(from: unknown = released): Record<string, unknown> {
  const answer = copy(from) as Record<string, unknown> & { record: Record<string, unknown> };
  // The second layout's four fields, shaped as that layout's record writes them.
  answer.record.schema = 2;
  answer.record.datum = {
    letter: "A",
    chosen_by: "largest planar face",
    tie_break: "the lower face",
    face: {
      normal: { value: [0, 0, -1], unit: "1" },
      centre: { value: [55, 30, 0], unit: "mm" },
      area: { value: 6567.8, unit: "mm**2" },
    },
    corner: { value: [0, 0, 0], unit: "mm" },
    u: { value: [1, 0, 0], unit: "1" },
    v: { value: [0, 1, 0], unit: "1" },
  };
  answer.record.holes = [
    {
      id: "h1",
      diameter: { value: 3.2, unit: "mm" },
      position: { u: { value: 5, unit: "mm" }, v: { value: 5, unit: "mm" } },
      axis: { value: [0, 0, 1], unit: "1" },
      tag: "clearance",
      fit: {
        designation: "H7",
        letter: "H",
        grade: "IT7",
        upper: { value: 12, unit: "um" },
        lower: { value: 0, unit: "um" },
      },
      position_tolerance: {
        tolerance: { value: 0.1, unit: "mm" },
        zone: "cylindrical",
        datums: ["A"],
      },
    },
  ];
  answer.record.fit_table = {
    file: "iso286.json",
    source: "a cited table",
    sha256: "c".repeat(64),
  };
  answer.record.pmi = null;
  // What the server sends once the queue holds the approval: only the server says so.
  (answer.release as Record<string, unknown>).state = "released";
  answer.not_for_manufacture = false;
  answer.why_not_for_manufacture = [];
  return answer;
}

describe("a drawing's release item, as the queue route sends it, is read by the Queue's reader", () => {
  // The queue route's own answers over a finished run whose queue lists the plate's release
  // item: open, and after a person's approve of it.
  it("the open item is read with the kind it is, though it links no transcript", () => {
    const { open, decided } = queueListing(releaseOpen);
    expect(decided).toEqual([]);
    expect(open.map((item) => item.source)).toEqual(["drawing_release"]);
    const [item] = open;
    // The item the drawing's own answer names once it is approved: one id for these bytes.
    expect(item?.itemId).toBe(released.release.item);
    expect(item?.trajectories).toEqual([]);
    // A decision on it is recorded and changes nothing in the run, whichever the verb.
    expect(item?.consequence?.onApprove).toBe("record_only");
    expect(item?.consequence?.onReject).toBe("record_only");
    expect(item?.consequence?.whyRecordOnly).toBe("source");
  });

  it("the approved item is read as decided, with nothing left open", () => {
    const { open, decided } = queueListing(releaseApproved);
    expect(open).toEqual([]);
    expect(decided.map((d) => [d.itemId, d.decision])).toEqual([
      [released.release.item, "approve"],
    ]);
  });

  it("the item is named in words that say what each verb binds and promise nothing of the run", () => {
    const words = SOURCE_WORDS.drawing_release;
    expect(words.kind).toBe("A drawing to sign off");
    expect(words.why).toContain("bound to the drawing's record by the sha256 it shows");
    expect(words.why).toContain("approving signs off exactly those bytes");
    expect(words.why).toContain("rejecting is final for them");
    expect(words.why).toContain("no decision changes anything in it");
    expect(bannedIn(`${words.kind} ${words.why}`)).toEqual([]);
    expect(FINDING_VERDICT.drawing_release).toBeNull();
    expect(queueHeadline({ source: "drawing_release", decisionRequired: "x" })).toBe(
      "A drawing to sign off",
    );
  });
});

describe("the answers are read as the routes send them", () => {
  it("the listing names the plate's drawing with its states", () => {
    expect(drawingsListing(listing)).toEqual([
      {
        kind: "read",
        part: "plate",
        geometryHash: plate.record.geometry_hash,
        stale: "current",
        checks: { passes: 5, fails: 0, stale: 0 },
        sheet: "served",
        release: "no_item",
        notForManufacture: true,
      },
    ]);
  });

  it("a line that is not a drawing's is its own unread row, and the others are still listed", () => {
    const rows = drawingsListing({
      drawings: [{ part: "../etc", state: "read" }, ...listing.drawings, { part: "bracket" }],
    });
    expect(rows.map((row) => row.kind)).toEqual(["unread", "read", "unread"]);
    expect(PART_PATTERN.test("plate")).toBe(true);
    for (const bad of ["Plate", "a.b", "..", "a/b", "", ".a"])
      expect(PART_PATTERN.test(bad), bad).toBe(false);
  });

  it("one drawing is read with every value's unit, and the first layout has no later field", () => {
    const read = drawingDetail(plate);
    expect(read.record.overall).toEqual([
      ["height_z", { value: 3, unit: "mm" }],
      ["length_x", { value: 110, unit: "mm" }],
      ["width_y", { value: 60, unit: "mm" }],
    ]);
    expect(read.sheet.size).toEqual(plate.sheet.size);
    expect(read.titleBlock.map((f) => f.field)).toEqual(plate.title_block.map((f) => f.field));
    expect(read.later).toEqual([]);
    expect(read.notForManufacture).toBe(true);
  });

  it("a later layout's fields are kept by name, whatever they are", () => {
    expect(drawingDetail(laterLayout()).later.map(([name]) => name)).toEqual([
      "datum",
      "holes",
      "fit_table",
      "pmi",
    ]);
  });

  it("an answer that does not say whether the drawing is for manufacture is refused whole", () => {
    for (const said of [undefined, null, "false", 0]) {
      const answer = copy(plate) as Record<string, unknown>;
      if (said === undefined) delete answer.not_for_manufacture;
      else answer.not_for_manufacture = said;
      expect(() => drawingDetail(answer), String(said)).toThrow(/not for manufacture/);
    }
  });

  it("a dimension without its unit refuses the drawing", () => {
    const answer = copy(plate) as unknown as { record: { overall: Record<string, unknown> } };
    answer.record.overall.length_x = 110;
    expect(() => drawingDetail(answer)).toThrow(/never a bare number/);
  });
});

describe("the screen shows one drawing, read only", () => {
  it("lists the run's drawings and reads only the run's routes and its drawings routes", async () => {
    const host = await mount();
    const list = host.querySelector('nav[aria-label="Drawings of this run"]');
    expect(text(list)).toContain("Drawing of plate");
    expect(text(list)).toContain("Not for manufacture");
    expect(list?.querySelector("a")?.getAttribute("href")).toBe(
      "#/orchestration/drawings?run=0%2Frun-7&part=plate",
    );
    expect([...new Set(asked)].sort()).toEqual(
      [
        "/api/runs",
        `${BASE}/config`,
        `${BASE}/drawings`,
        `${BASE}/drawings/plate`,
        // The part's 3D view, beside its sheet.
        `${BASE}/models`,
        `${BASE}/status`,
        // The run's list of build files, where the assembly manual is found.
        `${BASE}/build-files`,
      ].sort(),
    );
  });

  it("draws the sheet as an image from the sheet route, with words for a reader who cannot see it", async () => {
    const host = await mount();
    const images = [...host.querySelectorAll("img")];
    expect(images.map((img) => img.getAttribute("src"))).toEqual([sheetRoute(BASE, "plate")]);
    expect(images[0]?.getAttribute("alt")).toContain("drawing sheet of plate");
    // The file is never fetched as text and never put into the page as markup.
    expect(asked).not.toContain(sheetRoute(BASE, "plate"));
    expect(host.querySelectorAll("svg, object, iframe, embed, script").length).toBe(0);
  });

  it("shows every title block field as the record gives it", async () => {
    const host = await mount();
    const rows = [...(section(host, "Title block")?.querySelectorAll("tbody tr") ?? [])];
    expect(rows.map((row) => row.getAttribute("data-field"))).toEqual(
      plate.title_block.map((f) => f.field),
    );
    expect(rows.map((row) => text(row.querySelector("td")))).toEqual(
      plate.title_block.map((f) => f.value),
    );
    expect(text(rows[3]?.querySelector("th") ?? null)).toBe("Geometry hash");
  });

  it("shows each check with its verdict and what it found", async () => {
    const host = await mount();
    const rows = [...(section(host, "Checks")?.querySelectorAll("tbody tr") ?? [])];
    expect(rows.length).toBe(5);
    expect(rows.map((row) => text(row.querySelector(".pg-verdict")))).toEqual(
      Array(5).fill("✓Pass"),
    );
    expect(rows.map((row) => text(row.querySelector("td:last-child")))).toEqual(
      plate.checks.map((line) => line.message),
    );
    expect(text(rows[0]?.querySelector("th") ?? null)).toBe("Made from the part as it is now");
  });

  it("shows each overall dimension as one value with its unit", async () => {
    const host = await mount();
    const facts = text(section(host, "From the drawing's record"));
    expect(facts).toContain("Length along x");
    const shown = [
      ...(section(host, "From the drawing's record")?.querySelectorAll(".pg-quantity") ?? []),
    ].map((q) => text(q));
    // A value and its unit, in one unbreakable figure (two spans: no space in the text).
    expect(shown).toEqual(["3mm", "110mm", "60mm"]);
  });

  it("says not for manufacture, why, and that it is not released, with a link to the Queue and no way to decide", async () => {
    const host = await mount();
    const head = host.querySelector(".pg-drawing-head");
    expect(text(head)).toContain("Not for manufacture");
    expect(text(host.querySelector(".pg-drawing-why"))).toContain("no person has released it");
    const release = section(host, "Release");
    expect(text(release)).toContain(
      "Not released: the queue holds no release item for this drawing",
    );
    // The queue's own sentence for the standing is shown with it.
    expect(text(release)).toContain("the queue holds no release item for this part.");
    expect(text(release)).not.toContain("What the queue holds");
    expect(text(release)).not.toContain("What the release file claims");
    const link = release?.querySelector("a");
    expect(link?.getAttribute("href")).toBe("#/collaboration/approval-queue?run=0%2Frun-7");
    expect(text(link ?? null)).toBe("Open the Queue");
    // Nothing on the screen decides: no form, no field, and no button that names a decision.
    expect(host.querySelectorAll("form, input, textarea, select").length).toBe(0);
    const buttons = [...host.querySelectorAll("button")].map((b) => text(b));
    expect(buttons.filter((b) => /approve|reject|release|decide|sign/i.test(b))).toEqual([]);
    expect(asked.every((path) => path.startsWith("/api/"))).toBe(true);
    expect(vi.mocked(fetch).mock.calls.every((call) => call.length === 2)).toBe(true);
  });

  it("a stale drawing carries a STALE banner and keeps its label", async () => {
    serve(stale);
    const host = await mount();
    const banner = host.querySelector('.pg-drawing [role="alert"]');
    expect(text(banner)).toContain("STALE");
    expect(text(banner)).toContain("The part changed after this drawing was made");
    expect(text(host.querySelector(".pg-drawing-head"))).toContain("Not for manufacture");
    expect(text(host.querySelector(".pg-drawing-why"))).toContain(
      "it is stale: the part changed after it was made",
    );
    const first = section(host, "Checks")?.querySelector("tbody tr");
    expect(first?.getAttribute("data-verdict")).toBe("stale");
    expect(text(first?.querySelector(".pg-verdict") ?? null)).toBe("!Stale");
    // The same drawing as made carries no such banner.
    serve(plate);
    act(() => {
      root?.unmount();
    });
    document.body.replaceChildren();
    expect((await mount()).querySelector('.pg-drawing [role="alert"]')).toBeNull();
  });

  it("a sheet the server refuses is not drawn at all, and its reason is shown in its place", async () => {
    serve(refusedSheet);
    const host = await mount();
    expect(host.querySelectorAll("img").length).toBe(0);
    const sheet = section(host, "Sheet");
    expect(text(sheet)).toContain("The drawing file is not shown");
    expect(text(sheet)).toContain("it holds the element script");
    expect(host.querySelectorAll("script").length).toBe(0);
    expect(asked).not.toContain(sheetRoute(BASE, "plate"));
    expect(text(host.querySelector(".pg-drawing-why"))).toContain("its drawing file is not served");
  });

  it("a release file the queue holds no approval for is said loudly to be that, and releases nothing", async () => {
    serve(signed);
    const host = await mount();
    const release = section(host, "Release");
    expect(text(release)).toContain("Not released: the release file does not match the queue");
    const alert = release?.querySelector('[role="alert"]');
    expect(text(alert ?? null)).toContain("The release file does not match the queue");
    expect(text(alert ?? null)).toContain("The drawing is not released.");
    expect(text(release)).not.toMatch(/Released by/);
    // What the file claims is shown as a claim, apart from what the queue holds: here nothing,
    // so the link opens the Queue and names no item the queue does not hold.
    expect(signed.release.state).toBe("mismatch");
    expect(text(release)).toContain("What the release file claims");
    expect(text(release)).toContain(signed.release.claimed_item);
    expect(text(release)).not.toContain("What the queue holds");
    expect(release?.querySelector("a")?.getAttribute("href")).toBe(
      "#/collaboration/approval-queue?run=0%2Frun-7",
    );
    expect(text(host.querySelector(".pg-drawing-head"))).toContain("Not for manufacture");
    expect(text(host.querySelector(".pg-drawing-head"))).not.toContain("Released");
    expect(text(host.querySelector(".pg-drawing-why"))).toContain("no person has released it");
  });

  it("a person's approve in the queue is shown as the release, with the queue's item and decision", async () => {
    // The route's answer over a run whose queue holds an approve of this drawing's release
    // item, with the release command's file beside the drawing.
    expect(released.release.state).toBe("released");
    serve(released);
    const host = await mount();
    const release = section(host, "Release");
    expect(text(release)).toContain("Released by a person's approval in the queue");
    expect(text(release)).toContain("an approve is bound to the item that binds this record.");
    expect(release?.querySelector('[role="alert"]')).toBeNull();
    expect(text(release)).toContain("What the queue holds");
    expect(text(release)).toContain(released.release.item);
    expect(text(release)).toContain("Approve");
    const link = release?.querySelector("a");
    expect(link?.getAttribute("href")).toBe(
      `#/collaboration/approval-queue?run=0%2Frun-7&item=${released.release.item}`,
    );
    expect(text(link ?? null)).toBe("Open the queue item");
    // Of the first record layout, it carries no tolerance: released, it keeps its label.
    expect(text(host.querySelector(".pg-drawing-head"))).toContain("Not for manufacture");
    const why = text(host.querySelector(".pg-drawing-why"));
    expect(why).toContain("it carries no tolerance, fit or datum");
    expect(why).not.toContain("no person has released it");
  });

  it("every standing of the queue's but released reads as not released, in its own words", async () => {
    const standings = [
      "no_item",
      "open",
      "rejected",
      "not_bound",
      "stale_item",
      "mismatch",
      "queue_unread",
    ];
    const said = standings.map((state) => releaseWords(state));
    expect(new Set(said).size).toBe(standings.length);
    for (const [i, state] of standings.entries()) {
      expect(said[i], state).toMatch(/^Not released: /);
      // Each has words of its own, not the word as written.
      expect(said[i], state).not.toBe(`Not released: ${state.replaceAll("_", " ")}`);
      expect(releaseWord(state), state).toBe("Not released");
    }
    expect(releaseWords("released")).not.toMatch(/Not released/);
    const answer = copy(released) as unknown as {
      release: { state: string; reason: string };
      not_for_manufacture: boolean;
      why_not_for_manufacture: string[];
    };
    answer.release = {
      ...answer.release,
      state: "rejected",
      reason: "the release item was rejected",
    };
    answer.why_not_for_manufacture = ["no person has released it"];
    serve(answer);
    const release = section(await mount(), "Release");
    expect(text(release)).toContain("Not released: a person rejected it in the queue");
    expect(text(release)).toContain("the release item was rejected.");
    expect(text(release)).not.toMatch(/Released by/);
  });

  it("the lines a later layout's checker adds are named in plain words", async () => {
    const answer = copy(plate) as unknown as {
      checks: { check: string; verdict: string; message: string }[];
    };
    const added = ["datum", "holes", "fits", "pmi"];
    answer.checks = [
      ...answer.checks,
      ...added.map((check) => ({ check, verdict: "passes", message: "as recorded" })),
    ];
    serve(answer);
    const host = await mount();
    const names = [...(section(host, "Checks")?.querySelectorAll("tbody th") ?? [])].map((th) =>
      text(th),
    );
    expect(names.slice(-4)).toEqual([
      "The datum is the one the part gives",
      "Every hole is placed and toleranced",
      "Every fit is the table's",
      "The exchange file carries what the record says",
    ]);
    // Words of their own: none is the line's name as written.
    for (const check of added) expect(CHECK_NAMES[check]?.toLowerCase(), check).not.toBe(check);
  });

  it("a later layout's drawing the server calls released drops the label and shows its added fields", async () => {
    serve(laterLayout());
    const host = await mount();
    const head = text(host.querySelector(".pg-drawing-head"));
    expect(head).toContain("Released");
    expect(head).not.toContain("Not for manufacture");
    expect(host.querySelector(".pg-drawing-why")).toBeNull();
    const later = section(host, "More in this drawing's record");
    expect(
      [...(later?.querySelectorAll("[data-record-field]") ?? [])].map((el) =>
        el.getAttribute("data-record-field"),
      ),
    ).toEqual(["datum", "holes", "fit_table", "pmi"]);
    expect(text(later)).toContain("Letter");
    expect(text(later)).toContain("H7");
    // Every figure of the added fields keeps its unit: the hole's diameter, its place from the
    // datum, its fit's deviations and its position tolerance.
    const hole = later?.querySelector('[data-record-field="holes"]');
    expect([...(hole?.querySelectorAll(".pg-quantity") ?? [])].map((q) => text(q))).toEqual([
      "3.2mm",
      "5mm",
      "5mm",
      "0dimensionless",
      "0dimensionless",
      "1dimensionless",
      "12µm",
      "0µm",
      "0.1mm",
    ]);
    // A field the record holds as nothing is said to be none, never left out.
    expect(text(later?.querySelector('[data-record-field="pmi"]') ?? null)).toBe(
      "Exchange file with manufacturing informationnone",
    );
    // The first layout shows no such section.
    expect(section(await remount(plate), "More in this drawing's record")).toBeNull();
  });

  it("an answer that does not say whether it is for manufacture shows nothing of the drawing", async () => {
    const answer = copy(signed) as Record<string, unknown>;
    delete answer.not_for_manufacture;
    serve(answer);
    const host = await mount();
    expect(host.querySelector(".pg-drawing")).toBeNull();
    expect(host.querySelectorAll("img").length).toBe(0);
    expect(text(host.querySelector('[role="alert"]'))).toContain(
      "This drawing could not be read. Nothing of it is shown.",
    );
  });

  it("a word the screen does not know is shown as written and never as a pass, current or released", async () => {
    const answer = copy(plate) as unknown as {
      checks: { verdict: string }[];
      stale: { state: string; reason: string | null };
      release: { state: string };
    };
    answer.checks = answer.checks.map((line, i) =>
      i === 0 ? { ...line, verdict: "skipped" } : line,
    );
    answer.stale = { ...answer.stale, state: "pending", reason: null };
    answer.release.state = "awaiting";
    serve(answer);
    const host = await mount();
    const first = section(host, "Checks")?.querySelector("tbody tr .pg-verdict");
    expect(text(first ?? null)).toBe("skipped");
    expect(first?.className).toContain("pg-verdict-unchecked");
    expect(first?.className).not.toContain("pg-verdict-pass");
    expect(text(host.querySelector(".pg-banner-queued"))).toContain("Not checked against the part");
    expect(text(section(host, "Release"))).toContain("Not released: awaiting");
  });

  it("markup in a record's text is drawn as text", async () => {
    const answer = copy(laterLayout(plate)) as unknown as {
      title_block: { field: string; value: string }[];
      record: Record<string, unknown>;
      checks: { message: string }[];
    };
    const hostile = '<img src=x onerror="window.pwned=1"><script>window.pwned=1</script>';
    answer.title_block = answer.title_block.map((f, i) => (i === 0 ? { ...f, value: hostile } : f));
    answer.checks = answer.checks.map((line, i) =>
      i === 0 ? { ...line, message: hostile } : line,
    );
    answer.record.datum = { letter: hostile };
    answer.record.holes = [];
    serve(answer);
    const host = await mount();
    expect(host.querySelectorAll("img").length).toBe(1);
    expect(host.querySelectorAll("script, [onerror]").length).toBe(0);
    expect(text(section(host, "Title block"))).toContain(hostile);
    expect(text(section(host, "More in this drawing's record"))).toContain(hostile);
    expect((window as unknown as { pwned?: number }).pwned).toBeUndefined();
  });

  it("a drawing the server refused, and a line the page cannot read, are rows of their own", async () => {
    serve(plate, {
      drawings: [
        { part: "bracket", state: "refused", reason: "the drawing's record is not JSON" },
        ...listing.drawings,
        { part: "Not A Part", state: "read" },
      ],
    });
    const host = await mount("run=0/run-7&part=plate");
    const rows = [...host.querySelectorAll(".pg-drawing-row")].map((row) => text(row));
    expect(rows[0]).toContain("Drawing of bracket");
    expect(rows[0]).toContain("could not be read: the drawing's record is not JSON");
    expect(rows[1]).toContain("Drawing of plate");
    expect(rows[2]).toContain("A drawing the page could not read");
    expect(
      host.querySelector('.pg-drawing-row a[aria-current="page"]')?.getAttribute("href"),
    ).toContain("part=plate");
  });

  it("a run with no drawings says so, and a refused list shows nothing in part", async () => {
    serve(plate, { folder: "drawings", drawings: [] });
    expect(text(await mount())).toContain("No drawings in this run");
    answers[`${BASE}/drawings`] = [
      422,
      { error: "a link in a run's drawings folder is not followed" },
    ];
    const host = await remount(plate, false);
    expect(host.querySelector(".pg-drawing")).toBeNull();
    expect(text(host.querySelector('[role="alert"]'))).toContain(
      "The run's drawings could not be read",
    );
  });
});

/** The screen mounted again over ``detail``. */
async function remount(detail: unknown, reset = true): Promise<HTMLElement> {
  act(() => {
    root?.unmount();
  });
  document.body.replaceChildren();
  if (reset) serve(detail);
  return mount();
}

describe("the screen's sources put no file of a run into the page as markup", () => {
  // A path, not a URL object: under a simulated DOM, URL is the DOM's own class.
  const HERE = dirname(fileURLToPath(import.meta.url));
  const sources = readdirSync(HERE)
    .filter((name) => /\.(ts|tsx)$/.test(name) && !/\.test\./.test(name))
    .map((name) => [name, readFileSync(join(HERE, name), "utf8")] as const);

  it("has sources to read", () => {
    expect(sources.map(([name]) => name).sort()).toEqual(["Drawings.tsx", "Later.tsx", "words.ts"]);
  });

  it("uses no raw markup, no object, frame or embed, and fetches nothing itself", () => {
    const refused =
      /dangerouslySetInnerHTML|innerHTML|outerHTML|insertAdjacentHTML|srcDoc|<object|<iframe|<embed|<svg|DOMParser|createObjectURL|fetch\(/;
    for (const [name, source] of sources) expect(refused.test(source), name).toBe(false);
  });

  it("draws exactly one image, whose source is the sheet route", () => {
    const whole = sources.map(([, source]) => source).join("\n");
    expect(whole.match(/<img\b/g)?.length).toBe(1);
    expect(whole).toMatch(/<img[^>]*\ssrc=\{sheetRoute\(base, drawing\.part\)\}/s);
  });
});
