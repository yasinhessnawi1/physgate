// @vitest-environment happy-dom
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { RunConfig } from "../../api/records";
import { gateCheck, type GateCheck } from "../../api/run";
import type { GateMode } from "../../design/components/verdict/GateMode";
import { Tally } from "../../design/components/verdict/Tally";
import { tallyOfChecks } from "../../design/tally";
import { CheckCards, CheckHeadline, ChecksTable, headlineOf, kept } from "./ChecksTable";
import { PairedBody } from "./PairedRun";
import { pairable } from "./pairing";

const SOURCE = { id: "run r-1", commit: "0123456789abcdef" };
const NAMES = new Map([["s1", "Subtask 1"]]);

function check(
  outcome: GateCheck["outcome"],
  mode: "on" | "observe",
  extra: Partial<GateCheck> = {},
): GateCheck {
  return {
    seq: 11,
    subtask: "s1",
    attempt: 1,
    name: "magnitude",
    check: 2,
    ts: null,
    scope: "subtask",
    mode,
    outcome,
    blocking: outcome !== "warn",
    value: outcome === "fail" || outcome === "warn" ? { value: 5, unit: "W" } : null,
    node: outcome === "pass" ? null : "electrical.drive",
    evaluated: outcome === "pass" ? 2 : null,
    reviewerHadPassed: null,
    expected: outcome === "fail" ? "at most 10 W" : null,
    message:
      outcome === "unchecked"
        ? "mass, power_draw of electrical.drive have no sourced range for their domain"
        : "found",
    details: {
      form: outcome,
      evaluated: outcome === "pass" ? 2 : null,
      quantities: outcome === "unchecked" ? ["mass", "power_draw"] : [],
      low: null,
      high: null,
    },
    ...extra,
  };
}

function every(mode: "on" | "observe"): GateCheck[] {
  return [
    check("pass", mode),
    check("pass", mode, {
      name: "equilibrium",
      evaluated: 0,
      details: { form: "pass", evaluated: 0, quantities: [], low: null, high: null },
    }),
    check("fail", mode),
    check("warn", mode),
    check("unchecked", mode),
    check("unchecked", mode),
  ];
}

const table = (checks: GateCheck[]) =>
  renderToStaticMarkup(<ChecksTable checks={checks} names={NAMES} source={SOURCE} />);

describe("unchecked is its own category", () => {
  it("is counted after the separator and never inside the evaluated", () => {
    const html = renderToStaticMarkup(<Tally {...tallyOfChecks(every("on"))} />);
    const [evaluated = "", after = ""] = html.split("pg-tally-sep");
    expect(evaluated).toContain('data-evaluated="4"');
    expect(evaluated).not.toContain("verdict-unchecked");
    expect(after).toContain("verdict-unchecked");
    expect(after).toContain('<span class="pg-tally-n">2</span>');
  });

  it("never reads as a pass, and says why it was left unchecked", () => {
    const html = table([check("unchecked", "on")]);
    expect(html).not.toContain("verdict-pass");
    expect(html).toContain("Mass, power_draw of electrical.drive have no sourced range");
    // The names the gate left unchecked are in words, each kept whole on its line.
    expect(html.replace(/<[^>]+>/g, "")).toContain("left unchecked: Mass, Power draw");
    expect(html).not.toContain("power_draw</span>");
    expect(html).toMatch(/<span class="pg-unchecked-name">Power draw<\/span>/);
    expect(html).not.toMatch(/evaluated/);
  });

  it("a pass over nothing says so", () => {
    const html = table(every("on"));
    expect(html).toContain("0 evaluated · a pass over nothing");
    expect(html).toContain('<span class="pg-count">2</span> evaluated');
    expect(renderToStaticMarkup(<Tally {...tallyOfChecks(every("on"))} />)).toMatch(
      /<span class="pg-tally-n">1<\/span> pass over nothing/,
    );
  });

  it("a filter keeps what it names and nothing else", () => {
    expect(kept(every("on"), "unchecked")).toHaveLength(2);
    expect(kept(every("on"), "not-passed")).toHaveLength(4);
    expect(kept(every("on"), "all")).toHaveLength(6);
    // Problems are what failed or warned: never an unchecked value, never a pass.
    expect(kept(every("on"), "problems").map((c) => c.outcome)).toEqual(["fail", "warn"]);
    expect(kept(every("on"), "all", "equilibrium")).toHaveLength(1);
    expect(kept(every("on"), "problems", "equilibrium")).toHaveLength(0);
  });
});

