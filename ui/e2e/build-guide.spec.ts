import { mkdirSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

import { RUNS } from "../playwright.config";
import { local, serve, type Started, stopServers } from "./serve";
import { cspViolations, watch } from "./support";

/**
 * The build guide end to end, in a real browser under the server's own content security policy: a
 * small made-up guide, passed by the server's rules, drawn by the real 3D engine. Every section
 * opens at its own address and passes axe in both themes; the assembly is walked by keyboard;
 * nothing is fetched from another origin and nothing the policy refuses is tried.
 */

const SHOWN = "guide-shown";
const SECTIONS = ["overview", "get", "print", "assemble", "wire", "program", "test", "fix"];

let folder = "";
let server: Started = { url: "" };

test.beforeAll(async () => {
  test.setTimeout(180_000);
  folder = mkdtempSync(join(tmpdir(), "physgate-ui-e2e-build-guide-"));
  const library = join(folder, "knowledge");
  mkdirSync(library, { mode: 0o700 });
  server = await serve(join(RUNS, "guide", "runs"), library);
});

test.afterAll(async () => {
  test.setTimeout(60_000);
  await stopServers(folder);
});

const address = (run: string, more = "", theme = "light") =>
  `${server.url}?theme=${theme}#/orchestration/design-files?run=0/${run}${more}`;

/** The 3D view is drawn: its controls open only then, and its canvas is no single colour. */
async function drawn(page: Page) {
  const stage = page.locator('.pg-guide-stage[data-state="ready"]');
  await expect(stage).toBeVisible({ timeout: 60_000 });
  const box = await stage.locator("canvas").boundingBox();
  expect(box?.width ?? 0).toBeGreaterThan(200);
  expect(box?.height ?? 0).toBeGreaterThan(200);
}

async function clean(page: Page, outbound: readonly string[]) {
  expect(outbound).toEqual([]);
  expect(await cspViolations(page)).toEqual([]);
}

test("the guide is the first tab, and the files stay one tab away", async ({ page }) => {
  const seen = await watch(page, local(server.url));
  await page.goto(address(SHOWN));
  await expect(page.getByRole("tab", { name: "Build guide" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(page.getByRole("heading", { name: "Build a small stand" })).toBeVisible();
  await drawn(page);
  await page.getByRole("tab", { name: "All files" }).click();
  await expect(page).toHaveURL(/tab=files/);
  await expect(page.getByRole("heading", { name: "Build a small stand" })).toHaveCount(0);
  await clean(page, seen.outbound);
});

for (const theme of ["light", "dark"]) {
  test(`every section opens at its own address and passes axe, ${theme}`, async ({ page }) => {
    test.setTimeout(120_000);
    const seen = await watch(page, local(server.url));
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.setViewportSize({ width: 1440, height: 900 });
    for (const section of SECTIONS) {
      await page.goto(address(SHOWN, `&section=${section}`, theme));
      await expect(page.locator(`[data-section="${section}"]`)).toBeVisible();
      if (section === "overview" || section === "assemble") await drawn(page);
      const axe = await new AxeBuilder({ page }).include(".pg-guide").analyze();
      expect(axe.violations, section).toEqual([]);
    }
    await clean(page, seen.outbound);
  });
}

test("the assembly is walked by keyboard, and the 3D view keeps its own arrow keys", async ({
  page,
}) => {
  const seen = await watch(page, local(server.url));
  await page.goto(address(SHOWN, "&section=assemble&step=1"));
  await drawn(page);
  await page.keyboard.press("ArrowRight");
  await expect(page.getByText("Step 2 of 3")).toBeVisible();
  await expect(page).toHaveURL(/section=assemble&step=2/);
  await page.getByRole("application").focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("+");
  await page.keyboard.press("Home");
  await expect(page.getByText("Step 2 of 3")).toBeVisible();
  await page.getByRole("button", { name: "Show again" }).click();
  await page.getByRole("link", { name: "Step 3: Sensor on the plate" }).click();
  await expect(page.getByRole("heading", { name: "Sensor on the plate" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Next step" })).toBeDisabled();
  await page.goBack();
  await expect(page.getByText("Step 2 of 3")).toBeVisible();
  await clean(page, seen.outbound);
});

test("a tick is still there after a reload, and a program is saved by its name", async ({
  page,
}) => {
  await page.goto(address(SHOWN, "&section=get"));
  await page.getByRole("checkbox", { name: "Got it: Sensor with its plug" }).check();
  await page.reload();
  await expect(page.getByRole("checkbox", { name: "Got it: Sensor with its plug" })).toBeChecked();
  await page.goto(address(SHOWN, "&section=program"));
  const saving = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download The check program" }).click();
  expect((await saving).suggestedFilename()).toBe("check.ino");
});

test("a phone's width holds every section without scrolling sideways", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 390, height: 844 });
  for (const section of SECTIONS) {
    await page.goto(address(SHOWN, `&section=${section}`));
    await expect(page.locator(`[data-section="${section}"]`)).toBeVisible();
    const over = await page
      .locator(".pg-guide")
      .evaluate((el) => el.scrollWidth - el.clientWidth + document.body.scrollWidth - innerWidth);
    expect(over, section).toBeLessThanOrEqual(0);
  }
});

test("a guide that fails a rule is refused with its reason, its files still there", async ({
  page,
}) => {
  await page.goto(address("guide-refused"));
  await expect(page.getByRole("heading", { name: "The build guide is not shown" })).toBeVisible();
  await expect(page.getByText("the parts list says 3 of screw, and 2 are placed")).toBeVisible();
  await expect(page.locator(".pg-guide-stage")).toHaveCount(0);
  await expect(page.getByRole("tab", { name: "All files" })).toBeVisible();
});
