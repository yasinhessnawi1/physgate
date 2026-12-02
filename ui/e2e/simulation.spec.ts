import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

import {
  bindingStylesHold,
  cspViolations,
  hitAreasShort,
  namesNoCommand,
  saysNoMoreThanTheRecord,
  THEMES,
  watch,
  type Watch,
} from "./support";

/**
 * The Simulation screen end to end: the real server over runs whose control sessions recorded
 * their step, their loop's frequency response and their edge runs through the real loop, each
 * record collected and sealed by the real collector and judged by the real gate. In both themes
 * and at both widths the screen passes axe, scrolls nowhere sideways but inside a plot's own data
 * region, leads every row and heading with words, keeps every value whole with its unit and its
 * source, draws no what-if for a run with no export beside it and nothing that acts, asks the
 * server only for its own routes and the run's, and makes no outbound request. Then each fixture
 * run shows its own case: a broken seal, an attempt refused before the gate, a failing range,
 * observe, off, a retried session, a record at the sample bound, and the node links both ways.
 * The one run with a whole-design export beside it shows the what-if form: a what-if is asked
 * for by a read, drawn in its own section under the server's label, and never among the records.
 */

const WIDTHS = [1440, 1280] as const;
const S1 = "s1-af41ca";

/**
 * The routes this screen may read: the run list, the run's own, its three series routes, and
 * the two what-if reads (the form, and one what-if whose changes are one path segment).
 */
const ROUTES: readonly RegExp[] = [
  /^\/api\/runs$/,
  /^\/api\/runs\/0\/[^/]+\/events$/,
  // The queue is read for an ended run, to say how it ended at the top of the screen.
  /^\/api\/runs\/0\/[^/]+\/(config|status|queue)$/,
  /^\/api\/runs\/0\/[^/]+\/series$/,
  /^\/api\/runs\/0\/[^/]+\/series\/[A-Za-z0-9][A-Za-z0-9_-]*\/[1-9]$/,
  /^\/api\/runs\/0\/[^/]+\/series\/[A-Za-z0-9][A-Za-z0-9_-]*\/[1-9]\/[a-z][a-z0-9_]*$/,
  /^\/api\/runs\/0\/[^/]+\/what-if$/,
  // The changes as the browser sends them: `=` and `,` percent-encoded, one segment.
  /^\/api\/runs\/0\/[^/]+\/what-if\/[a-z][a-z0-9_]*%3D[0-9A-Za-z_.+%-]+$/,
];

/** The paths a page asked for that are not this screen's routes. */
function unlisted(paths: Iterable<string>): string[] {
  return [...paths].filter((path) => !ROUTES.some((route) => route.test(path)));
}

/** A record id, a hex digest, a run id or a dotted key: never what leads. */
const AN_ID =
  /^([a-z][a-z0-9]*_[a-z0-9_]+$|[0-9a-f]{7,64}\b|run-\d+|[a-z][a-z0-9_]*(\.[a-z0-9_]+)+)/;

async function idsLead(page: Page, selector: string): Promise<string[]> {
  const firsts = await page.locator(selector).evaluateAll((all) =>
    all.map((el) => {
      const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      let node = walker.nextNode();
      while (node !== null && (node.textContent ?? "").trim() === "") node = walker.nextNode();
      return (node?.textContent ?? "").trim();
    }),
  );
  expect(firsts.length, `nothing matches ${selector}`).toBeGreaterThan(0);
  return firsts.filter((text) => AN_ID.test(text));
}

async function settle(page: Page) {
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0, { timeout: 60_000 });
}

async function open(page: Page, run: string, query = "", theme = "light", width = 1440) {
  await page.setViewportSize({ width, height: 900 });
  await page.goto(`/?theme=${theme}#/simulation/series?run=0/${run}${query}`);
  await settle(page);
  await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
  await expect(page.locator(".pg-page-title")).toHaveText("Simulation");
}

/** The part of the attempt route's answer the summary test reads. */
interface AttemptAnswer {
  readonly records: readonly {
    readonly record_id: string;
    readonly x: { readonly samples: number };
    readonly traces: readonly {
      readonly samples: number;
      readonly largest: number;
      readonly last: number;
    }[];
  }[];
}

/** The picker: the area's task, its list of simulations and its tries. */
const picker = (page: Page) => page.locator('nav[aria-label="Simulation"]');
const list = (page: Page) => page.locator(".pg-sim-select select");