describe("every gate figure shows its mode", () => {
  it("under on a fail is a filled fail", () => {
    expect(table(every("on"))).toContain("pg-verdict-fail");
  });

  it("under observe nothing is a filled pass, fail or warn", () => {
    const html = table(every("observe"));
    expect(html).toContain("Would fail · not enforced");
    expect(html).not.toMatch(/verdict-(pass|fail|warn)/);
  });

  it("each row leads with the check in words; its id and the reviewer's answer are in its fold", () => {
    const html = table([check("fail", "on")]);
    expect(html.indexOf("Plausible value check")).toBeLessThan(html.indexOf("check 2 · seq 11"));
    expect(html).toContain("Subtask 1 · try 1");
    const host = document.createElement("div");
    host.innerHTML = html;
    const fold = host.querySelector("td details");
    expect(fold?.textContent).toContain("check 2 · seq 11");
    expect(fold?.textContent).toContain("No pass or fail from a reviewer is recorded.");
    // A failed check's fold is open: what the gate wrote about a failure is never hidden.
    expect(fold?.hasAttribute("open")).toBe(true);
    // The outcome is never in a fold.
    expect(host.querySelector("td details .pg-verdict-fail")).toBeNull();
    expect(host.querySelector("td .pg-verdict-fail")).not.toBeNull();
    expect(html).not.toContain("Reviewer approved before the gate?");
  });

  it("a row that did not fail keeps what the gate wrote one click away", () => {
    const host = document.createElement("div");
    host.innerHTML = table([check("unchecked", "on")]);
    const fold = host.querySelector("td details");
    expect(fold?.hasAttribute("open")).toBe(false);
    expect(fold?.querySelector("summary")?.textContent).toBe("What the gate wrote");
    expect(host.querySelector("td details .pg-verdict-unchecked")).toBeNull();
  });
});

describe("the firmware timing budget is the gate's ninth check", () => {
  /** A timing warning as the run's gate-check route serves it. */
  const served = {
    event: {
      seq: 12,
      subtask_id: "s1",
      attempt: 1,
      name: "timing",
      check: 9,
      ts: "2026-12-01T10:00:00.000000Z",
      scope: "module",
      gate_mode: "on",
      outcome: "warn",
      blocking: false,
      value: { value: 0.0005, unit: "s" },
      node: "firmware.build_result",
      evaluated: null,
      reviewer_had_passed: null,
    },
    expected:
      "computation_delay(firmware.build_result) <= computation_delay_budget(firmware.loop_timing)",
    message:
      "the timing rule delay_within_budget does not hold at firmware.build_result: 0.0025 s <= 0.002 s is false, by 0.0005 s",
    details: {
      form: "timing",
      rule: "delay_within_budget",
      evaluated: 1,
      left: { value: 0.0025, unit: "s" },
      right: { value: 0.002, unit: "s" },
    },
  };

  it("the reader takes a record of check 9 as it takes the other eight", () => {
    const read = gateCheck(served);
    expect([read.name, read.check, read.outcome, read.blocking]).toEqual([
      "timing",
      9,
      "warn",
      false,
    ]);
    expect(read.details.form).toBe("timing");
    expect(read.details.evaluated).toBe(1);
  });

  it("the reader still refuses a check name the gate does not have", () => {
    expect(() => gateCheck({ ...served, event: { ...served.event, name: "schedule" } })).toThrow();
  });

  it("the table shows it in words, with its number, as a warning and never a fail", () => {
    const html = table([gateCheck(served)]);
    expect(html).toContain("Firmware timing budget check");
    expect(html.indexOf("Firmware timing budget check")).toBeLessThan(
      html.indexOf("check 9 · seq 12"),
    );
    expect(html).toContain("The timing rule delay_within_budget does not hold");
    expect(html).not.toContain("pg-verdict-fail");
  });

  it("a pass of one rule over its own count reads as any pass does", () => {
    const pass = gateCheck({
      ...served,
      event: { ...served.event, outcome: "pass", value: null, node: null, evaluated: 2 },
      expected: null,
      message: "the timing rule delay_within_budget found nothing wrong (2 evaluated)",
      details: { form: "pass", evaluated: 2, rule: "delay_within_budget" },
    });
    const html = table([pass]);
    expect(html).toContain("Firmware timing budget check");
    expect(html).toContain('<span class="pg-count">2</span> evaluated');
  });
});

