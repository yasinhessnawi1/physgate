// @vitest-environment happy-dom
/** The Gate checks page over two runs' routes, as the server answers them. */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CHECK_WORDS } from "../../words/checks";
import GateChecks from "./GateChecks";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

type Answer = readonly [number, unknown];
let settings: Record<string, unknown> = {};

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
};

function answer(path: string): Answer {
  if (path === "/api/runs")
    return [
      200,
      {
        runs: ["a", "b"].map((name) => ({
          root: 0,
          name,
          run_id: name,
          manifest_id: "m",
          gate_mode: "on",
          os_layer: null,
        })),
      },
    ];
  const [, name = "", route = ""] = /^\/api\/runs\/0\/([ab])\/(.+)$/.exec(path) ?? [];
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
  if (route === "events") return [200, ""];
  return [404, { error: "no route" }];
}

let root: Root | null = null;
let host: HTMLElement;

beforeEach(() => {
  settings = {};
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
