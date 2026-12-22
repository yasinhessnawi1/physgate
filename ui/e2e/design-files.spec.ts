import AxeBuilder from "@axe-core/playwright";
import { existsSync } from "node:fs";

import { expect, type Locator, type Page, test, webkit } from "@playwright/test";

import {
  cspViolations,
  hitAreasShort,
  idsLeading,
  namesNoCommand,
  styles,
  THEMES,
  watch,
  type Watch,
} from "./support";

/**
 * The Design files screen end to end: the real server over runs whose merged work holds the
 * files a scripted run's mechanical and electrical module left (a bracket's result record with
 * its STEP and STL; a sensor wiring's schematic with its rules-check report, netlist and parts
 * list). In both themes the screen passes axe, scrolls nowhere sideways, leads its rows and
 * headings with words, shows every figure as a value with its unit, says that nothing shown is
 * checked by the harness, offers nothing that decides, asks the server only for the run's routes
 * and its design-files routes, and makes no outbound request. The schematic is shown as the
 * picture KiCad made of it after the run, loaded as an image and nothing more, with what made it
 * said beside it. Then one run shows a STEP whose bytes changed after its record was written and,
 * having no picture, says so; and one a picture that holds a script, which the server refuses
 * and the screen does not draw.
 */

const AS_MADE = "run-clean";
const CHANGED = "run-observe";
const HOSTILE_IMAGE = "run-on";

/** The routes this screen may read: the run list, the run's own, and its design-files routes. */
const ROUTES: readonly RegExp[] = [
  /^\/api\/runs$/,
  /^\/api\/runs\/0\/[^/]+\/events$/,
  // The queue is read for an ended run, to say how it ended at the top of the screen.
  /^\/api\/runs\/0\/[^/]+\/(config|status|queue)$/,
  /^\/api\/runs\/0\/[^/]+\/design-files$/,
  /^\/api\/runs\/0\/[^/]+\/design-files\/[A-Za-z0-9][A-Za-z0-9_-]*$/,
  /^\/api\/runs\/0\/[^/]+\/design-files\/[A-Za-z0-9][A-Za-z0-9_-]*\/schematic$/,
  // The schematic as KiCad wrote it, which the page draws to explore.
  /^\/api\/runs\/0\/[^/]+\/design-files\/[A-Za-z0-9][A-Za-z0-9_-]*\/schematic\/source$/,
  // Whether the run has a build guide, which decides the screen's first tab.
  /^\/api\/runs\/0\/[^/]+\/build-guide$/,
];

function unlisted(paths: Iterable<string>): string[] {
  return [...paths].filter((path) => !ROUTES.some((route) => route.test(path)));
}

/** KiCad's paper colour, as a pixel of the sheet. */
const PAPER = [245, 244, 239, 255];

/**
 * What the browser painted of an image: a pixel of its margin, and how many pixels are red as the
 * sheet's frame is. A picture whose paint the browser left unread is black, with no red at all.
 */
async function painted(image: Locator) {
  return image.evaluate((img: HTMLImageElement) => {
    const canvas = document.createElement("canvas");
    canvas.width = 1188;
    canvas.height = 840;
    const context = canvas.getContext("2d");
    if (context === null) return null;
    context.drawImage(img, 0, 0, canvas.width, canvas.height);
    const pixels = context.getImageData(0, 0, canvas.width, canvas.height).data;
    let red = 0;
    for (let i = 0; i < pixels.length; i += 4)
      if ((pixels[i] ?? 0) - (pixels[i + 1] ?? 0) > 60) red += 1;
    // A pixel well inside the sheet's margin: an engine may blend the very edge.
    const at = (20 * canvas.width + 20) * 4;
    return { paper: [pixels[at], pixels[at + 1], pixels[at + 2], pixels[at + 3]], red };
  });
}

async function settle(page: Page) {
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0, { timeout: 60_000 });
}

/** The run's two modules that hold design files, as the server lists them: bracket, wiring. */
async function modules(page: Page, run: string): Promise<readonly [string, string]> {
  const answer = await page.request.get(`/api/runs/0/${run}/design-files`);
  expect(answer.status()).toBe(200);
  const listed = (await answer.json()) as {
    modules: { subtask: string; parts: string[]; circuits: string[] }[];
  };
  const bracket = listed.modules.find((m) => m.parts.includes("sensor_bracket"));
  const wiring = listed.modules.find((m) => m.circuits.includes("sensor_wiring"));
  if (bracket === undefined || wiring === undefined)
    throw new Error("the run lists no slice module");
  return [bracket.subtask, wiring.subtask];
}