describe("a run is read against another only of the same brief and seed", () => {
  function config(runId: string, gateMode: GateMode, brief = "a", seed = 7): RunConfig {
    return {
      manifestId: "m",
      runId,
      gateMode,
      harnessCommit: null,
      auth: "api_key",
      briefSha256: brief,
      seed,
      roleModels: {},
      decompositionModel: null,
      reviewerModels: {},
      osLayer: null,
      repairBudget: null,
    };
  }
  const chosen = config("on", "on");
  const all = new Map([
    ["0/on", chosen],
    ["0/observe", config("observe", "observe")],
    ["0/off", config("off", "off")],
    ["0/other-brief", config("ob", "observe", "b")],
    ["0/other-seed", config("os", "observe", "a", 8)],
    ["0/same-mode", config("sm", "on")],
  ]);

  it("offers the same brief and seed in another mode, and nothing else", () => {
    expect(pairable(chosen, all).map(([key]) => key)).toEqual(["0/observe", "0/off"]);
  });

  it("an observe run's counts and outcomes are would-be, never a filled verdict", () => {
    const html = renderToStaticMarkup(
      <PairedBody
        label="Run 1 Oct, 10:00"
        config={config("observe", "observe")}
        checks={every("observe")}
      />,
    );
    expect(html).toContain("Observe · not gated");
    expect(html).toContain("Would fail");
    expect(html).not.toMatch(/verdict-(pass|fail|warn)/);
  });

  it("a gated run's are filled, and a gate-off run shows no result", () => {
    expect(
      renderToStaticMarkup(<PairedBody label="Run" config={chosen} checks={every("on")} />),
    ).toContain("verdict-fail");
    const off = renderToStaticMarkup(
      <PairedBody label="Run" config={config("off", "off")} checks={[]} />,
    );
    expect(off).toContain("pg-gate-off");
    expect(off).toContain("The gate did not run");
  });
});

describe("the headline and the cards read the run's checks in figures", () => {
  it("counts the passes on a real value apart from the passes over nothing", () => {
    expect(headlineOf(every("on"))).toEqual({
      passedOnValues: 1,
      nothingToCheck: 1,
      failed: 1,
      warned: 1,
      unchecked: 2,
    });
    const text = renderToStaticMarkup(
      <CheckHeadline checks={every("on")} observed={false} partial={false} />,
    ).replace(/<[^>]+>/g, "");
    expect(text).toContain("1 passed on real values");
    expect(text).toContain("1 failed");
    expect(text).toContain("1 warned");
    expect(text).toContain("2 not checked");
    // The record does not say in a field which of the two it is, so neither is claimed alone.
    expect(text).toMatch(/no rule for them yet, or a value the rule\s+needs is missing/);
  });

  it("under observe says a failure was not enforced, and draws no filled verdict", () => {
    const html = renderToStaticMarkup(
      <>
        <CheckHeadline checks={every("observe")} observed partial={false} />
        <CheckCards checks={every("observe")} observed chosen={null} onChoose={() => undefined} />
      </>,
    );
    expect(html.replace(/<[^>]+>/g, "")).toContain("1 would have failed (not enforced)");
    expect(html).not.toMatch(/verdict-(pass|fail|warn)/);
    expect(html).not.toContain("pg-headline-fail");
    expect(html).not.toContain("pg-bar-fail");
  });

  it("while the run goes, says the figures are so far", () => {
    expect(
      renderToStaticMarkup(<CheckHeadline checks={every("on")} observed={false} partial />),
    ).toContain("so far");
  });

  it("draws one card per kind of check recorded, each with its short name and bar", () => {
    const html = renderToStaticMarkup(
      <CheckCards
        checks={every("on")}
        observed={false}
        chosen="magnitude"
        onChoose={() => undefined}
      />,
    );
    const host = document.createElement("div");
    host.innerHTML = html;
    const cards = [...host.querySelectorAll(".pg-check-card")];
    expect(cards.map((c) => c.querySelector(".pg-check-card-head")?.textContent)).toEqual([
      "Plausible values",
      "Static balance",
    ]);
    expect(cards[0]?.getAttribute("aria-pressed")).toBe("true");
    expect(cards[0]?.querySelector(".pg-bar-fail")).not.toBeNull();
    expect(cards[0]?.textContent).toContain("2 did not pass");
    expect(cards[1]?.textContent).toContain("1 nothing to check");
    // A kind whose only pass looked at nothing shows no tick: nothing was shown to be right.
    expect(cards[1]?.querySelector(".pg-check-card-figure.pg-headline-pass")).toBeNull();
    expect(cards[1]?.querySelector(".pg-check-card-figure.pg-headline-quiet")).not.toBeNull();
  });
});
