// @vitest-environment happy-dom
/** The Design graph page over one run's routes, as the server answers them. */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { InspectorContext } from "../../shell/inspector";
import { TOGETHER_WORDS } from "../../words/checks";
import DesignGraph from "./DesignGraph";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const [BATTERY, DRIVE] = ["electrical.battery", "electrical.drive"] as const;
/** The line of the gate's call at the parts' release. */
const RELEASE = 3;

const releaseCheck = (node: string | null, outcome: string) => ({
  event: {
    seq: RELEASE,
    subtask_id: "parts",
    attempt: null,
    name: "magnitude",
    check: 2,
    ts: null,
    scope: "subtask",
    gate_mode: "on",
    outcome,
    blocking: outcome === "pass",
    value: null,
    node,
    evaluated: outcome === "pass" ? 1 : null,
    reviewer_had_passed: null,
  },
  expected: null,
  message: outcome === "pass" ? "every value is plausible" : "an implausible current",
  details: outcome === "pass" ? { form: "pass", evaluated: 1 } : { form: outcome },
});

const part = (id: string, revision: number) => ({
  revision,
  node: {
    id,
    kind: "component",
    domain: "electrical",
    owner_role: "electrical",
    constrains: [],
    quantities: { current_draw: { value: 2, unit: "A", source: "stated", written_by: null } },
  },
});

/** The run's routes: two parts a person stated, no try, and the release's warning on one. */
const ANSWERS: Readonly<Record<string, unknown>> = {
  "/api/runs": {
    runs: [{ root: 0, name: "a", run_id: "a", manifest_id: "m", gate_mode: "on", os_layer: null }],
  },
  "/api/runs/0/a/config": {
    manifest_id: "m",
    config: {
      run_id: "a",
      gate_mode: "on",
      harness: { commit: null },
      auth: "api_key",
      brief_sha256: "a",
      seed: 7,
      models: { roles: {}, decomposition: null },
      os_layer: null,
    },
  },
  "/api/runs/0/a/status": {
    next_step: { kind: "done", subtask_id: null },
    halted: null,
    owed_halt: null,
    completion: { owner: false, modules: [] },
  },
  "/api/runs/0/a/gate-checks": "",
  "/api/runs/0/a/events": "",
  "/api/runs/0/a/graph": {
    head_revision: 2,
    judged: {
      [BATTERY]: { seq: RELEASE, named: false },
      [DRIVE]: { seq: RELEASE, named: true },
    },
    release_checks: [releaseCheck(null, "pass"), releaseCheck(DRIVE, "warn")],
    nodes: { [BATTERY]: part(BATTERY, 1), [DRIVE]: part(DRIVE, 2) },
  },
};

let root: Root | null = null;
let host: HTMLElement;
let panel: HTMLElement;

beforeEach(() => {
  vi.stubGlobal("fetch", (path: string) => {
    const body = ANSWERS[path];
    return Promise.resolve(
      body === undefined
        ? new Response(JSON.stringify({ error: "no route" }), { status: 404 })
        : new Response(typeof body === "string" ? body : JSON.stringify(body), { status: 200 }),
    );
  });
  host = document.createElement("main");
  panel = document.createElement("aside");
  document.body.append(host, panel);
  root = createRoot(host);
});
afterEach(() => {
  act(() => {
    root?.unmount();
  });
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

async function show(node: string) {
  const query = new URLSearchParams({ run: "0/a", view: "table", node });
  const slot = { element: panel, setShown: () => undefined };
  act(() => {
    root?.render(
      <InspectorContext value={slot}>
        <DesignGraph setHeader={() => undefined} query={query} />
      </InspectorContext>,
    );
  });
  for (let i = 0; i < 10; i += 1)
    await act(async () => {
      await Promise.resolve();
    });
}

const row = (label: string) =>
  [...host.querySelectorAll("tbody tr")].find((r) => r.textContent.includes(label));

describe("the Design graph page over a run whose parts a person stated", () => {
  it("marks each part by the gate's check at its release", async () => {
    await show(BATTERY);
    expect(row("Battery")?.textContent).toContain(TOGETHER_WORDS);
    expect(row("Drive")?.querySelector(".pg-verdict-warn")).not.toBeNull();
    expect(host.textContent).not.toContain("no check on record");
  });

  it("opens each part's panel on that check", async () => {
    await show(BATTERY);
    expect(panel.textContent).toContain("Checked together with others, nothing found on it.");
    expect(panel.textContent).not.toContain("No check of these values is on record.");
    await show(DRIVE);
    expect(panel.querySelector(".pg-verdict-warn")).not.toBeNull();
    expect(panel.textContent).toContain("Plausible value check");
  });
});
