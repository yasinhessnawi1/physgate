// @vitest-environment happy-dom
/** The Gate checks page over two runs' routes, as the server answers them. */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CHECK_WORDS, RELEASE_GROUP } from "../../words/checks";
import GateChecks from "./GateChecks";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

type Answer = readonly [number, unknown];
let settings: Record<string, unknown> = {};
/** The checks at the parts' release, by run; a run with no entry has none. */
let released: Record<string, readonly unknown[]> = {};
let refused = false;

const check = (name: string, number: number) => ({
  event: {
    seq: 10,
    subtask_id: "s1",
    attempt: 1,
    name,
    check: number,
    ts: null,
    scope: "subtask",
    gate_mode: "on",
    outcome: "fail",
    blocking: true,
    value: null,
    node: "electrical.drive",
    evaluated: null,
    reviewer_had_passed: null,
  },
  expected: null,
  message: `a ${name} failure`,
  details: { form: "fail" },
});
const FAILS: Record<string, unknown> = {
  a: [check("thermal", 7), check("magnitude", 2)],
  b: [check("magnitude", 2)],
  c: [],
};

function answer(path: string): Answer {
  if (path === "/api/runs")
    return [
      200,
      {
        runs: ["a", "b", "c"].map((name) => ({
          root: 0,
          name,
          run_id: name,
          manifest_id: "m",
          gate_mode: "on",
          os_layer: null,
        })),
      },
    ];
  const [, name = "", route = ""] = /^\/api\/runs\/0\/([abc])\/(.+)$/.exec(path) ?? [];
  if (route === "config")
    return [
      200,
      {
        manifest_id: "m",
        config: {
          run_id: name,
          gate_mode: "on",
          harness: { commit: null },
          auth: "api_key",
          // Two briefs, so neither run is offered beside the other.
          brief_sha256: name,
          seed: 7,
          models: { roles: {}, decomposition: null },
          os_layer: null,
          ...settings,
        },
      },
    ];
  if (route === "status")
    return [
      200,
      {
        next_step: { kind: "done", subtask_id: null },
        halted: null,
        owed_halt: null,
        completion: { owner: false, modules: [] },
      },
    ];
  if (route === "gate-checks")
    return [200, (FAILS[name] as unknown[]).map((c) => JSON.stringify(c)).join("\n")];
  if (route === "release-checks")
    return refused
      ? [500, { error: "the log could not be read" }]
      : [200, (released[name] ?? []).map((c) => JSON.stringify(c)).join("\n")];
  if (route === "events") return [200, ""];
  return [404, { error: "no route" }];
}

let root: Root | null = null;
let host: HTMLElement;