async function open(page: Page, run: string, subtask: string | null, theme = "light") {
  await page.setViewportSize({ width: 1440, height: 900 });
  const module = subtask === null ? "" : `&module=${subtask}`;
  await page.goto(`/?theme=${theme}#/orchestration/design-files?run=0/${run}${module}`);
  await settle(page);
  await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
  await expect(page.locator(".pg-page-title")).toHaveText("Design files");
}

async function rulesHold(page: Page, seen: Watch, where: string) {
  expect(await hitAreasShort(page, "main .pg-run-link, main .pg-btn")).toEqual([]);
  expect(await idsLeading(page, "main h2, main h3, main tbody th")).toEqual([]);
  // Every quantity: the mono face, tabular figures with the zero told apart, never wrapped.
  for (const q of await styles(page, "main .pg-quantity", [
    "font-family",
    "font-variant-numeric",
    "white-space",
  ])) {
    expect(q["font-family"]).toContain("JetBrains Mono");
    expect(q["font-variant-numeric"]).toContain("tabular-nums");
    expect(q["font-variant-numeric"]).toContain("slashed-zero");
    expect(q["white-space"]).toBe("nowrap");
  }
  await namesNoCommand(page, where);
  const sideways = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
  );
  expect(sideways).toBe(false);
  const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(
    axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`),
  ).toEqual([]);
  // Nothing that decides or changes anything.
  await expect(page.locator("main form, main textarea, main input")).toHaveCount(0);
  const buttons = await page.locator("main button").allInnerTexts();
  expect(buttons.filter((b) => /approve|reject|release|decide|sign|order|buy/i.test(b))).toEqual(
    [],
  );
  expect(seen.outbound).toEqual([]);
  expect(await cspViolations(page)).toEqual([]);
  expect(unlisted(seen.api)).toEqual([]);
}

for (const theme of THEMES) {
  test(`a run's part and schematic are shown as recorded, read only, clean under axe (${theme})`, async ({
    page,
  }) => {
    const seen = await watch(page);
    const dialogs: string[] = [];
    page.on("dialog", (dialog) => {
      dialogs.push(dialog.message());
      void dialog.dismiss();
    });
    const [bracket, wiring] = await modules(page, AS_MADE);

    // The list, and the first module it opens on: the bracket.
    await open(page, AS_MADE, null, theme);
    const list = page.locator('nav[aria-label="Modules with design files"]');
    await expect(list.locator("a")).toHaveCount(2);
    await expect(list).toContainText("Part sensor_bracket");
    await expect(list).toContainText("Schematic sensor_wiring");
    const head = page.locator(".pg-design-head");
    await expect(head).toContainText("Not checked by the harness");
    const said = page.locator('[data-as-recorded="yes"]');
    await expect(said).toContainText("as the module recorded it");
    await expect(said.locator("a")).toHaveAttribute(
      "href",
      `#/orchestration/gate-checks?run=0%2F${AS_MADE}`,
    );
    await expect(page.locator("main .pg-verdict")).toHaveCount(0);

    // The part: its mass as an engineer reads it, the exact recorded figure on hover, and both
    // exports matching the record, said in the technical details and not on the rows.
    const mass = page.locator('table[aria-label="Mass properties"] tr[data-quantity="mass"]');
    await expect(mass.locator(".pg-quantity-value")).toHaveText("3.94");
    await expect(mass.locator(".pg-quantity-unit")).toHaveText("g");
    await expect(mass.locator(".pg-quantity")).toHaveAttribute(
      "title",
      "0.003937393885370021 kg as recorded",
    );
    await expect(
      page.locator('table[aria-label="Mass properties"] tr[data-quantity="inertia"] .pg-quantity'),
    ).toHaveCount(9);
    const exported = page.locator('table[aria-label="Exported files of sensor_bracket"] tbody tr');
    await expect(exported).toHaveCount(2);
    await expect(exported.nth(0)).toHaveAttribute("data-standing", "matches");
    await expect(exported.nth(0)).toContainText("exports/sensor_bracket.step");
    await expect(exported.nth(0)).not.toContainText("3365faf179df");
    await expect(
      page.locator('main [data-file-facts="exports/sensor_bracket.step"]').first(),
    ).toContainText("3365faf179df");
    await expect(exported.nth(1)).toHaveAttribute("data-standing", "matches");
    await expect(page.locator('main [role="alert"]')).toHaveCount(0);
    // No table or card draws a scroll bar it does not need, and the window never scrolls.
    expect(
      await page.evaluate(() =>
        [...document.querySelectorAll("main *")].flatMap((el) => {
          const style = getComputedStyle(el);
          const tall = /auto|scroll/.test(style.overflowY) && el.scrollHeight > el.clientHeight;
          const wide = /auto|scroll/.test(style.overflowX) && el.scrollWidth > el.clientWidth;
          return (tall || wide) && el.id !== "pg-content" ? [el.className] : [];
        }),
      ),
    ).toEqual([]);
    await rulesHold(page, seen, `design-files-bracket-${theme}`);

    // The schematic: KiCad's picture as an image, the KiCad file by name, its three exports read.
    await open(page, AS_MADE, wiring, theme);
    const schematic = page.locator('section[aria-label="Schematic sensor_wiring"]');
    await expect(schematic.locator("img")).toHaveCount(1);
    await expect(schematic).toContainText(
      "Picture made after the run from the committed schematic, by KiCad 10.0.8.",
    );
    await expect(page.locator("main object, main iframe, main embed, main svg image")).toHaveCount(
      0,
    );
    await expect(schematic.locator('[data-file="sensor_wiring.kicad_sch"]')).toHaveAttribute(
      "data-standing",
      "not_recorded",
    );
    const rules = page.locator('section[aria-label="Rules check"]');
    await expect(rules).toContainText("a fixed date the export helper writes");
    await expect(rules).toContainText("The report lists no error and no warning.");
    await expect(page.locator('table[aria-label="Netlist"] tbody tr')).toHaveCount(8);
    await expect(page.locator('table[aria-label="Parts list"] tbody tr')).toHaveCount(3);
    const parts = page.locator('section[aria-label="Parts list"]');
    await expect(parts).toContainText("The parts list records no part number.");
    await expect(parts.locator('[data-bill-of-materials="not_joined"]')).toContainText(
      "No purchasing verdict",
    );
    await rulesHold(page, seen, `design-files-wiring-${theme}`);
    expect([...seen.api]).toContain(`/api/runs/0/${AS_MADE}/design-files/${bracket}`);
    expect([...seen.api]).toContain(`/api/runs/0/${AS_MADE}/design-files/${wiring}`);
    expect(dialogs).toEqual([]);
  });
}

