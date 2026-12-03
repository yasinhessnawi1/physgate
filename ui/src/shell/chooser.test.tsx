// @vitest-environment happy-dom
/**
 * The run is chosen once, at the top of the navigation: a button naming the chosen run with its
 * status as a colour, an icon and a word, and a list of every run a person can search and walk
 * with the keyboard. Choosing keeps the screen and names the run in the address, so a deep link
 * still opens the run it names.
 */
import { act, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { RunListing } from "../api/records";
import { RunChooser } from "../screens/registry";
import {
  type ChooserRun,
  chooseHref,
  chooserRuns,
  chosenKey,
  matching,
  PHASE_LOOK,
  RunChooserView,
} from "./RunChooser";
import { parseHash } from "./route";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const listing = (name: string, error: string | null = null): RunListing => ({
  root: 0,
  name,
  runId: name,
  manifestId: "m",
  gateMode: "on",
  osLayer: null,
  error,
  started: "2026-12-01T12:26:42Z",
});

const RUNS: readonly ChooserRun[] = chooserRuns(
  [listing("show-1b"), listing("bench-4"), listing("broken", "its configuration is not JSON")],
  new Map([
    ["0/show-1b", { label: "Run show-1b · 1 Dec, 13:26", detail: "1 Dec 12:26 UTC · run show-1b" }],
    ["0/bench-4", { label: "Run bench-4 · 3 Nov, 18:17", detail: "3 Nov 17:17 UTC · run bench-4" }],
  ]),
  new Map([
    ["0/show-1b", "done"],
    ["0/bench-4", "halted"],
  ]),
);

let root: Root | null = null;

afterEach(() => {
  act(() => {
    root?.unmount();
  });
  root = null;
  document.body.replaceChildren();
});

function mount(chosen: string[] = []): HTMLElement {
  function Harness() {
    const [open, setOpen] = useState(false);
    const [key, setKey] = useState<string | null>("0/show-1b");
    return (
      <RunChooserView
        runs={RUNS}
        chosen={key}
        open={open}
        onOpen={setOpen}
        onChoose={(k) => {
          chosen.push(k);
          setKey(k);
        }}
      />
    );
  }
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  act(() => {
    root?.render(<Harness />);
  });
  return host;
}

function key(target: Element | null, k: string) {
  act(() => {
    target?.dispatchEvent(
      new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }),
    );
  });
}

