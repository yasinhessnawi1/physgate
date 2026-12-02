// @vitest-environment happy-dom
/**
 * The download links of a run's build files, on the Drawings and Design files screens.
 *
 * Each screen is mounted over a stand-in ``fetch`` that answers the server's own answers in
 * ``api/served``. A file is saved by the sha256 the screen shows beside it, through a plain link
 * the browser follows: a link is drawn only where the server serves the file, the page fetches
 * nothing for it, and every link is reached by the keyboard and named for its file.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { allBuildFilesRoute, buildFileRoute, stepFileOf } from "../../api/buildFiles";
import bracket from "../../api/served/design-files-bracket.json";
import designListing from "../../api/served/design-files-listing.json";
import wiring from "../../api/served/design-files-wiring.json";
import refusedSheet from "../../api/served/drawing-plate-sheet-refused.json";
import plate from "../../api/served/drawing-plate.json";
import drawingsListing from "../../api/served/drawings-listing.json";
import DesignFiles from "../design-files/DesignFiles";
import Drawings from "../drawings/Drawings";
import { Download, DownloadAll, DownloadsFrom } from "./Download";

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
const STEP_SHA = "d".repeat(64);
const PICTURE_SHA = "e".repeat(64);
const WIRING = "sensor-wiring-cb9c76";
const BRACKET = "bracket-a93072";

let answers: Record<string, readonly [number, unknown]> = {};
let asked: string[] = [];
let root: Root | null = null;

beforeEach(() => {
  asked = [];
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

function common(): Record<string, readonly [number, unknown]> {
  return {
    "/api/runs": [200, RUNS],
    [`${BASE}/config`]: [200, CONFIG],
    [`${BASE}/status`]: [200, GOING],
  };
}

async function mount(screen: "drawings" | "design", search: string): Promise<HTMLElement> {
  const host = document.createElement("main");
  document.body.append(host);
  root = createRoot(host);
  const query = new URLSearchParams(search);
  act(() => {
    root?.render(
      screen === "drawings" ? (
        <Drawings setHeader={() => undefined} query={query} />
      ) : (
        <DesignFiles setHeader={() => undefined} query={query} />
      ),
    );
  });
  for (let i = 0; i < 8; i += 1)
    await act(async () => {
      await Promise.resolve();
    });
  return host;
}

/** Every download link on the page: its accessible name, its address, and that it saves. */
function links(host: Element): { name: string; href: string; saves: boolean }[] {
  return [...host.querySelectorAll("a[data-download]")].map((a) => ({
    name: a.getAttribute("aria-label") ?? a.textContent.trim(),
    href: a.getAttribute("href") ?? "",
    saves: a.hasAttribute("download"),
  }));
}

/** The drawing as made, with a STEP file named as a record of layout 2 names one. */
function withStep(): unknown {
  const answer = structuredClone(plate) as { record: Record<string, unknown> };
  answer.record.pmi = {
    file: { file: "plate.pmi.step", sha256: STEP_SHA, size: { value: 100, unit: "byte" } },
    file_schema: "AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF",
    entities: [],
  };
  return answer;
}

describe("the Drawings screen saves a drawing's files", () => {
  it("offers the sheet, the record, the STEP file and all build files, and fetches none", async () => {
    answers = {
      ...common(),
      [`${BASE}/drawings`]: [200, drawingsListing],
      [`${BASE}/drawings/plate`]: [200, withStep()],
    };
    const host = await mount("drawings", "run=0/run-7");
    expect(links(host)).toEqual([
      { name: "Download all build files", href: `${BASE}/build-files/all`, saves: true },
      {
        name: "Download plate.svg",
        href: `${BASE}/build-files/${plate.sheet.sha256}`,
        saves: true,
      },
      {
        name: "Download drawings/plate/plate.drawing.json",
        href: `${BASE}/build-files/${plate.record_sha256}`,
        saves: true,
      },
      { name: "Download plate.pmi.step", href: `${BASE}/build-files/${STEP_SHA}`, saves: true },
    ]);
    expect(host.querySelector("[data-step-file]")?.textContent).toContain("STEP file (AP242)");
    expect(asked.filter((route) => route.includes("/build-files/"))).toEqual([]);
  });

  it("offers no sheet the server refuses to serve", async () => {
    answers = {
      ...common(),
      [`${BASE}/drawings`]: [200, drawingsListing],
      [`${BASE}/drawings/plate`]: [200, refusedSheet],
    };
    const host = await mount("drawings", "run=0/run-7");
    const names = links(host).map((link) => link.name);
    expect(names).not.toContain("Download plate.svg");
    expect(names).toContain("Download drawings/plate/plate.drawing.json");
  });
});