/** Chooses the simulation whose name holds ``words`` from the list, as a person would. */
async function choose(page: Page, words: string) {
  const value = await list(page)
    .locator("option", { hasText: words })
    .first()
    .getAttribute("value");
  expect(value, `a simulation named with "${words}"`).not.toBeNull();
  await list(page).selectOption(value ?? "");
  await settle(page);
}

/** Opens a chart's fold of numbers and every sample. */
async function openNumbers(figure: ReturnType<Page["locator"]>) {
  await figure.locator("details.pg-plot-numbers > summary").click();
}

/** Shows the chosen task's earlier tries. */
async function showTries(page: Page) {
  await page.getByLabel("Show earlier tries").check();
}

/** Opens the fold that holds what the gate said about the values read off a record. */
async function openGate(page: Page) {
  await page.locator("details.pg-sim-gate-fold > summary").click();
}
const table = (page: Page) =>
  page.locator('table[aria-label="What was read off a record, and what the gate said"]');
const row = (page: Page, quantity: string) =>
  table(page).locator("tbody tr", { hasText: quantity });

/** The what-if section: drawn only for a run with a whole-design export beside it. */
const whatIf = (page: Page) => page.locator("section.pg-wi");
/** Every element that marks a what-if. */
const WHAT_IF_MARKS = ".pg-whatif, .pg-banner-whatif, .pg-plot-whatif, .pg-quantity-whatif";
/** The label every what-if is shown under, exactly as the server writes it. */
const WHAT_IF_LABEL =
  "WHAT-IF: a harness model run again with changed parameters. Not a result of the design, and not a record of the run.";

/**
 * Nothing scrolls sideways: not the page, the content, the picker, the record or the table of what
 * was read off a record. A plot's own data region may, and takes the keyboard for it.
 */
async function noSidewaysScroll(page: Page) {
  const wide = await page.evaluate(() => {
    const found: string[] = [];
    const root = document.scrollingElement;
    if (root !== null && root.scrollWidth > root.clientWidth + 1) found.push("the page");
    for (const el of document.querySelectorAll<HTMLElement>(
      ".pg-content, .pg-sim, .pg-sim-picker, .pg-sim-main, .pg-sim-record, .pg-sim-bound .pg-table-wrap, .pg-wi, .pg-wi-result",
    ))
      if (el.scrollWidth > el.clientWidth + 1) found.push(el.className);
    return found;
  });
  expect(wide).toEqual([]);
}

/**
 * What the screen holds to, in every theme and at every width. ``asked`` is whether a what-if
 * was asked for on this page: without one the page holds no what-if element at all, and with one
 * every such element lies inside the what-if section.
 */