beforeEach(() => {
  settings = {};
  released = {};
  refused = false;
  vi.stubGlobal("fetch", (path: string) => {
    const [status, body] = answer(path);
    return Promise.resolve(
      new Response(typeof body === "string" ? body : JSON.stringify(body), { status }),
    );
  });
  host = document.createElement("main");
  document.body.append(host);
  root = createRoot(host);
});
afterEach(() => {
  act(() => {
    root?.unmount();
  });
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

async function show(run: string) {
  act(() => {
    root?.render(
      <GateChecks setHeader={() => undefined} query={new URLSearchParams({ run: `0/${run}` })} />,
    );
  });
  for (let i = 0; i < 10; i += 1)
    await act(async () => {
      await Promise.resolve();
    });
}
const text = () => host.textContent.replace(/\s+/g, " ");
/** The page's own sentence about the gate, without the help beside a term. */
const lead = () => host.querySelector(".pg-panel-note")?.textContent ?? "";

describe("the Gate checks page", () => {
  it("a kind pressed on one run hides no check of a run that has no record of it", async () => {
    await show("a");
    const card = [...host.querySelectorAll<HTMLButtonElement>(".pg-check-card")].find((c) =>
      c.textContent.includes(CHECK_WORDS.thermal.short),
    );
    act(() => {
      card?.click();
    });
    expect(text()).toContain("A thermal failure");
    expect(text()).not.toContain("A magnitude failure");
    await show("b");
    expect(text()).toContain("1 failed");
    expect(text()).toContain("A magnitude failure");
    expect(text()).toContain("Every kind of check");
    expect(text()).not.toContain("No check matches this filter");
  });

  it("says what the gate did in this run's mode, and names no reviewer where none ran", async () => {
    await show("a");
    expect(lead()).toContain("passes these automatic physics checks before a reviewer reads it");
    settings = { gate_mode: "observe" };
    await show("b");
    expect(lead()).toContain("stopped none: the gate was observing");
    expect(lead()).not.toContain("Every design passes");
    settings = { reviewers: "off" };
    await show("a");
    act(() => {
      root?.unmount();
    });
    root = createRoot(host);
    await show("a");
    expect(lead()).toContain("before it is accepted");
    expect(lead()).not.toContain("before a reviewer reads it");
  });
});

describe("the gate's check when the parts were released, on the Gate checks page", () => {
  const release = (seq: number, outcome: string, node: string | null, message: string) => ({
    event: {
      ...check("magnitude", 2).event,
      seq,
      subtask_id: "parts",
      attempt: null,
      outcome,
      blocking: outcome === "fail",
      node,
      evaluated: outcome === "pass" ? 1 : null,
    },
    expected: null,
    message,
    details: outcome === "pass" ? { form: "pass", evaluated: 1 } : { form: outcome },
  });
  const group = () => host.querySelector(`section[aria-label="${RELEASE_GROUP.title}"]`);
  /** The page without the group: its figures, its cards, its table and its folds. */
  const rest = () => {
    const copy = host.cloneNode(true) as HTMLElement;
    copy.querySelector(`section[aria-label="${RELEASE_GROUP.title}"]`)?.remove();
    // React numbers its ids anew for every page it draws.
    return copy.innerHTML.replace(/_r_\w+_/g, "_r_");
  };
  const again = async (run: string) => {
    act(() => {
      root?.unmount();
    });
    root = createRoot(host);
    await show(run);
  };

  it("is a group of its own that says it is not counted, and changes nothing else", async () => {
    await show("a");
    expect(group()).toBeNull();
    const before = rest();
    released = {
      a: [
        release(3, "pass", null, "every value is plausible"),
        release(3, "warn", "electrical.battery", "a doubtful current"),
        release(3, "fail", null, "the values do not add up"),
      ],
    };
    await again("a");
    expect(rest()).toBe(before);
    const shown = group();
    expect(shown?.textContent).toContain(RELEASE_GROUP.about);
    expect(RELEASE_GROUP.about).toContain("not counted");
    expect(shown?.querySelectorAll("tbody tr:not(.pg-group-row)")).toHaveLength(3);
    expect(shown?.textContent).toMatch(/battery/i);
    expect(shown?.querySelector(".pg-group-row")?.textContent).toBe(RELEASE_GROUP.call);
  });

  it("shows a finding that names no part, in words, under every filter", async () => {
    released = { a: [release(3, "warn", null, "the values do not add up")] };
    await show("a");
    for (const label of ["Problems", "Not checked", "All"]) {
      act(() => {
        [...host.querySelectorAll<HTMLButtonElement>(".pg-seg button")]
          .find((b) => b.textContent === label)
          ?.click();
      });
      expect(group()?.textContent).toContain("The values do not add up");
      const finding = group()?.querySelector("tbody tr:not(.pg-group-row)");
      expect(finding?.textContent).toContain("the parts");
      // At a later round a part's stated values may have been taken off again.
      expect(finding?.textContent).not.toContain("stated");
      expect(group()?.querySelector(".pg-verdict-warn")).not.toBeNull();
    }
    expect(group()?.textContent).not.toMatch(/try|subtask/);
  });

  it("tells one round of the release from the next", async () => {
    released = {
      a: [release(3, "fail", "electrical.battery", "too much"), release(9, "pass", null, "fine")],
    };
    await show("a");
    expect(
      [...(group()?.querySelectorAll(".pg-group-row") ?? [])].map((r) => r.textContent),
    ).toEqual([`${RELEASE_GROUP.call}, check 1 of 2`, `${RELEASE_GROUP.call}, check 2 of 2`]);
  });

  it("is shown where the gate has checked nothing else, and the page says so truly", async () => {
    await show("c");
    expect(text()).toContain("The gate has not run in this run.");
    released = { c: [release(3, "pass", null, "fine")] };
    await again("c");
    expect(group()).not.toBeNull();
    expect(text()).not.toContain("The gate has not run in this run.");
    expect(text()).toContain(RELEASE_GROUP.onlyThis);
  });

  it("under observe is never shown as enforced", async () => {
    settings = { gate_mode: "observe" };
    const observed = release(3, "fail", null, "the values do not add up");
    released = { a: [{ ...observed, event: { ...observed.event, gate_mode: "observe" } }] };
    await show("a");
    expect(group()?.querySelector(".pg-observed")).not.toBeNull();
    expect(group()?.querySelector(".pg-verdict-fail")).toBeNull();
  });

  it("that could not be read is said, and never taken for none", async () => {
    refused = true;
    await show("a");
    expect(text()).toContain(RELEASE_GROUP.unread);
    expect(text()).toContain("2 failed");
  });
});