describe("the Drawings screen lists the run's assembly manual", () => {
  const MD = "a".repeat(64);
  const RECORD = "b".repeat(64);

  it("names its document and its inputs' record, each with its download", async () => {
    answers = {
      ...common(),
      [`${BASE}/drawings`]: [200, drawingsListing],
      [`${BASE}/drawings/plate`]: [200, plate],
      [`${BASE}/build-files`]: [
        200,
        {
          files: [
            { file: "drawings/plate/plate.svg", sha256: plate.sheet.sha256, kind: "drawing" },
            { file: "manual/manual.md", sha256: MD, kind: "manual" },
            { file: "manual/manual.inputs.json", sha256: RECORD, kind: "manual" },
          ],
        },
      ],
    };
    const host = await mount("drawings", "run=0/run-7");
    const manual = host.querySelector('section[aria-label="Assembly manual"]');
    expect(manual).not.toBeNull();
    expect(manual === null ? [] : links(manual)).toEqual([
      { name: "Download manual/manual.md", href: `${BASE}/build-files/${MD}`, saves: true },
      {
        name: "Download manual/manual.inputs.json",
        href: `${BASE}/build-files/${RECORD}`,
        saves: true,
      },
    ]);
  });

  it("says a run has none, and shows no link for it", async () => {
    answers = {
      ...common(),
      [`${BASE}/drawings`]: [200, drawingsListing],
      [`${BASE}/drawings/plate`]: [200, plate],
      [`${BASE}/build-files`]: [200, { files: [] }],
    };
    const host = await mount("drawings", "run=0/run-7");
    const manual = host.querySelector('section[aria-label="Assembly manual"]');
    expect(manual?.textContent).toContain("No assembly manual is in this run's folder.");
    expect(manual?.querySelector("a")).toBeNull();
  });
});

describe("the Design files screen saves a module's files", () => {
  it("offers every listed file with its bytes, the schematic's picture and all build files", async () => {
    const served = structuredClone(wiring) as {
      circuits: { image: Record<string, unknown> }[];
      files: { file: string; sha256: string | null }[];
    };
    const [circuit] = served.circuits;
    if (circuit === undefined) throw new Error("the served module has no schematic");
    circuit.image = {
      ...circuit.image,
      state: "served",
      sha256: PICTURE_SHA,
      kicad_version: "10.0.8",
      commit: "c".repeat(40),
    };
    answers = {
      ...common(),
      [`${BASE}/design-files`]: [200, designListing],
      [`${BASE}/design-files/${WIRING}`]: [200, served],
    };
    const host = await mount("design", `run=0/run-7&module=${WIRING}`);
    const shown = links(host);
    expect(shown[0]).toEqual({
      name: "Download all build files",
      href: `${BASE}/build-files/all`,
      saves: true,
    });
    const wanted = served.files.filter((row) => row.sha256 !== null);
    expect(wanted.length).toBeGreaterThan(2);
    for (const row of wanted)
      expect(shown).toContainEqual({
        name: `Download ${row.file}`,
        href: `${BASE}/build-files/${String(row.sha256)}`,
        saves: true,
      });
    expect(shown).toContainEqual({
      name: `Download ${String(circuit.image.file)}`,
      href: `${BASE}/build-files/${PICTURE_SHA}`,
      saves: true,
    });
    expect(shown.every((link) => link.saves)).toBe(true);
    expect(asked.filter((route) => route.includes("/build-files/"))).toEqual([]);
  });

  it("offers a part's result record", async () => {
    answers = {
      ...common(),
      [`${BASE}/design-files`]: [200, designListing],
      [`${BASE}/design-files/${BRACKET}`]: [200, bracket],
    };
    const host = await mount("design", `run=0/run-7&module=${BRACKET}`);
    const [part] = bracket.parts;
    if (part === undefined) throw new Error("the served module has no part");
    expect(links(host)).toContainEqual({
      name: `Download ${part.record_file}`,
      href: `${BASE}/build-files/${part.record_sha256}`,
      saves: true,
    });
  });
});

describe("a download link", () => {
  it("is a plain link the keyboard reaches, with a download icon and its label", () => {
    const host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
    act(() => {
      root?.render(
        <DownloadsFrom base={BASE}>
          <Download sha256={"a".repeat(64)} file="exports/x.csv" />
          <DownloadAll base={BASE} />
        </DownloadsFrom>,
      );
    });
    const [one, all] = [...host.querySelectorAll("a")];
    if (one === undefined || all === undefined) throw new Error("two links are drawn");
    for (const link of [one, all]) {
      expect(link.tabIndex).toBe(0);
      link.focus();
      expect(document.activeElement).toBe(link);
      expect(link.querySelector('[data-icon="download"]')).not.toBeNull();
    }
    expect(one.textContent.trim()).toBe("Download");
    expect(one.getAttribute("aria-label")).toBe("Download exports/x.csv");
    expect(all.textContent.trim()).toBe("Download all build files");
  });

  it("is not drawn without a run, or for anything but a sha256 the server takes", () => {
    expect(renderToStaticMarkup(<Download sha256={"a".repeat(64)} file="x" />)).toBe("");
    for (const bad of ["A".repeat(64), "a".repeat(63), "../run.json", `${"a".repeat(64)}/x`])
      expect(
        renderToStaticMarkup(
          <DownloadsFrom base={BASE}>
            <Download sha256={bad} file="x" />
          </DownloadsFrom>,
        ),
      ).toBe("");
    expect(buildFileRoute(BASE, "../x")).toBeNull();
    expect(allBuildFilesRoute(BASE)).toBe(`${BASE}/build-files/all`);
  });

  it("finds the STEP file a record names only where it is named with a sha256", () => {
    const file = { file: "p.pmi.step", sha256: "b".repeat(64) };
    expect(stepFileOf([["pmi", { file }]])).toEqual(file);
    expect(stepFileOf([["pmi", null]])).toBeNull();
    expect(stepFileOf([])).toBeNull();
    expect(stepFileOf([["pmi", { file: { file: "p.step", sha256: "nope" } }]])).toBeNull();
    expect(stepFileOf([["other", { file }]])).toBeNull();
  });
});