function type(field: HTMLInputElement, text: string) {
  act(() => {
    const descriptor = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value");
    descriptor?.set?.call(field, text);
    field.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

const button = (host: HTMLElement) =>
  host.querySelector<HTMLButtonElement>('button[aria-haspopup="listbox"]');
const field = (host: HTMLElement) => host.querySelector<HTMLInputElement>('[role="combobox"]');
const options = (host: HTMLElement) => [...host.querySelectorAll('[role="option"]')];

describe("the chosen run, at the top of the navigation", () => {
  it("names the run with its status as a colour, an icon and a word", () => {
    const host = mount();
    const shown = button(host);
    expect(shown?.textContent).toContain("Run show-1b · 1 Dec, 13:26");
    expect(shown?.querySelector(".pg-dot-pass")?.getAttribute("title")).toBe("Ended");
    expect(shown?.querySelector('[data-icon="check"]')).not.toBeNull();
    expect(shown?.getAttribute("aria-expanded")).toBe("false");
  });

  it("is the run the address names, else the first the server reads", () => {
    expect(chosenKey(RUNS, "0/bench-4")).toBe("0/bench-4");
    expect(chosenKey(RUNS, null)).toBe("0/show-1b");
    expect(chosenKey(RUNS, "0/broken")).toBe("0/show-1b");
    expect(chosenKey([], null)).toBeNull();
  });

  it("gives every phase a colour and an icon, a halt red and an ended run green", () => {
    expect(PHASE_LOOK.halted.tone).toBe("fail");
    expect(PHASE_LOOK.done.tone).toBe("pass");
    expect(PHASE_LOOK["waiting-person"].tone).toBe("warn");
    expect(PHASE_LOOK.going.tone).toBe("live");
  });
});

describe("the list of runs", () => {
  it("opens from the button with the search field focused, every run listed", () => {
    const host = mount();
    act(() => {
      button(host)?.click();
    });
    expect(button(host)?.getAttribute("aria-expanded")).toBe("true");
    expect(document.activeElement).toBe(field(host));
    expect(options(host)).toHaveLength(3);
    expect(options(host)[0]?.getAttribute("aria-selected")).toBe("true");
    expect(options(host)[1]?.querySelector(".pg-dot-fail")).not.toBeNull();
    expect(options(host)[2]?.textContent).toContain("Could not be read");
  });

  it("narrows to the runs that hold every word searched, in any case", () => {
    expect(matching(RUNS, "BENCH").map((r) => r.key)).toEqual(["0/bench-4"]);
    expect(matching(RUNS, "run nov").map((r) => r.key)).toEqual(["0/bench-4"]);
    expect(matching(RUNS, "")).toHaveLength(3);
    const host = mount();
    act(() => {
      button(host)?.click();
    });
    const search = field(host);
    if (search === null) throw new Error("no search field");
    type(search, "bench");
    expect(options(host).map((o) => o.textContent)).toEqual([
      expect.stringContaining("Run bench-4"),
    ]);
  });

  it("Down and Enter choose the next run, and the list closes back onto the button", () => {
    const chosen: string[] = [];
    const host = mount(chosen);
    act(() => {
      button(host)?.click();
    });
    key(field(host), "ArrowDown");
    expect(field(host)?.getAttribute("aria-activedescendant")).toBe(options(host)[1]?.id);
    key(field(host), "Enter");
    expect(chosen).toEqual(["0/bench-4"]);
    expect(button(host)?.getAttribute("aria-expanded")).toBe("false");
    expect(document.activeElement).toBe(button(host));
  });

  it("Up wraps to the last run, and a run that cannot be read is never chosen", () => {
    const chosen: string[] = [];
    const host = mount(chosen);
    act(() => {
      button(host)?.click();
    });
    key(field(host), "ArrowUp");
    key(field(host), "Enter");
    expect(chosen).toEqual([]);
  });

  it("Escape closes it without choosing", () => {
    const chosen: string[] = [];
    const host = mount(chosen);
    act(() => {
      button(host)?.click();
    });
    key(field(host), "Escape");
    expect(chosen).toEqual([]);
    expect(host.querySelector(".pg-chooser-pop")?.hasAttribute("hidden")).toBe(true);
  });

  it("a click on a run chooses it", () => {
    const chosen: string[] = [];
    const host = mount(chosen);
    act(() => {
      button(host)?.click();
    });
    act(() => {
      (options(host)[1] as HTMLElement).click();
    });
    expect(chosen).toEqual(["0/bench-4"]);
  });
});

describe("choosing keeps the screen and names the run in the address", () => {
  it("sets the run on the screen shown, and a deep link to it reads the same run back", () => {
    const route = parseHash("#/orchestration/gate-checks?run=0/show-1b&filter=failed");
    const href = chooseHref(route, "0/bench-4");
    expect(href).toBe("#/orchestration/gate-checks?run=0%2Fbench-4");
    expect(parseHash(href).query.get("run")).toBe("0/bench-4");
  });

  it("keeps Home at its own address", () => {
    expect(chooseHref(parseHash(""), "0/bench-4")).toBe("#/home?run=0%2Fbench-4");
  });
});

describe("a screen that chooses its own run names it in the chooser", () => {
  const served = {
    runs: ["show-1b", "bench-4"].map((name) => ({
      root: 0,
      name,
      run_id: name,
      manifest_id: "m",
      gate_mode: "on",
      os_layer: null,
      started: "2026-12-01T12:26:42Z",
    })),
  };

  async function chooser(shown: string | null): Promise<HTMLElement> {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        Promise.resolve(
          url === "/api/runs"
            ? new Response(JSON.stringify(served), { status: 200 })
            : new Response(JSON.stringify({ error: "not in this test" }), { status: 503 }),
        ),
      ),
    );
    const host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
    // The address names no run: the screen chose the second one itself.
    const route = parseHash("#/orchestration/design-files");
    await act(async () => {
      root?.render(<RunChooser route={route} active remembered={null} shown={shown} />);
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    return host;
  }

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("names the run the screen shows, not 'Choose a run'", async () => {
    const host = await chooser("0/bench-4");
    const button = host.querySelector(".pg-chooser-button");
    expect(button?.textContent).toContain("bench-4");
    expect(button?.textContent).not.toContain("Choose a run");
  });

  it("with no run shown and several to read, still asks for a choice", async () => {
    const host = await chooser(null);
    expect(host.querySelector(".pg-chooser-button")?.textContent).toContain("Choose a run");
  });
});
