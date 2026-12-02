import { mkdirSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import AxeBuilder from "@axe-core/playwright";
import { expect, type Locator, type Page, test } from "@playwright/test";

import { RUNS } from "../playwright.config";
import { local, serve, type Started, stopServers } from "./serve";
import { cspViolations, watch } from "./support";

/**
 * The 3D views end to end, in a real browser under the server's own content security policy: a
 * server of this file's own over the same runs, started with a kit's model. The run whose drawing
 * is read as made holds the plate's real model, made by the CAD kernel from the committed plate's
 * STEP file, beside its sheet. The engine must load in the page, read the GLB file the server
 * serves, and draw it: its controls open only once the model is drawn. Nothing is fetched from
 * another origin, nothing the policy refuses is tried, and the panel passes axe.
 */

const AS_MADE = "drive-off";

let folder = "";
let server: Started = { url: "" };

test.beforeAll(async () => {
  test.setTimeout(180_000);
  folder = mkdtempSync(join(tmpdir(), "physgate-ui-e2e-models3d-"));
  const library = join(folder, "knowledge");
  mkdirSync(library, { mode: 0o700 });
  server = await serve(join(RUNS, "runs"), library, [
    "--kit-model",
    join(RUNS, "kit", "plate-kit.glb"),
  ]);
});

test.afterAll(async () => {
  test.setTimeout(60_000);
  await stopServers(folder);
});

/** The model is drawn: the engine called back, so the view's controls are open. */
async function drawn(figure: Locator) {
  await expect(figure.getByRole("button", { name: "Fit" })).toBeEnabled({ timeout: 60_000 });
  const box = await figure.locator("canvas").boundingBox();
  expect(box?.width ?? 0).toBeGreaterThan(200);
  expect(box?.height ?? 0).toBeGreaterThan(200);
}

async function clean(page: Page, outbound: readonly string[]) {
  expect(outbound).toEqual([]);
  expect(await cspViolations(page)).toEqual([]);
}

test("a part's 3D view is drawn beside its sheet, its parts listed, moved by keys", async ({
  page,
}) => {
  const seen = await watch(page, local(server.url));
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${server.url}?theme=light#/orchestration/drawings?run=0/${AS_MADE}`);
  const panel = page.locator('section[aria-label="3D view"]');
  const figure = panel.locator("figure");
  await drawn(figure);
  await expect(figure.locator("figcaption")).toContainText("not to measure");
  await expect(figure.getByRole("list", { name: "Parts in this model" })).toContainText("Plate");
  // Icon controls, each a 44 px target, named for a reader who cannot see the icon.
  const controls = await figure.getByRole("toolbar").getByRole("button").all();
  expect(controls.length).toBe(8);
  for (const control of controls) {
    const box = await control.boundingBox();
    expect(box?.width ?? 0).toBeGreaterThanOrEqual(44);
    expect(box?.height ?? 0).toBeGreaterThanOrEqual(44);
  }
  await expect(figure.locator("details summary")).toHaveText("Details");
  const stage = figure.getByRole("application");
  await stage.focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Shift+ArrowUp");
  await page.keyboard.press("+");
  await page.keyboard.press("f");
  await figure.getByRole("button", { name: "Turn left" }).click();
  expect([...seen.api]).toContain(`/api/runs/0/${AS_MADE}/models/plate/plate.pmi.glb`);
  await clean(page, seen.outbound);
  const axe = await new AxeBuilder({ page }).include('section[aria-label="3D view"]').analyze();
  expect(axe.violations).toEqual([]);
});

test("Home shows the kit as its maker models it, beside the run's parts", async ({ page }) => {
  const seen = await watch(page, local(server.url));
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${server.url}?theme=dark#/home`);
  const panel = page.locator('section[aria-label="The robot in 3D"]');
  await expect(panel).toBeVisible({ timeout: 60_000 });
  const kit = panel.locator('[data-side="kit"] figure');
  await expect(kit.locator(".pg-model-tag")).toHaveText("Kit, as Pololu models it");
  await drawn(kit);
  await expect(kit.locator("figcaption")).toContainText("Nothing of this run is placed on it");
  await clean(page, seen.outbound);
});
