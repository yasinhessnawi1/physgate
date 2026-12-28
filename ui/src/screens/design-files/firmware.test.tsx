// @vitest-environment happy-dom
/**
 * The Design files screen over a firmware module, as the server's design-files route answers it.
 *
 * ``api/served/design-files-firmware.json`` is the module route's own answer for a firmware
 * module planted in a run the real loop made, with a rebuilt image and its record beside it, the
 * run's names and merge commit made neutral. Its simulation record words one criterion met, one
 * not met, one with a value that is neither, and one result longer than the server sends. The
 * other states of the image are that answer with its ``image`` as the server words each.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { moduleDetail, modulesListing } from "../../api/designFiles";
import served from "../../api/served/design-files-firmware.json";
import DesignFiles from "./DesignFiles";
import { imageWords, metWords } from "./words";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const BASE = "/api/runs/0/run-7";
const FIRMWARE = "firmware-4e1a20";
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
    models: { roles: { firmware: "model-x" }, decomposition: "model-x" },
    os_layer: null,
  },
};
const GOING = {
  next_step: { kind: "session", subtask_id: "s1" },
  halted: null,
  owed_halt: null,
  completion: { owner: false, modules: [] },
};
const LISTING = {
  folder: "worktrees/_integration",
  modules: [
    {
      changed: 0,
      circuits: [],
      folder: "worktrees/_integration/modules/firmware",
      merge: { attempt: 1, commit: "0123456789abcdef0123456789abcdef01234567" },
      module_dir: "modules/firmware",
      name: "firmware",
      parts: [],
      reason: null,
      role: "firmware",
      state: "read",
      subtask: FIRMWARE,
      firmware: { files: 15, image: "served" },
    },
  ],
};

interface ServedImage {
  state: string;
  said: string;
  reason: string | null;
  simulated: string | null;
  elf: { file: string; sha256: string } | null;
  hex: { file: string; sha256: string } | null;
}
interface Served {
  files: { file: string; state: string; reason: string | null }[];
  firmware: {
    image: ServedImage;
    simulations: { criteria: { name: string; met: unknown }[] }[];
  };
}

const copy = <T,>(value: T): T => structuredClone(value);
const SERVED = served as unknown as Served;
const IMAGE = SERVED.firmware.image;

/** The served answer with its image as the server words ``changes``. */
function withImage(changes: Partial<ServedImage>): Served {
  const answer = copy(SERVED);
  answer.firmware.image = { ...answer.firmware.image, ...changes };
  return answer;
}

let answer: unknown = served;
let root: Root | null = null;