async function holds(page: Page, seen: Watch, where: string, asked = false) {
  await expect(page.locator('main [role="alert"]')).toHaveCount(0);
  const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(
    axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`),
    where,
  ).toEqual([]);
  await noSidewaysScroll(page);
  // Every value carries its unit and sits inside a figure that names its source.
  const unsourced = await page
    .locator(".pg-quantity")
    .evaluateAll((all) =>
      all.filter((q) => q.closest("[data-source]") === null).map((q) => q.textContent),
    );
  expect(unsourced, where).toEqual([]);
  expect(
    await hitAreasShort(
      page,
      ".pg-btn, .pg-run-link, .pg-seg button, .pg-sim-area, .pg-sim-task, .pg-sim-attempt, .pg-chart-thumb, .pg-wi-pick",
    ),
    where,
  ).toEqual([]);
  // Labels lead: every area tab, every simulation in the list, plot title and table row.
  for (const selector of [
    ".pg-sim-area",
    ".pg-sim-select option",
    ".pg-plot-title",
    'table[aria-label="What was read off a record, and what the gate said"] tbody tr',
    // The what-if's own rows, where one was asked for.
    ...(asked
      ? [".pg-wi-option", ".pg-wi-changed", ".pg-wi-key", "table.pg-wi-numbers tbody tr"]
      : []),
  ])
    expect(await idsLead(page, selector), `${where}: ${selector}`).toEqual([]);
  // The chart is hidden from assistive tech, which reads the summary and the table instead.
  const plots = await page.locator("figure.pg-plot").count();
  expect(plots).toBeGreaterThan(0);
  await expect(page.locator('figure.pg-plot .pg-plot-canvas[aria-hidden="true"]')).toHaveCount(
    plots,
  );
  await expect(page.locator("figure.pg-plot .pg-plot-summary")).toHaveCount(plots);
  // No what-if where none was asked for; where one was, nothing of it outside its own section.
  if (asked) {
    const outside = await page
      .locator(WHAT_IF_MARKS)
      .evaluateAll((all) => all.filter((el) => el.closest("section.pg-wi") === null).length);
    expect(outside, where).toBe(0);
  } else {
    await expect(page.locator(WHAT_IF_MARKS)).toHaveCount(0);
    await expect(page.locator(".pg-wi-result")).toHaveCount(0);
  }
  // Nothing that acts.
  await expect(page.locator(".pg-btn-act")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Run as/ })).toHaveCount(0);
  expect(seen.outbound, where).toEqual([]);
  expect(await cspViolations(page), where).toEqual([]);
  expect(unlisted(seen.api), where).toEqual([]);
  await saysNoMoreThanTheRecord(page, where);
  await namesNoCommand(page, where);
  const evidence = process.env.PHYSGATE_UI_SCREENSHOTS;
  if (evidence !== undefined)
    await page.screenshot({ path: `${evidence}/simulation-${where}.png` });
}

for (const theme of THEMES) {
  for (const width of WIDTHS) {
    test(`a recorded run: areas, picker, one chart and the table, held to the screen's rules (${theme}, ${String(width)})`, async ({
      page,
    }) => {
      const seen = await watch(page);
      await open(page, "run-series", "", theme, width);
      // It opens on the first area that sealed a record, at its merged attempt.
      await expect(page.locator('.pg-sim-area[aria-current="page"]')).toHaveText("Control");
      // Its one try is the merged one, so no switch for earlier tries is offered.
      await expect(page.getByLabel("Show earlier tries")).toHaveCount(0);
      await expect
        .poll(() =>
          list(page)
            .locator("optgroup")
            .evaluateAll((all) => all.map((g) => g.getAttribute("label"))),
        )
        .toEqual(["Edge runs", "Frequency response", "Step"]);
      // One chart at a time: a single figure, whatever the record holds.
      await expect(page.locator("main figure.pg-plot")).toHaveCount(1);
      await expect(page.locator(".pg-sim-record-head")).toContainText("titled by the control role");
      await bindingStylesHold(page);
      await holds(page, seen, `run-series-${theme}-${String(width)}`);
    });
  }
}

test("each plot's summary holds the attempt's own numbers, and its data every row with units", async ({
  page,
}) => {
  const seen = await watch(page);
  await open(page, "run-series", `&subtask=${S1}&attempt=1&record=step_nominal`);
  const figure = page.locator("figure.pg-plot").first();
  await expect(figure.locator(".pg-plot-title")).toHaveText("Position and error");
  const summary = (await figure.locator(".pg-plot-summary").textContent()) ?? "";
  // The summary's numbers are the attempt route's summary of the same record, unrounded.
  const answer = await page.evaluate(async (path) => {
    const response = await fetch(path);
    return (await response.json()) as AttemptAnswer;
  }, `/api/runs/0/run-series/series/${S1}/1`);
  const step = answer.records.find((r) => r.record_id === "step_nominal");
  expect(step).toBeDefined();
  for (const trace of step?.traces ?? []) {
    expect(summary).toContain(`${String(trace.samples)} samples`);
    expect(summary).toContain(`largest ${String(trace.largest)} m`);
    expect(summary).toContain(`last ${String(trace.last)} m`);
  }
  // Each series has its own colour: the legend's swatches differ.
  const swatches = await figure
    .locator(".pg-plot-legend .pg-plot-swatch")
    .evaluateAll((all) => all.map((s) => getComputedStyle(s).borderTopColor));
  expect(swatches).toHaveLength(2);
  expect(new Set(swatches).size).toBe(2);
  await openNumbers(figure);
  const data = figure.locator("table.pg-plot-table");
  await expect(data.locator("thead th")).toHaveText(["Time [s]", "Position [m]", "Error [m]"]);
  const samples = Number(step?.x.samples);
  await expect(figure).toContainText(`Rows 1–500 of ${String(samples)}`);
  let rows = await data.locator("tbody tr").count();
  while (await figure.getByRole("button", { name: "Next rows" }).isEnabled()) {
    await figure.getByRole("button", { name: "Next rows" }).click();
    rows += await data.locator("tbody tr").count();
  }
  expect(rows).toBe(samples);
  // The data region takes the keyboard, so a wide table can be scrolled without a pointer.
  await expect(figure.locator('[role="region"]')).toHaveAttribute("tabindex", "0");
  expect(seen.outbound).toEqual([]);
});

