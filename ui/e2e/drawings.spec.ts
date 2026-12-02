import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

import { cspViolations, hitAreasShort, idsLeading, THEMES, watch, type Watch } from "./support";

/**
 * The Drawings screen end to end: the real server over runs whose drawings folder holds the
 * committed chassis plate's drawing, as the drawing command composed it. In both themes and at
 * both widths the screen passes axe, scrolls nowhere sideways, leads its rows and headings with
 * words, draws the sheet as an image whose lines are stroked, offers nothing that decides, asks
 * the server only for the run's routes and its drawings routes, and makes no outbound request.
 * Then each fixture run shows its own case: a part that changed in the run's merged module after
 * its drawing was made (stale), a release file the queue holds no approval for, and four drawing
 * files a browser must never be handed, each sealed again by its record, which the server
 * refuses and the screen does not draw.
 */

const WIDTHS = [1440, 1280] as const;
/** A run that merged its module, where the part lies as the drawing was made from it. */
const AS_MADE = "drive-off";
const STALE = "drive-observe";
const FORGED = "drive-on";
/** The run whose drawing file holds each thing, and what the server says it holds. */
const HOSTILE: readonly (readonly [string, string, RegExp])[] = [
  ["a script", "run-on", /it holds the element script/],
  ["an event handler", "run-observe", /carries the attribute onclick/],
  ["a link out", "run-clean", /it holds the element a,/],
  ["foreign content", "drive-cut", /it holds the element foreignObject/],
];

/** The routes this screen may read: the run list, the run's own, and its drawings routes. */
const ROUTES: readonly RegExp[] = [
  /^\/api\/runs$/,
  /^\/api\/runs\/0\/[^/]+\/events$/,
  // The queue is read for an ended run, to say how it ended at the top of the screen.
  /^\/api\/runs\/0\/[^/]+\/(config|status|queue)$/,
  /^\/api\/runs\/0\/[^/]+\/drawings$/,
  /^\/api\/runs\/0\/[^/]+\/drawings\/[a-z0-9][a-z0-9_-]*$/,
  /^\/api\/runs\/0\/[^/]+\/drawings\/[a-z0-9][a-z0-9_-]*\/svg$/,
  // Each part's 3D view, beside its sheet: the run's models, and a model file one lists.
  /^\/api\/runs\/0\/[^/]+\/models$/,
  /^\/api\/runs\/0\/[^/]+\/models\/[a-z0-9][a-z0-9_-]*\/[A-Za-z0-9_][A-Za-z0-9._-]*\.glb$/,
  // The run's list of build files, where the assembly manual is found.
  /^\/api\/runs\/0\/[^/]+\/build-files$/,
];

function unlisted(paths: Iterable<string>): string[] {
  return [...paths].filter((path) => !ROUTES.some((route) => route.test(path)));
}

async function settle(page: Page) {
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0, { timeout: 60_000 });
}

async function open(page: Page, run: string, theme = "light", width = 1440) {
  await page.setViewportSize({ width, height: 900 });
  await page.goto(`/?theme=${theme}#/orchestration/drawings?run=0/${run}`);
  await settle(page);
  await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
  await expect(page.locator(".pg-page-title")).toHaveText("Drawings");
}

const sheet = (page: Page) => page.locator('section[aria-label="Sheet"]');
const image = (page: Page) => sheet(page).locator("img");

/**
 * The share of the sheet's own pixels that carry ink, read from the file as the browser draws
 * it as an image. A drawing whose style sheet took effect is thin lines on an empty sheet; one
 * whose style sheet was dropped fills its border and every outline, and is mostly ink.
 */
async function inkShare(page: Page): Promise<number> {
  return image(page).evaluate((img: HTMLImageElement) => {
    const canvas = document.createElement("canvas");
    canvas.width = 840;
    canvas.height = 594;
    const context = canvas.getContext("2d");
    if (context === null) throw new Error("no canvas");
    context.drawImage(img, 0, 0, canvas.width, canvas.height);
    const { data } = context.getImageData(0, 0, canvas.width, canvas.height);
    let inked = 0;
    for (let i = 3; i < data.length; i += 4) if ((data[i] ?? 0) > 32) inked += 1;
    return inked / (data.length / 4);
  });
}

async function quiet(page: Page, seen: Watch) {
  expect(seen.outbound).toEqual([]);
  expect(await cspViolations(page)).toEqual([]);
  expect(unlisted(seen.api)).toEqual([]);
}