beforeEach(() => {
  answer = served;
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string) => {
      const answers: Record<string, unknown> = {
        "/api/runs": RUNS,
        [`${BASE}/config`]: CONFIG,
        [`${BASE}/status`]: GOING,
        [`${BASE}/design-files`]: LISTING,
        [`${BASE}/design-files/${FIRMWARE}`]: answer,
      };
      const body = answers[input];
      return Promise.resolve(
        new Response(JSON.stringify(body ?? { error: "no such route" }), {
          status: body === undefined ? 404 : 200,
        }),
      );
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

async function mount(): Promise<HTMLElement> {
  const host = document.createElement("main");
  document.body.append(host);
  root = createRoot(host);
  act(() => {
    root?.render(
      <DesignFiles
        setHeader={() => undefined}
        query={new URLSearchParams(`run=0/run-7&module=${FIRMWARE}`)}
      />,
    );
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
const downloads = (el: Element | null): string[] =>
  [...(el?.querySelectorAll("a[download]") ?? [])].map((a) => a.getAttribute("href") ?? "");

describe("a firmware module's answer is read as the server sends it", () => {
  it("reads the note, the criteria as recorded and the served image", () => {
    const read = moduleDetail(served);
    const firmware = read.firmware;
    if (firmware === null) throw new Error("the firmware module carries no firmware");
    expect(firmware.note).toContain("no harness check is made on them");
    const [simulation] = firmware.simulations;
    expect(simulation?.criteria.map((one) => [one.name, one.met, one.worded])).toEqual([
      ["3_update_rate", true, "true"],
      ["7_pwm_frequency", false, "false"],
      ["13_tilt_stop_latency", null, '"not evaluable"'],
    ]);
    expect(simulation?.criteria[0]?.resultCut).toBe(true);
    expect(firmware.image.state).toBe("served");
    expect(firmware.image.elf?.sha256).toBe(IMAGE.elf?.sha256);
    expect(firmware.image.hex?.sha256).toBe(IMAGE.hex?.sha256);
  });

  it("a module of another role carries no firmware, and the listing line its count", () => {
    const other = copy(SERVED) as unknown as Record<string, unknown>;
    other.firmware = null;
    expect(moduleDetail(other).firmware).toBeNull();
    const [line] = modulesListing(LISTING);
    expect(line?.kind === "read" ? line.firmware : undefined).toEqual({
      files: 15,
      image: "served",
    });
  });

  it("refuses a criterion whose met is neither a yes, a no nor nothing", () => {
    const wrong = copy(SERVED);
    const criterion = wrong.firmware.simulations[0]?.criteria[0];
    if (criterion === undefined) throw new Error("no criterion");
    criterion.met = "yes";
    expect(() => moduleDetail(wrong)).toThrow();
  });

  it("refuses an image that offers a file its state does not serve, or serves without one", () => {
    expect(() => moduleDetail(withImage({ state: "refused" }))).toThrow();
    expect(() => moduleDetail(withImage({ hex: null }))).toThrow();
  });

  it("says a criterion and an image in the screen's words, an unknown word as written", () => {
    expect(metWords(true, "true")).toBe("Met");
    expect(metWords(false, "false")).toBe("Not met");
    expect(metWords(null, '"not evaluable"')).toBe('As worded: "not evaluable"');
    expect(imageWords("same")).toBe("Rebuilt, the same bytes as the simulated image");
    expect(imageWords("differs")).toBe("Rebuilt, differs from the simulated image");
    expect(imageWords("none")).toContain("no simulation record of the module names one image");
    expect(imageWords("later_word")).toBe("Later word");
  });
});

describe("the Design files screen over a firmware module", () => {
  it("names the module in the list with its count of files", async () => {
    const host = await mount();
    const list = host.querySelector('nav[aria-label="Modules with design files"]');
    expect(text(list)).toContain("Module firmware");
    expect(text(list)).toContain("Firmware, 15 files");
  });

  it("says no harness check is made on the files, and lists each with its download", async () => {
    const host = await mount();
    expect(text(host.querySelector("[data-firmware-note]"))).toContain(
      "no harness check is made on them",
    );
    const files = section(host, "Every file of this module's design");
    for (const file of ["platformio.ini", "src/main.cpp", "src/drivers/motor.cpp", "README.md"])
      expect(files?.querySelector(`[data-file="${file}"] a[download]`)).not.toBeNull();
  });

  it("shows each criterion as the record words it, and says a cut result is cut", async () => {
    const host = await mount();
    const panel = section(host, "Simulation record avrsim_results.json");
    const met = (name: string) =>
      text(panel?.querySelector(`[data-criterion="${name}"] [data-met]`) ?? null);
    expect(met("3_update_rate")).toBe("Met");
    expect(met("7_pwm_frequency")).toBe("Not met");
    expect(met("13_tilt_stop_latency")).toBe('As worded: "not evaluable"');
    expect(text(panel?.querySelector('[data-criterion="7_pwm_frequency"]') ?? null)).toContain(
      "PB5 19000.00 Hz",
    );
    expect(panel?.querySelectorAll("[data-result-cut]").length).toBe(1);
    expect(text(panel?.querySelector('[data-criterion="3_update_rate"]') ?? null)).toContain(
      "this is its start",
    );
    // Nothing is counted or judged: no verdict anywhere.
    expect(host.querySelectorAll(".pg-verdict").length).toBe(0);
    expect(text(panel)).toContain("simulated on the target's instruction set");
  });

  it("an image that is the simulated one says so, with its ELF and HEX to download", async () => {
    const host = await mount();
    const panel = section(host, "Firmware image");
    expect(text(panel?.querySelector('[data-firmware-image="served"]') ?? null)).toBe(
      "Rebuilt, the same bytes as the simulated image",
    );
    expect(downloads(panel)).toEqual([
      `${BASE}/build-files/${IMAGE.elf?.sha256 ?? ""}`,
      `${BASE}/build-files/${IMAGE.hex?.sha256 ?? ""}`,
    ]);
    expect(text(panel)).toContain("avr-gcc (GCC) 7.3.0");
  });

  it("a rebuilt image that differs says so and still offers only the rebuilt files", async () => {
    answer = withImage({ simulated: "differs", said: "rebuilt, differs from the simulated image" });
    const host = await mount();
    const panel = section(host, "Firmware image");
    const line = panel?.querySelector('[data-firmware-image="served"]') ?? null;
    expect(text(line)).toBe("Rebuilt, differs from the simulated image");
    expect(line?.getAttribute("data-simulated")).toBe("differs");
    expect(text(panel)).not.toContain("the same bytes as the simulated image");
    expect(downloads(panel).length).toBe(2);
  });

  it("with no record says no image was built and offers no image", async () => {
    answer = withImage({ state: "none", said: "no image was built", elf: null, hex: null });
    const host = await mount();
    const panel = section(host, "Firmware image");
    expect(text(panel?.querySelector('[data-firmware-image="none"]') ?? null)).toContain(
      "No image was built",
    );
    expect(downloads(panel)).toEqual([]);
  });

  it("an image the server does not serve shows its reason and offers nothing", async () => {
    for (const [state, title] of [
      ["changed", "Changed since recorded: the firmware image is not served"],
      ["refused", "The firmware image is not served"],
    ] as const) {
      answer = withImage({
        state,
        reason: "the ELF's bytes are not the ones",
        elf: null,
        hex: null,
      });
      const host = await mount();
      const panel = section(host, "Firmware image");
      expect(text(panel)).toContain(title);
      expect(text(panel)).toContain("the ELF's bytes are not the ones");
      expect(downloads(panel)).toEqual([]);
      act(() => {
        root?.unmount();
      });
      root = null;
      document.body.replaceChildren();
    }
  });

  it("says which files are listed, and that the build's input is every committed file", async () => {
    const host = await mount();
    const scope = text(host.querySelector("[data-firmware-scope]"));
    expect(scope).toContain("the files platformio.ini names");
    expect(scope).toContain("builds every file the merge committed");
  });

  it("marks a file the merge commit does not hold, in red, with its reason", async () => {
    const changed = copy(SERVED);
    const row = changed.files.find((one) => one.file === "src/main.cpp");
    if (row === undefined) throw new Error("no row");
    row.state = "not_in_merge_commit";
    row.reason = "not in the merge commit: the image was built without it";
    answer = changed;
    const host = await mount();
    const line = host.querySelector('tr[data-file="src/main.cpp"]');
    expect(text(line)).toContain("Not in the merge commit");
    expect(line?.querySelector('[data-warning="yes"]')).not.toBeNull();
  });

  it("draws a criterion the record left with no name, and two of one name, each on its row", async () => {
    const changed = copy(SERVED);
    const [simulation] = changed.firmware.simulations;
    const [first] = simulation?.criteria ?? [];
    if (simulation === undefined || first === undefined) throw new Error("no criterion");
    simulation.criteria = [
      { ...first, name: "" },
      { ...first, name: "twice" },
      { ...first, name: "twice" },
    ];
    answer = changed;
    const host = await mount();
    const panel = section(host, "Simulation record avrsim_results.json");
    const names = [...(panel?.querySelectorAll("tbody th") ?? [])].map((th) => text(th));
    expect(names).toEqual(["(no name)", "twice", "twice"]);
  });

  it("with no record read, says what is read as one, and not that the module holds none", async () => {
    const none = copy(SERVED);
    none.firmware.simulations = [];
    answer = none;
    const host = await mount();
    expect(text(host)).toContain("No file here was read as a simulation record");
    expect(text(host)).toContain("elf_sha256");
    expect(text(host)).not.toContain("The module holds no simulation record");
  });
});