test("a loop is drawn as its magnitude and phase in the units recorded, never converted", async ({
  page,
}) => {
  await watch(page);
  await open(page, "run-series", `&subtask=${S1}&attempt=1&record=loop_nominal`);
  await expect(page.locator('main [role="tab"]')).toHaveText(["Loop magnitude", "Loop phase"]);
  await expect(page.locator("figure.pg-plot .pg-plot-title")).toHaveText(["Loop magnitude"]);
  await page.locator('main [role="tab"]', { hasText: "Loop phase" }).click();
  await expect(page.locator("figure.pg-plot .pg-plot-title")).toHaveText(["Loop phase"]);
  const phase = page.locator("figure.pg-plot").first();
  await openNumbers(phase);
  await expect(phase.locator("table.pg-plot-table thead th")).toHaveText([
    "Angular frequency [rad/s]",
    "Loop phase [rad]",
  ]);
  await expect(page.locator("main")).not.toContainText("°");
});

test("a record changed after its session ended is a sentence in its place, and nothing of it is drawn", async ({
  page,
}) => {
  const seen = await watch(page);
  await open(page, "run-series-tampered");
  const broken = list(page).locator("option", { hasText: "Not what was sealed" });
  await expect(broken).toHaveCount(1);
  // The others still render.
  await expect(page.locator("figure.pg-plot").first()).toBeVisible();
  await choose(page, "Not what was sealed");
  const state = page.locator(".pg-sim-refused");
  await expect(state.locator("h2")).toHaveText(
    "This record changed after its session ended, so it is not shown.",
  );
  await expect(state).toContainText("sealed sha256");
  await expect(page.locator("figure.pg-plot")).toHaveCount(0);
  await expect(page.locator(".pg-plot-summary, .pg-sim-produced")).toHaveCount(0);
  await expect(page.locator(".pg-state-error")).toHaveCount(0);
  await expect(list(page).locator("option")).toHaveCount(6);
  expect(unlisted(seen.api)).toEqual([]);
  expect(seen.outbound).toEqual([]);
});

test("an attempt refused before the gate: the quantity could not be read off, and the gate did not run", async ({
  page,
}) => {
  await watch(page);
  await open(page, "run-series-refused");
  // With no choice, the merged attempt of the first subtask; its earlier tries one switch away.
  await showTries(page);
  await expect(picker(page).locator('.pg-sim-attempt[aria-current="true"]')).toContainText("Try 3");
  await expect(picker(page).locator(".pg-sim-attempt").nth(1)).toContainText(
    "Refused before the gate",
  );
  await open(page, "run-series-refused", `&subtask=${S1}&attempt=2`);
  await expect(page.locator("main")).toContainText("This attempt left no sealed record.");
  const phase = row(page, "Phase margin");
  await expect(phase).toContainText("Could not be read off the record");
  await expect(phase).toContainText("loop_nominal");
  await expect(phase).toContainText("The gate did not run: the attempt was refused before it.");
  await expect(phase.locator('[class*="pg-verdict"]')).toHaveCount(0);
});

test("the gate column: a failing range, an unchecked record and a quantity no gate record names", async ({
  page,
}) => {
  await watch(page);
  await open(page, "run-series-refused", `&subtask=${S1}&attempt=1`);
  const peak = row(page, "Step peak");
  await expect(peak.locator(".pg-verdict-fail")).toHaveCount(1);
  await expect(peak).toContainText("0.1");
  await expect(peak).toContainText(/check 2 · seq \d+/);
  await expect(row(page, "Phase margin").locator(".pg-verdict-unchecked")).toHaveCount(1);
  await open(page, "run-series", `&subtask=${S1}&attempt=1`);
  const named = row(page, "Step peak");
  await expect(named).toContainText("No gate record of this attempt names this quantity.");
  await expect(named.locator('[class*="pg-verdict"], .pg-badge')).toHaveCount(0);
});

test("under observe a failing range would fail and is not enforced; with the gate off it did not run", async ({
  page,
}) => {
  await watch(page);
  await open(page, "run-series-observe", `&subtask=${S1}&attempt=1`);
  const peak = row(page, "Step peak");
  await expect(peak).toContainText("Would fail · not enforced");
  await expect(table(page).locator(".pg-verdict-fail")).toHaveCount(0);
  await open(page, "run-series-off", `&subtask=${S1}&attempt=1`);
  const cells = table(page).locator("tbody tr");
  const n = await cells.count();
  expect(n).toBeGreaterThan(0);
  for (let i = 0; i < n; i += 1) await expect(cells.nth(i)).toContainText("The gate did not run.");
  await expect(table(page).locator('[class*="pg-verdict"]')).toHaveCount(0);
});

