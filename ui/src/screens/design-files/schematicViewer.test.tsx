// @vitest-environment happy-dom
/**
 * The schematic drawn to explore: the picture first and whenever the drawing cannot be made, the
 * drawing once it is, and a clicked part's reference, value and fields as text.
 *
 * KiCanvas itself draws on a canvas, which this test's document cannot; the viewer is stood in
 * for by the elements it makes, built here the way the bundled viewer builds them (its element
 * in a shadow root, marked ``loaded`` when drawn, carrying a viewer that announces a click), so
 * the component is held to the viewer's own signals. The browser tests draw a real file.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  canDraw,
  type Loader,
  partOf,
  type Reader,
  SchematicViewer,
  schematicSourceRoute,
  VIEWER_COPY,
} from "./SchematicViewer";

const SOURCE = "/api/runs/0/run-a/design-files/electrical-1/schematic/source";
const TEXT = '(kicad_sch (version 20250114) (generator "eeschema"))\n';
const PICTURE = <p data-testid="picture">KiCad's picture</p>;

/** A symbol as the viewer hands one over on a click: its library symbol and named fields. */
function symbol(fields: Record<string, string>, library = "Device:C") {
  return {
    lib_id: library,
    properties: new Map(Object.entries(fields).map(([name, text]) => [name, { name, text }])),
  };
}

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  vi.useFakeTimers();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => {
    root.unmount();
  });
  container.remove();
  vi.useRealTimers();
});

interface Mounted {
  readonly load: ReturnType<typeof vi.fn<Loader>>;
  readonly read: ReturnType<typeof vi.fn<Reader>>;
}

async function mount({
  drawable = true,
  pictureServed = true,
  load = vi.fn<Loader>(() => Promise.resolve({})),
  read = vi.fn<Reader>(() => Promise.resolve(TEXT)),
}: {
  drawable?: boolean;
  pictureServed?: boolean;
  load?: ReturnType<typeof vi.fn<Loader>>;
  read?: ReturnType<typeof vi.fn<Reader>>;
} = {}): Promise<Mounted> {
  await act(async () => {
    root.render(
      <SchematicViewer
        name="sensor_wiring"
        source={SOURCE}
        picture={PICTURE}
        pictureServed={pictureServed}
        load={load}
        read={read}
        drawable={() => drawable}
        readyWithinMs={5_000}
      />,
    );
    await vi.advanceTimersByTimeAsync(0);
  });
  return { load, read };
}

function viewerBox(): HTMLElement {
  const found = container.querySelector<HTMLElement>(".pg-schematic-viewer");
  if (found === null) throw new Error("no viewer");
  return found;
}

function embed(): HTMLElement | null {
  return container.querySelector<HTMLElement>("kicanvas-embed");
}

/** Make the elements the bundled viewer makes once it has drawn the file, and say it is drawn. */
function drawn(): EventTarget {
  const made = embed();
  if (made === null) throw new Error("no drawing element");
  const app = document.createElement("kc-schematic-app");
  made.attachShadow({ mode: "open" }).append(app);
  const element = document.createElement("kc-schematic-viewer");
  const viewer = new EventTarget();
  Object.assign(element, { viewer });
  app.attachShadow({ mode: "open" }).append(element);
  made.setAttribute("loaded", "");
  element.setAttribute("loaded", "");
  return viewer;
}

