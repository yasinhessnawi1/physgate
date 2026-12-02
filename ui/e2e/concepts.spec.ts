import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

import { local, serve, type Started, stopServers } from "./serve";
import { cspViolations, hitAreasShort, namesNoCommand, styles, THEMES, watch } from "./support";

/**
 * The Concepts screen end to end: the real server over a folder of sets made by the command's
 * own code over a stand-in binary (no model is called), given at start. In both themes, at a
 * desk's width and a phone's, the list and one set pass axe, never scroll the page sideways and
 * carry the label; a set that stopped on marked material shows none of its alternatives; the
 * page only reads, from the two concept routes, and nothing leaves the origin.
 */

const CHECKOUT = fileURLToPath(new URL("../..", import.meta.url));
const WIDTHS = [1440, 390] as const;
const LABEL = "Shown, not measured; choosing one is not built";
const STOPPED = "Stopped: a person must mark the version";

let folder = "";
let started: Started;

test.beforeAll(async () => {
  test.setTimeout(180_000);
  folder = mkdtempSync(join(tmpdir(), "physgate-ui-e2e-concepts-"));
  mkdirSync(join(folder, "runs"), { mode: 0o700 });
  mkdirSync(join(folder, "knowledge"), { mode: 0o700 });
  // The sets, made as the command makes one, over the stand-in binary of its own tests.
  execFileSync("uv", ["run", "python", "tests/ui_concepts_rig.py", folder], { cwd: CHECKOUT });
  started = await serve(join(folder, "runs"), join(folder, "knowledge"), [
    "--concepts",
    join(folder, "concepts"),
  ]);
});

test.afterAll(async () => {
  test.setTimeout(60_000);
  await stopServers(folder);
});

/** Every request the page made, by method and path. */
function requests(page: Page): [string, string][] {
  const seen: [string, string][] = [];
  page.on("request", (request) => {
    seen.push([request.method(), new URL(request.url()).pathname]);
  });
  return seen;
}

async function settle(page: Page) {
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0, { timeout: 30_000 });
}

async function open(page: Page, theme: string, width: number, set: string | null = null) {
  await page.setViewportSize({ width, height: 900 });
  const query = set === null ? "" : `?set=${set}`;
  await page.goto(`${started.url}?theme=${theme}#/concept/alternatives${query}`);
  await settle(page);
  await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
  await expect(page.locator(".pg-page-title")).toHaveText("Concepts");
}