test("a retried session: what it recorded again is superseded, what it left is set aside with a reason", async ({
  page,
}) => {
  await watch(page);
  await open(page, "run-series-retried", `&subtask=${S1}&attempt=1`);
  const superseded = page.locator("details.pg-sim-fold", { hasText: "Superseded" });
  await superseded.locator("summary").click();
  await expect(superseded.locator("li")).toHaveCount(6);
  await expect(superseded).toContainText("the later one is shown");
  const aside = page.locator("details.pg-sim-fold", { hasText: "Set aside" });
  await aside.locator("summary").click();
  await expect(aside).toContainText("stray_notes.json");
  await expect(aside).toContainText(".half_written.tmp");
  await expect(aside).toContainText("Not sealed:");
});

test("a record at the sample bound pages its every row, and a frequency record that is no loop is one plot", async ({
  page,
}) => {
  await watch(page);
  await open(page, "run-series-large");
  await choose(page, "long run at the sample bound");
  const figure = page.locator("figure.pg-plot").first();
  await openNumbers(figure);
  await expect(figure).toContainText("Rows 1–500 of 100000");
  await figure.getByRole("button", { name: "Next rows" }).click();
  await expect(figure).toContainText("Rows 501–1000 of 100000");
  await choose(page, "gain sweep");
  await expect(page.locator("figure.pg-plot .pg-plot-title")).toHaveText(["Gain"]);
});

test("a run that recorded no simulation says so, with no command", async ({ page }) => {
  await watch(page);
  await open(page, "run-clean");
  await expect(page.locator(".pg-state-empty h2").first()).toHaveText(
    "This run recorded no simulations.",
  );
  await namesNoCommand(page, "run-clean");
});

test("the node links go both ways, and the keyboard reaches a record and moves focus into it", async ({
  page,
}) => {
  const seen = await watch(page);
  await open(page, "run-series", `&subtask=${S1}&attempt=1`);
  // Keyboard: the list of simulations takes focus; choosing one moves focus into the record.
  await list(page).focus();
  await choose(page, "gain 2.5");
  await expect(page.locator(".pg-sim-record-heading")).toBeFocused();
  // A row's node opens the design graph with that node selected.
  await openGate(page);
  await row(page, "Phase margin").locator("a.pg-sim-node").click();
  await expect(page.locator(".pg-page-title")).toHaveText("Design graph");
  await settle(page);
  const back = page.getByRole("link", { name: "Show the record it was read off" }).first();
  await expect(back).toBeVisible();
  await back.click();
  await settle(page);
  await expect(page.locator(".pg-page-title")).toHaveText("Simulation");
  await expect(page.locator(".pg-sim-record-heading")).toContainText("broken at the plant input");
  expect(seen.outbound).toEqual([]);
});

test("a run with no export beside it shows the route's sentence, and no form and no what-if element", async ({
  page,
}) => {
  const seen = await watch(page);
  await open(page, "run-series", `&subtask=${S1}&attempt=1`);
  await expect(page.locator('section[aria-label="This run\'s exported design"]')).toContainText(
    "No whole-design export lies beside this run",
  );
  await expect(whatIf(page)).toHaveCount(0);
  await expect(page.locator(`.pg-wi-form, .pg-wi-option, ${WHAT_IF_MARKS}`)).toHaveCount(0);
  await expect(page.locator(".pg-screen")).not.toContainText(/what-if/i);
  // Only the form was read: with no export there is nothing to ask a what-if of.
  expect([...seen.api].filter((path) => path.includes("/what-if"))).toEqual([
    "/api/runs/0/run-series/what-if",
  ]);
});