for (const theme of THEMES) {
  for (const width of WIDTHS) {
    test(`a run's drawing is shown read only, clean under axe (${theme}, ${String(width)})`, async ({
      page,
    }) => {
      const seen = await watch(page);
      const dialogs: string[] = [];
      page.on("dialog", (dialog) => {
        dialogs.push(dialog.message());
        void dialog.dismiss();
      });
      await open(page, AS_MADE, theme, width);

      // The list, and the one drawing it opens on.
      const list = page.locator('nav[aria-label="Drawings of this run"]');
      await expect(list.locator("a")).toHaveText(["Drawing of plate"]);
      await expect(list).toContainText("Not for manufacture");
      await expect(list).toContainText("Current");
      const drawing = page.locator('article[aria-label="Drawing of plate"]');
      await expect(drawing.locator(".pg-drawing-head")).toContainText("Not for manufacture");
      await expect(drawing.locator('[role="alert"]')).toHaveCount(0);

      // The sheet: an image from the sheet route, loaded, its lines stroked and not filled.
      await expect(image(page)).toHaveAttribute("src", `/api/runs/0/${AS_MADE}/drawings/plate/svg`);
      await expect
        .poll(() => image(page).evaluate((img: HTMLImageElement) => img.naturalWidth))
        .toBeGreaterThan(0);
      const ink = await inkShare(page);
      expect(ink).toBeGreaterThan(0.002);
      expect(ink).toBeLessThan(0.15);
      await expect(image(page)).toHaveAttribute("alt", /drawing sheet of plate/);
      // Never in the page as markup: no SVG of the run's, no frame, no object.
      await expect(page.locator("main object, main iframe, main embed")).toHaveCount(0);
      await expect(drawing.locator("svg")).toHaveCount(0);

      // The title block's fields, each as the record gives it, and the five checks, each passing.
      const fields = page.locator('table[aria-label="Title block"] tbody tr');
      await expect(fields).toHaveCount(7);
      await expect(fields.nth(0)).toContainText("plate");
      await expect(fields.nth(3)).toContainText("sha256:");
      const checks = page.locator('table[aria-label="Checks"] tbody tr');
      await expect(checks).toHaveCount(5);
      await expect(checks.locator(".pg-verdict-pass")).toHaveCount(5);

      // The release: not released, a link to the Queue, and nothing here that decides.
      const release = page.locator('section[aria-label="Release"]');
      await expect(release).toContainText("Not released");
      await expect(release.locator("a")).toHaveAttribute(
        "href",
        `#/collaboration/approval-queue?run=0%2F${AS_MADE}`,
      );
      await expect(page.locator("main form, main textarea, main input")).toHaveCount(0);
      const buttons = await page.locator("main button").allInnerTexts();
      expect(buttons.filter((b) => /approve|reject|release|decide|sign/i.test(b))).toEqual([]);

      // The design's rules, read from what the browser draws.
      expect(await hitAreasShort(page, "main .pg-run-link, main .pg-btn")).toEqual([]);
      expect(await idsLeading(page, "main h2, main h3, main tbody th")).toEqual([]);
      const sideways = await page.evaluate(
        () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
      );
      expect(sideways).toBe(false);
      const axe = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
        .analyze();
      expect(
        axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`),
      ).toEqual([]);
      expect(dialogs).toEqual([]);
      await quiet(page, seen);
    });
  }
}

test("in the dark theme the sheet's ink is drawn light on the dark surface", async ({ page }) => {
  await open(page, AS_MADE, "dark");
  await expect
    .poll(() => image(page).evaluate((img: HTMLImageElement) => img.naturalWidth))
    .toBeGreaterThan(0);
  expect(await image(page).evaluate((img) => getComputedStyle(img).filter)).toBe("invert(1)");
  await open(page, AS_MADE, "light");
  expect(await image(page).evaluate((img) => getComputedStyle(img).filter)).toBe("none");
});

test("a drawing whose part changed carries a STALE banner, in the list and on the drawing", async ({
  page,
}) => {
  const seen = await watch(page);
  await open(page, STALE);
  const banner = page.locator('article[aria-label="Drawing of plate"] > [role="alert"]');
  await expect(banner).toContainText("STALE");
  await expect(banner).toContainText("The part changed after this drawing was made");
  await expect(page.locator('nav[aria-label="Drawings of this run"]')).toContainText("Stale");
  await expect(page.locator(".pg-drawing-head")).toContainText("Not for manufacture");
  await expect(page.locator(".pg-drawing-why")).toContainText("it is stale");
  const first = page.locator('table[aria-label="Checks"] tbody tr').first();
  await expect(first).toHaveAttribute("data-verdict", "stale");
  const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(axe.violations.map((v) => v.id)).toEqual([]);
  await quiet(page, seen);
});

test("a release file the queue holds no approval for releases nothing and is said to be that", async ({
  page,
}) => {
  const seen = await watch(page);
  await open(page, FORGED);
  const release = page.locator('section[aria-label="Release"]');
  await expect(release.locator('[role="alert"]')).toContainText(
    "The release file does not match the queue",
  );
  await expect(release).toContainText("The drawing is not released.");
  await expect(page.locator(".pg-drawing-head")).toContainText("Not for manufacture");
  await expect(page.locator(".pg-drawing-head")).not.toContainText("Released");
  await expect(page.locator('nav[aria-label="Drawings of this run"]')).toContainText(
    "Not released",
  );
  await quiet(page, seen);
});

for (const [what, run, said] of HOSTILE) {
  test(`a drawing file that holds ${what} is refused by the server and never drawn`, async ({
    page,
  }) => {
    const seen = await watch(page);
    const dialogs: string[] = [];
    page.on("dialog", (dialog) => {
      dialogs.push(dialog.message());
      void dialog.dismiss();
    });
    const route = `/api/runs/0/${run}/drawings/plate/svg`;

    // The route itself, where a file opened in a tab would be a document of this origin.
    const answer = await page.request.get(route);
    expect(answer.status()).toBe(422);
    expect(answer.headers()["content-type"]).toContain("application/json");
    const body = await answer.text();
    expect(body).toMatch(said);
    expect(body).not.toContain("<svg");

    // Opened in a tab: the refusal's JSON, and nothing of the file runs.
    await page.goto(route);
    expect(await page.evaluate(() => (window as unknown as { pwned?: number }).pwned)).toBe(
      undefined,
    );
    expect(await page.locator("svg, script, foreignObject, a[href]").count()).toBe(0);

    // The screen: no image at all, the reason in its place, and the label kept.
    await open(page, run);
    await expect(sheet(page)).toContainText("The drawing file is not shown");
    await expect(sheet(page)).toContainText(said);
    await expect(page.locator("main img")).toHaveCount(0);
    await expect(page.locator(".pg-drawing-why")).toContainText("its drawing file is not served");
    await expect(page.locator(".pg-drawing-head")).toContainText("Not for manufacture");
    expect(await page.evaluate(() => (window as unknown as { pwned?: number }).pwned)).toBe(
      undefined,
    );
    expect(dialogs).toEqual([]);
    expect(seen.outbound).toEqual([]);
    expect(await cspViolations(page)).toEqual([]);
  });
}

test("the sheet opened on its own in a tab comes with the server's policy and runs nothing", async ({
  page,
}) => {
  const seen = await watch(page);
  const route = `/api/runs/0/${AS_MADE}/drawings/plate/svg`;
  const answer = await page.request.get(route);
  expect(answer.status()).toBe(200);
  expect(answer.headers()["content-type"]).toBe("image/svg+xml");
  expect(answer.headers()["x-content-type-options"]).toBe("nosniff");
  const policy = answer.headers()["content-security-policy"] ?? "";
  expect(policy).toContain("script-src 'self'");
  expect(policy).toContain("object-src 'none'");
  expect(policy).not.toContain("unsafe-inline");
  await page.goto(route);
  expect(await page.locator("script, foreignObject, a, image, use").count()).toBe(0);
  expect(seen.outbound).toEqual([]);
});

test("a hostile file a browser were handed as the sheet's image runs nothing and loads nothing", async ({
  page,
}) => {
  // The server refuses such a file, so the browser is handed one here by the test, with the
  // server's own headers: what the image element alone holds when the first guard is taken out.
  const seen = await watch(page);
  const dialogs: string[] = [];
  page.on("dialog", (dialog) => {
    dialogs.push(dialog.message());
    void dialog.dismiss();
  });
  const route = `/api/runs/0/${AS_MADE}/drawings/plate/svg`;
  const real = await page.request.get(route);
  const hostile = (await real.text()).replace(
    "</svg>",
    `<script>alert("script"); fetch("https://example.invalid/s")</script>
     <rect width="420" height="297" onload="alert('onload')" onclick="alert('click')"/>
     <image href="https://example.invalid/i.png" width="9" height="9"/>
     <a href="https://example.invalid/a"><rect width="420" height="297"/></a>
     <foreignObject width="99" height="99"><body xmlns="http://www.w3.org/1999/xhtml">
       <img src="https://example.invalid/f.png" onerror="alert('foreign')"/></body></foreignObject>
     </svg>`,
  );
  expect(hostile).toContain("<script>");
  await page.route(`**${route}`, (handled) =>
    handled.fulfill({
      status: 200,
      contentType: "image/svg+xml",
      headers: {
        "content-security-policy": real.headers()["content-security-policy"] ?? "",
        "x-content-type-options": "nosniff",
      },
      body: hostile,
    }),
  );
  await open(page, AS_MADE);
  await expect
    .poll(() => image(page).evaluate((img: HTMLImageElement) => img.naturalWidth))
    .toBeGreaterThan(0);
  // Clicking the image follows no link and fires no handler.
  await image(page).click();
  await page.waitForTimeout(500);
  await expect(page.locator(".pg-page-title")).toHaveText("Drawings");
  expect(dialogs).toEqual([]);
  expect(seen.outbound).toEqual([]);

  // Opened on its own in a tab, under the server's policy: no script runs and nothing is loaded.
  await page.goto(route);
  await page.waitForTimeout(500);
  expect(dialogs).toEqual([]);
  expect(seen.outbound).toEqual([]);
});