test("the schematic is drawn in the page from the module's file: moved, zoomed, a part clicked, KiCad's picture kept", async ({
  page,
}) => {
  const seen = await watch(page);
  const [, wiring] = await modules(page, AS_MADE);

  // The route: the module's KiCad file as text, the bytes the run left.
  const route = `/api/runs/0/${AS_MADE}/design-files/${wiring}/schematic/source`;
  const answer = await page.request.get(route);
  expect(answer.status()).toBe(200);
  expect(answer.headers()["content-type"]).toBe("text/plain; charset=utf-8");
  expect(answer.headers()["x-content-type-options"]).toBe("nosniff");
  expect((await answer.text()).startsWith("(kicad_sch")).toBe(true);

  // The screen: the drawing, its caption, and KiCad's picture one click away.
  await open(page, AS_MADE, wiring);
  const schematic = page.locator('section[aria-label="Schematic sensor_wiring"]');
  const viewer = schematic.locator(".pg-schematic-viewer");
  await expect(viewer).toHaveAttribute("data-viewer", "drawn", { timeout: 30_000 });
  await expect(viewer).toContainText(
    "The circuit the run designed: drag to move, scroll to zoom, click a part.",
  );
  await expect(schematic.locator("canvas")).toHaveCount(1);
  const kept = schematic.locator("details.pg-schematic-viewer-picture");
  await expect(kept.locator("summary")).toHaveText("KiCad's own picture of this schematic");
  await expect(kept.locator("img")).toHaveCount(1);
  const part = schematic.locator('section[aria-label="The part you clicked"]');
  await expect(part).toHaveAttribute("data-chosen", "none");

  // A click on the capacitor, found where the viewer itself places it, names it by its fields.
  const at = async () =>
    viewer.evaluate((box) => {
      const element = box
        .querySelector("kicanvas-embed")
        ?.shadowRoot?.querySelector("kc-schematic-app")
        ?.shadowRoot?.querySelector("kc-schematic-viewer");
      if (element === null || element === undefined) return null;
      const inside = (element as unknown as { readonly viewer: ViewerInside }).viewer;
      const capacitor = [...inside.schematic.symbols.values()].find(
        (symbol) => symbol.lib_id === "Device:C",
      );
      if (capacitor === undefined) return null;
      const screen = inside.viewport.camera.world_to_screen(capacitor.at.position);
      const rect = element.getBoundingClientRect();
      return { x: rect.left + screen.x, y: rect.top + screen.y };
    });
  await viewer.locator(".pg-schematic-viewer-stage").scrollIntoViewIfNeeded();
  const capacitor = await at();
  if (capacitor === null) throw new Error("the viewer places no capacitor");
  await page.mouse.click(capacitor.x, capacitor.y);
  await expect(part).toHaveAttribute("data-chosen", "part");
  await expect(part).toContainText("C1");
  await expect(part).toContainText("10u");
  await expect(part).toContainText("Device:C");

  // Scrolled, it zooms; dragged, it moves; neither is a click that chooses another part.
  const before = await at();
  await page.mouse.move(capacitor.x, capacitor.y);
  await page.mouse.wheel(0, -400);
  await page.mouse.down();
  await page.mouse.move(capacitor.x - 120, capacitor.y - 60, { steps: 8 });
  await page.mouse.up();
  await expect.poll(async () => JSON.stringify(await at())).not.toBe(JSON.stringify(before));
  await expect(part).toContainText("C1");

  await rulesHold(page, seen, "design-files-wiring-drawn");
  expect([...seen.api]).toContain(route);
});