/** The page passes axe, does not scroll sideways, names no command and carries the label. */
async function holds(page: Page, where: string) {
  await expect(page.locator(".pg-concepts-label").first(), where).toBeVisible();
  await expect(page.locator(".pg-concepts-label").first()).toContainText(LABEL);
  const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(
    axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`),
    where,
  ).toEqual([]);
  const sideways = await page.evaluate(() => {
    const root = document.scrollingElement;
    const content = document.querySelector(".pg-content");
    return [root, content].filter((el) => el !== null && el.scrollWidth > el.clientWidth + 1)
      .length;
  });
  expect(sideways, `${where}: the page scrolls sideways`).toBe(0);
  await namesNoCommand(page, where);
}

for (const theme of THEMES) {
  for (const width of WIDTHS) {
    const at = `${theme}, ${String(width)}`;

    test(`the list of sets, and one set's alternatives side by side (${at})`, async ({ page }) => {
      const seen = await watch(page, local(started.url));
      const asked = requests(page);
      await open(page, theme, width);
      const sets = page.locator('table[aria-label="Sets"]');
      await expect(sets.locator("tbody tr")).toHaveCount(6);
      await expect(sets).toContainText("This set could not be shown");
      await expect(sets).toContainText(STOPPED);
      await holds(page, `the list (${at})`);
      expect(await hitAreasShort(page, ".pg-concepts-open")).toEqual([]);

      await page.getByRole("link", { name: "Open balancer-integrated" }).click();
      await settle(page);
      const side = page.locator('table[aria-label="Alternatives side by side"]');
      await expect(side.locator("thead th")).toHaveText([
        "What the record states",
        "Alternative 1",
        "Alternative 2",
        "Alternative 3",
      ]);
      await expect(side).toContainText("Call failed");
      await expect(side.locator('[data-status-kind="concept-failed"]')).toHaveCount(1);
      await expect(page.locator('table[aria-label="Requirement coverage"] tbody tr')).toHaveCount(
        3,
      );
      await expect(page.locator('section[aria-label="Set balancer-integrated"]')).toContainText(
        "names sessions; not a reproducibility seed",
      );
      // Every figure is a value with its unit, in the record's own digits, and names its set.
      for (const q of await styles(page, ".pg-concepts .pg-quantity", ["font-variant-numeric"]))
        expect(q["font-variant-numeric"]).toContain("tabular-nums");
      const unsourced = await page
        .locator(".pg-concepts .pg-quantity")
        .evaluateAll((all) => all.filter((el) => el.closest("[data-source]") === null).length);
      expect(unsourced).toBe(0);
      // A call that failed is a neutral state, never drawn as a verdict.
      await expect(page.locator(".pg-concepts [class*='pg-verdict']")).toHaveCount(0);
      await holds(page, `one set (${at})`);

      // Nothing on the page decides: no button but a fingerprint's toggle, no field, no form.
      const controls = await page
        .locator(".pg-concepts button")
        .evaluateAll((all) => [...new Set(all.map((el) => el.textContent.trim()))]);
      expect(controls).toEqual(["Fingerprint"]);
      await expect(page.locator(".pg-concepts form, .pg-concepts input")).toHaveCount(0);

      // The page only read, and of this screen's routes only the two.
      expect(asked.filter(([method]) => method !== "GET")).toEqual([]);
      expect([...seen.api].filter((path) => path.startsWith("/api/concepts")).sort()).toEqual([
        "/api/concepts",
        "/api/concepts/balancer-integrated",
      ]);
      expect(seen.outbound).toEqual([]);
      expect(await cspViolations(page)).toEqual([]);
    });

    test(`a set that stopped on marked material shows none of its alternatives (${at})`, async ({
      page,
    }) => {
      const seen = await watch(page, local(started.url));
      await open(page, theme, width, "balancer-stopped");
      const head = page.locator('section[aria-label="Set balancer-stopped"]');
      await expect(head).toContainText(`2 calls recorded. ${STOPPED}.`);
      await expect(page.locator(".pg-concepts")).toContainText(
        "none of this set's alternatives is shown",
      );
      await expect(page.locator('table[aria-label="Alternatives side by side"]')).toHaveCount(0);
      await expect(page.locator('table[aria-label="Requirement coverage"]')).toHaveCount(0);
      await expect(page.locator(".pg-concepts .pg-quantity")).toHaveCount(0);
      await holds(page, `a stopped set (${at})`);
      expect(seen.outbound).toEqual([]);
    });
  }
}

test("a set made without the integration role says its coverage is not shown", async ({ page }) => {
  await watch(page, local(started.url));
  await open(page, "light", 1440, "balancer-plain");
  const coverage = page.locator('section[aria-label="Requirement coverage"]');
  await expect(coverage).toContainText("Not shown. This set was made without the integration role");
  await expect(coverage.locator("table")).toHaveCount(0);
  await expect(page.locator('table[aria-label="Alternatives side by side"]')).toContainText(
    "Not reported",
  );
  await holds(page, "a set without coverage");
});

test("a folder the server refuses is said so, whole, under the label", async ({ page }) => {
  await watch(page, local(started.url));
  await open(page, "light", 1440, "balancer-doctored");
  const refused = page.locator('.pg-concepts [role="alert"]');
  await expect(refused).toContainText("This set could not be shown");
  await expect(refused).toContainText("plan_sha256 is the digest of the plan recorded beside it");
  await expect(page.locator('table[aria-label="Alternatives side by side"]')).toHaveCount(0);
  await expect(page.locator(".pg-concepts-label").first()).toContainText(LABEL);
});