for (const theme of THEMES) {
  test(`a what-if on a run's exported design: asked for by a read, drawn in its own section under the server's label, never among the records (${theme})`, async ({
    page,
  }) => {
    const seen = await watch(page);
    const notReads: string[] = [];
    page.on("request", (request) => {
      if (request.method() !== "GET") notReads.push(`${request.method()} ${request.url()}`);
    });
    await open(page, "run-series-observe", `&subtask=${S1}&attempt=1`, theme);
    const section = whatIf(page);
    await expect(section.locator("h2")).toHaveText("What-if on this run's exported design");
    // The form alone holds no what-if element: nothing is one until one is asked for.
    await expect(page.locator(WHAT_IF_MARKS)).toHaveCount(0);
    // The picker has listed the attempt's records before they are counted.
    await expect(list(page).locator("option").first()).toBeAttached();
    await settle(page);
    const listed = await list(page).locator("option").count();
    expect(listed).toBeGreaterThan(0);

    // Pick the law's coefficient on the tilt, as exported -1.03529 1/rad, and give it -1.2.
    const option = section.locator('.pg-wi-option[data-parameter="k_theta"]');
    await expect(option.locator(".pg-quantity-value")).toHaveText("-1.03529");
    await expect(option.locator(".pg-quantity-unit")).toHaveText("1/rad");
    await option.locator('input[type="checkbox"]').check();
    await option.getByLabel("New value of k theta, in 1/rad").fill("-1.2");
    await section.getByRole("button", { name: "Compute this what-if" }).click();
    const result = section.locator(".pg-wi-result");
    await expect(result).toBeVisible({ timeout: 60_000 });
    await settle(page);

    // Under the server's label, as sent, with the marker and the words that it is no result.
    const answer = await page.evaluate(async (path) => {
      const response = await fetch(path);
      return (await response.json()) as { readonly label: string; readonly rests_on: string };
    }, "/api/runs/0/run-series-observe/what-if");
    expect(answer.label).toBe(WHAT_IF_LABEL);
    await expect(result.locator(".pg-banner-whatif .pg-banner-title")).toHaveText(WHAT_IF_LABEL);
    await expect(result.locator(".pg-whatif")).toHaveText("What-if");
    await expect(result).toContainText("what-if, not a result of the design");

    // One plot per trace, one at a time, each dashed as a what-if and drawn when chosen.
    const thumbs = result.locator('[role="tab"]');
    await expect(thumbs).toHaveText(["Tilt", "Ground speed", "Command"]);
    for (const title of ["Tilt", "Ground speed", "Command"]) {
      await thumbs.filter({ hasText: title }).click();
      const plots = result.locator("figure.pg-plot.pg-plot-whatif");
      await expect(plots.locator(".pg-plot-title")).toHaveText([title]);
      await expect(plots.locator(".pg-plot-canvas canvas")).toHaveCount(1);
    }
    await expect(result.locator("figure.pg-plot")).toHaveCount(1);

    // The changed parameter, from its exported value to the new one, each with its unit.
    const changed = result.locator(".pg-wi-changed");
    await expect(changed).toHaveCount(1);
    await expect(changed).toHaveAttribute("data-parameter", "k_theta");
    await expect(changed.locator(".pg-quantity-value")).toHaveText(["-1.03529", "-1.2"]);
    await expect(changed.locator(".pg-quantity-unit")).toHaveText(["1/rad", "1/rad"]);

    // What the base rests on, in full, and that the base is computed and not recorded.
    await expect(result.locator(".pg-wi-rests")).toHaveText(answer.rests_on);
    await expect(result).toContainText("The base is computed, not recorded");
    await expect(result.locator("table.pg-wi-numbers tbody tr")).toHaveCount(4);

    // The picker lists the run's records as before, and nothing of the what-if.
    await expect(list(page).locator("option")).toHaveCount(listed);
    await expect(picker(page)).not.toContainText(/what-if/i);
    await expect(picker(page).locator(WHAT_IF_MARKS)).toHaveCount(0);
    // Nothing of it is a verdict.
    await expect(section.locator('[class*="pg-verdict"]')).toHaveCount(0);

    await holds(page, seen, `run-series-observe-what-if-${theme}`, true);
    // Every request was a read, and the what-if was asked for at its own route.
    expect(notReads).toEqual([]);
    expect([...seen.api].filter((path) => path.includes("/what-if")).sort()).toEqual([
      "/api/runs/0/run-series-observe/what-if",
      "/api/runs/0/run-series-observe/what-if/k_theta%3D-1.2",
    ]);
  });
}

test("the route watch catches a path this screen does not read", async ({ page }) => {
  const seen = await watch(page);
  await open(page, "run-series");
  expect(unlisted(seen.api)).toEqual([]);
  await page.evaluate(async () => {
    await fetch("/api/runs/0/run-series/ledger");
  });
  await expect.poll(() => unlisted(seen.api)).toEqual(["/api/runs/0/run-series/ledger"]);
});