async function pass(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

describe("the picture is the fallback and the first thing shown", () => {
  it("is all that is shown where the browser cannot draw, and nothing is loaded or read", async () => {
    const { load, read } = await mount({ drawable: false });
    expect(viewerBox().dataset.viewer).toBe("picture");
    expect(container.querySelector('[data-testid="picture"]')).not.toBeNull();
    expect(container.textContent).not.toContain(VIEWER_COPY.caption);
    expect(viewerBox().getAttribute("aria-busy")).toBeNull();
    expect(load).not.toHaveBeenCalled();
    expect(read).not.toHaveBeenCalled();
  });

  it("stays shown, outside any disclosure, while the drawing is made", async () => {
    await mount();
    expect(viewerBox().dataset.viewer).toBe("waiting");
    expect(viewerBox().getAttribute("aria-busy")).toBe("true");
    const picture = container.querySelector('[data-testid="picture"]');
    expect(picture).not.toBeNull();
    expect(picture?.closest("details")).toBeNull();
  });

  it.each([
    ["the viewer does not load", { load: vi.fn<Loader>(() => Promise.reject(new Error("no"))) }],
    [
      "the server refuses the file",
      { read: vi.fn<Reader>(() => Promise.reject(new Error("the server answered 422"))) },
    ],
  ])("is kept when %s, and the drawing's element is gone", async (_, given) => {
    await mount(given);
    expect(viewerBox().dataset.viewer).toBe("picture");
    expect(container.querySelector('[data-testid="picture"]')?.closest("details")).toBeNull();
    expect(embed()).toBeNull();
    expect(container.textContent).not.toContain(VIEWER_COPY.caption);
  });

  it("says in a plain sentence why the drawing is not shown, in the server's own words", async () => {
    const reason =
      "the schematic is not served: it would take the page too long to draw: 2618935 items to draw, where at most 100000 are drawn";
    await mount({ read: vi.fn<Reader>(() => Promise.reject(new Error(reason))) });
    const said = container.querySelector("[data-not-drawn]");
    expect(said?.textContent).toBe(`${VIEWER_COPY.notDrawn} ${reason}.`);
    expect(container.querySelector('[data-testid="picture"]')).not.toBeNull();
  });

  it("says nothing of the kind while the drawing is made, or where it is drawn", async () => {
    await mount();
    expect(container.querySelector("[data-not-drawn]")).toBeNull();
    drawn();
    await pass(200);
    expect(container.querySelector("[data-not-drawn]")).toBeNull();
  });

  it("is kept when the drawing is not ready in time", async () => {
    await mount();
    expect(embed()).not.toBeNull();
    await pass(5_000);
    expect(viewerBox().dataset.viewer).toBe("picture");
    expect(embed()).toBeNull();
    expect(viewerBox().getAttribute("aria-busy")).toBeNull();
  });
});

describe("the drawing", () => {
  it("is handed the module's file as text from its route, and asks the server for nothing itself", async () => {
    const { read } = await mount();
    expect(read).toHaveBeenCalledTimes(1);
    expect(read.mock.calls[0]?.[0]).toBe(SOURCE);
    const made = embed();
    expect(made?.getAttribute("controls")).toBe("basic");
    // No download, no fullscreen, and no overlay over the drawing to click through first.
    expect(made?.getAttribute("controlslist")).toBe("nodownload nofullscreen nooverlay");
    expect(made?.getAttribute("src")).toBeNull();
    const file = made?.querySelector("kicanvas-source");
    expect(file?.getAttribute("name")).toBe("sensor_wiring.kicad_sch");
    expect(file?.getAttribute("src")).toBeNull();
    expect(file?.textContent).toBe(TEXT);
  });

  it("is shown with its caption once drawn, the file's text taken out, KiCad's picture one click away", async () => {
    await mount();
    drawn();
    await pass(200);
    expect(viewerBox().dataset.viewer).toBe("drawn");
    expect(viewerBox().getAttribute("aria-busy")).toBeNull();
    expect(container.textContent).toContain(
      "The circuit the run designed: drag to move, scroll to zoom, click a part.",
    );
    expect(embed()?.querySelector("kicanvas-source")).toBeNull();
    const kept = container.querySelector('[data-testid="picture"]')?.closest("details");
    expect(kept?.querySelector("summary")?.textContent).toBe(VIEWER_COPY.picture);
    expect(kept?.open).toBe(false);
  });

  it("keeps what the screen says in place of a picture in view, not folded away", async () => {
    await mount({ pictureServed: false });
    drawn();
    await pass(200);
    expect(viewerBox().dataset.viewer).toBe("drawn");
    const said = container.querySelector('[data-testid="picture"]');
    expect(said).not.toBeNull();
    expect(said?.closest("details")).toBeNull();
  });

  it("stays shown once drawn, past the time the picture would have been kept for", async () => {
    await mount();
    drawn();
    await pass(200);
    await pass(10_000);
    expect(viewerBox().dataset.viewer).toBe("drawn");
    expect(embed()).not.toBeNull();
  });

  it("is not called drawn while its element has only read the file", async () => {
    await mount();
    embed()?.setAttribute("loaded", "");
    await pass(1_000);
    expect(viewerBox().dataset.viewer).toBe("waiting");
  });

  it("is taken out of the page when the screen is left", async () => {
    await mount();
    const viewer = drawn();
    const removed = vi.spyOn(viewer, "removeEventListener");
    await pass(200);
    act(() => {
      root.render(<p>elsewhere</p>);
    });
    expect(embed()).toBeNull();
    expect(removed).toHaveBeenCalledWith("kicanvas:select", expect.any(Function));
  });
});

describe("a clicked part", () => {
  it("is shown by its reference, value, library symbol and every field the file gives it", async () => {
    await mount();
    const viewer = drawn();
    await pass(200);
    const part = () => container.querySelector('section[aria-label="The part you clicked"]');
    expect(part()?.getAttribute("data-chosen")).toBe("none");
    expect(part()?.textContent).toContain(VIEWER_COPY.noPart);
    await act(async () => {
      viewer.dispatchEvent(
        new CustomEvent("kicanvas:select", {
          detail: {
            item: symbol(
              {
                Reference: "U1",
                Value: "GP2Y0A21YK0F",
                Footprint: "",
                Description: "~",
                Datasheet: "Sharp E4-A00201EN",
                MPN: "GP2Y0A21YK0F",
              },
              "GreenNorway:GP2Y0A21YK0F",
            ),
          },
        }),
      );
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(part()?.getAttribute("data-chosen")).toBe("part");
    const rows = [...(part()?.querySelectorAll(".pg-schematic-viewer-field") ?? [])].map((row) => [
      row.querySelector("dt")?.textContent,
      row.querySelector("dd")?.textContent,
    ]);
    expect(rows).toEqual([
      ["Reference", "U1"],
      ["Value", "GP2Y0A21YK0F"],
      ["Library symbol", "GreenNorway:GP2Y0A21YK0F"],
      ["Datasheet", "Sharp E4-A00201EN"],
      ["MPN", "GP2Y0A21YK0F"],
    ]);
    await act(async () => {
      viewer.dispatchEvent(new CustomEvent("kicanvas:select", { detail: { item: { uuid: "w" } } }));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(part()?.textContent).toContain(VIEWER_COPY.notAPart);
    await act(async () => {
      viewer.dispatchEvent(new CustomEvent("kicanvas:select", { detail: { item: null } }));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(part()?.textContent).toContain(VIEWER_COPY.noPart);
  });

  it("shows a field's text as text, so markup in a file is never made into the page", async () => {
    await mount();
    const viewer = drawn();
    await pass(200);
    await act(async () => {
      viewer.dispatchEvent(
        new CustomEvent("kicanvas:select", {
          detail: { item: symbol({ Reference: "R1", Value: "<img src=x onerror=alert(1)>" }) },
        }),
      );
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(container.querySelector(".pg-schematic-viewer-part img")).toBeNull();
    expect(container.textContent).toContain("<img src=x onerror=alert(1)>");
  });
});

describe("what a click is read as", () => {
  it("is a part only where the item has a library symbol and a list of named fields", () => {
    expect(partOf(null)).toBeNull();
    expect(partOf("U1")).toBeNull();
    expect(partOf({ lib_id: "Device:R" })).toBeNull();
    expect(partOf({ properties: new Map() })).toBeNull();
    expect(partOf({ lib_id: 4, properties: new Map() })).toBeNull();
    expect(partOf(symbol({ Reference: "R1" }))).toEqual({
      reference: "R1",
      value: "",
      library: "Device:C",
      fields: [],
    });
  });

  it("names the route by the run's base and the module's id, encoded, never a path", () => {
    expect(schematicSourceRoute("/api/runs/0/run-a", "electrical-1")).toBe(SOURCE);
    expect(schematicSourceRoute("/api/runs/0/run-a", "a/../b")).toBe(
      "/api/runs/0/run-a/design-files/a%2F..%2Fb/schematic/source",
    );
  });

  it("says this test's document cannot draw, so the screen's own rows never load the viewer", () => {
    expect(canDraw()).toBe(false);
  });
});