/** What the drawn viewer carries, read only to find where it places a part. */
interface ViewerInside {
  readonly schematic: {
    readonly symbols: Map<string, { lib_id: string; at: { position: unknown } }>;
  };
  readonly viewport: {
    readonly camera: { world_to_screen(at: unknown): { x: number; y: number } };
  };
}

test("a STEP whose bytes changed after its record was written is marked as changed, never as recorded", async ({
  page,
}) => {
  const seen = await watch(page);
  const [bracket] = await modules(page, CHANGED);
  await open(page, CHANGED, bracket);
  await expect(page.locator('nav[aria-label="Modules with design files"]')).toContainText(
    "Changed since recorded",
  );
  const banner = page.locator("article.pg-design > [role='alert']");
  await expect(banner).toContainText("Changed since recorded");
  const exported = page.locator('table[aria-label="Exported files of sensor_bracket"] tbody tr');
  await expect(exported.nth(0)).toHaveAttribute("data-standing", "changed");
  await expect(exported.nth(0)).toContainText("Its record names");
  await expect(exported.nth(0)).toContainText("3365faf179df");
  await expect(exported.nth(0)).not.toContainText("Matches its record");
  await expect(exported.nth(1)).toHaveAttribute("data-standing", "matches");
  const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(axe.violations.map((v) => v.id)).toEqual([]);
  expect(seen.outbound).toEqual([]);
  expect(await cspViolations(page)).toEqual([]);
  expect(unlisted(seen.api)).toEqual([]);
});

test("kicad's picture of the schematic is loaded as an image and a run without one says so", async ({
  page,
}) => {
  const seen = await watch(page);
  const [, wiring] = await modules(page, AS_MADE);

  // The route: the picture's own bytes, as an image and nothing else, under the page's policy.
  const route = `/api/runs/0/${AS_MADE}/design-files/${wiring}/schematic`;
  const answer = await page.request.get(route);
  expect(answer.status()).toBe(200);
  expect(answer.headers()["content-type"]).toBe("image/svg+xml; charset=utf-8");
  expect(answer.headers()["x-content-type-options"]).toBe("nosniff");
  expect(answer.headers()["content-security-policy"]).toContain("default-src");
  const body = await answer.text();
  expect(body.startsWith('<?xml version="1.0" encoding="UTF-8"?>\n<svg')).toBe(true);
  expect(body).not.toMatch(/<!DOCTYPE|<script|<image|href=|url\(|style/);

  // The screen: the image really drew (it has the sheet's own size), and says what made it.
  await open(page, AS_MADE, wiring);
  const schematic = page.locator('section[aria-label="Schematic sensor_wiring"]');
  const image = schematic.locator("img");
  await expect(image).toHaveAttribute("src", route);
  await expect
    .poll(() => image.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth))
    .toBeGreaterThan(100);
  const shape = await image.evaluate(
    (img: HTMLImageElement) => img.naturalWidth / img.naturalHeight,
  );
  // An A4 sheet on its side.
  expect(shape).toBeGreaterThan(1.3);
  expect(shape).toBeLessThan(1.5);
  // And it is painted: the sheet's margin is KiCad's paper, and the frame's red is drawn.
  const drawn = await painted(image);
  expect(drawn?.paper).toEqual(PAPER);
  expect(drawn?.red ?? 0).toBeGreaterThan(500);
  await expect(schematic.locator('[data-image="served"]')).toContainText(
    "Picture made after the run from the committed schematic, by KiCad 10.0.8.",
  );
  await expect(schematic.locator("[data-image-line]")).toHaveAttribute(
    "data-file",
    /^schematics\/.+\/sensor_wiring\.svg$/,
  );
  // The picture sits inside the page: nothing of it is in the page's own tree.
  await expect(page.locator('main [class="stroked-text"]')).toHaveCount(0);

  // A run nobody made a picture for keeps the sentence.
  const [, other] = await modules(page, CHANGED);
  await open(page, CHANGED, other);
  const bare = page.locator('section[aria-label="Schematic sensor_wiring"]');
  await expect(bare).toContainText(
    "The schematic is in the module as a KiCad file; no image was exported.",
  );
  await expect(page.locator("main img")).toHaveCount(0);
  expect(seen.outbound).toEqual([]);
  expect(await cspViolations(page)).toEqual([]);
  expect(unlisted(seen.api)).toEqual([]);
});

test("the picture is painted where the page's policy is held against it: as a document, and in WebKit", async ({
  page,
  baseURL,
}) => {
  await watch(page);
  const [, wiring] = await modules(page, AS_MADE);
  const route = `/api/runs/0/${AS_MADE}/design-files/${wiring}/schematic`;

  // Opened as a document the response's own policy governs it, and that policy forbids inline
  // styles. The picture carries none: its paint is in attributes, so the paper is still paper.
  await page.goto(route);
  const paper = await page.evaluate(() => {
    const sheet = document.querySelector("rect");
    return sheet === null ? null : getComputedStyle(sheet).fill;
  });
  expect(paper).toBe("rgb(245, 244, 239)");
  expect(await cspViolations(page)).toEqual([]);

  // WebKit is the engine of the desktop app's window on macOS. Where the browser tests have it,
  // the same screen is opened in it and the same pixels are read.
  test.skip(
    !existsSync(webkit.executablePath()),
    "this machine has no WebKit for the browser tests: the picture was not seen painted in it",
  );
  if (baseURL === undefined) throw new Error("the browser tests name no server");
  const browser = await webkit.launch();
  try {
    const other = await browser.newPage({ baseURL });
    await open(other, AS_MADE, wiring);
    const image = other.locator('section[aria-label="Schematic sensor_wiring"] img');
    await expect
      .poll(() => image.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth))
      .toBeGreaterThan(100);
    const drawn = await painted(image);
    expect(drawn?.paper).toEqual(PAPER);
    expect(drawn?.red ?? 0).toBeGreaterThan(500);
  } finally {
    await browser.close();
  }
});

test("a picture that holds a script is refused by the server and never drawn", async ({ page }) => {
  const seen = await watch(page);
  const dialogs: string[] = [];
  page.on("dialog", (dialog) => {
    dialogs.push(dialog.message());
    void dialog.dismiss();
  });
  const [, wiring] = await modules(page, HOSTILE_IMAGE);
  const route = `/api/runs/0/${HOSTILE_IMAGE}/design-files/${wiring}/schematic`;

  // The route itself, where a file opened in a tab would be a document of this origin.
  const answer = await page.request.get(route);
  expect(answer.status()).toBe(422);
  expect(answer.headers()["content-type"]).toContain("application/json");
  const body = await answer.text();
  expect(body).toMatch(/it holds the element script/);
  expect(body).not.toContain("<svg");

  // Opened in a tab: the refusal's JSON, and nothing of the file runs.
  await page.goto(route);
  expect(await page.evaluate(() => (window as unknown as { pwned?: number }).pwned)).toBe(
    undefined,
  );
  expect(await page.locator("svg, script").count()).toBe(0);

  // The screen: no image at all, and the reason in its place.
  await open(page, HOSTILE_IMAGE, wiring);
  const schematic = page.locator('section[aria-label="Schematic sensor_wiring"]');
  await expect(schematic.locator('[role="alert"]')).toContainText(
    "The picture of the schematic is not shown",
  );
  await expect(schematic).toContainText("it holds the element script");
  await expect(page.locator("main img")).toHaveCount(0);
  expect(await page.evaluate(() => (window as unknown as { pwned?: number }).pwned)).toBe(
    undefined,
  );
  expect(dialogs).toEqual([]);
  expect(seen.outbound).toEqual([]);
  expect(await cspViolations(page)).toEqual([]);
});
