// @vitest-environment happy-dom
/** The Design graph page over one run's routes, as the server answers them. */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { InspectorContext } from "../../shell/inspector";
import { STATED_BY } from "../../words/actors";
import { LEFT_OPEN_SENTENCE, LEFT_OPEN_WORDS, TOGETHER_WORDS } from "../../words/checks";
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
const RECORDED: Readonly<Record<string, unknown>> = {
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

const GRAPH = "/api/runs/0/a/graph";
const historyOf = (id: string) => `${GRAPH}/history/${id}`;
const written = (id: string, revision: number, writtenBy: unknown) => ({
  revision,
  op: revision === 1 ? "create" : "write",
  version: revision,
  written_by: writtenBy,
  node: part(id, revision).node,
});
let ANSWERS: Readonly<Record<string, unknown>> = RECORDED;

let root: Root | null = null;
let host: HTMLElement;
let panel: HTMLElement;

beforeEach(() => {
  ANSWERS = RECORDED;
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

async function show(node: string, view = "table") {
  const query = new URLSearchParams({ run: "0/a", view, node });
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

describe("the Design graph page over a part the release's check left open", () => {
  const NO_RECORD = "No check of these values is on record.";
  const graph = (more: object) => ({
    ...RECORDED,
    [GRAPH]: {
      head_revision: 2,
      judged: { [DRIVE]: { seq: RELEASE, named: true } },
      release_checks: [releaseCheck(null, "pass"), releaseCheck(DRIVE, "fail")],
      nodes: { [BATTERY]: part(BATTERY, 1), [DRIVE]: part(DRIVE, 2) },
      ...more,
    },
  });
  /** Neither right nor at fault: no word and no mark of a verdict. */
  const saysNoVerdict = (shown: Element | null | undefined) => {
    expect(shown).toBeTruthy();
    expect(shown?.querySelector("[class*='pg-verdict-'], [class*='pg-observed']")).toBeNull();
    expect(shown?.textContent).not.toMatch(/pass|fail|warn|nothing found/i);
  };
  const gateSection = () =>
    [...panel.querySelectorAll("section")].find((s) =>
      s.textContent.startsWith("Physics gate checks"),
    );

  it("says in the list, on its card and in its panel that the check ran and left it open", async () => {
    ANSWERS = graph({ left_open: [BATTERY] });
    await show(BATTERY);
    expect(row("Battery")?.textContent).toContain(LEFT_OPEN_WORDS);
    expect(row("Drive")?.querySelector(".pg-verdict-fail")).not.toBeNull();
    saysNoVerdict(row("Battery"));
    expect(gateSection()?.textContent).toContain(LEFT_OPEN_SENTENCE);
    expect(panel.textContent).not.toContain(NO_RECORD);
    saysNoVerdict(gateSection());
    await show(BATTERY, "graph");
    expect(host.textContent).toContain(LEFT_OPEN_WORDS);
  });

  it("says it of every part where the check's one finding names none", async () => {
    ANSWERS = graph({
      judged: {},
      release_checks: [releaseCheck(null, "warn")],
      left_open: [BATTERY, DRIVE],
    });
    await show(DRIVE);
    for (const name of ["Battery", "Drive"]) {
      expect(row(name)?.textContent).toContain(LEFT_OPEN_WORDS);
      saysNoVerdict(row(name));
    }
    expect(host.textContent).not.toContain(NO_RECORD);
  });

  it("keeps today's sentence for a part with no check on record", async () => {
    for (const more of [{ left_open: [] }, {}]) {
      ANSWERS = graph(more);
      await show(BATTERY);
      expect(panel.textContent).toContain(NO_RECORD);
      expect(row("Battery")?.textContent).toContain("no check on record");
      expect(document.body.textContent).not.toContain(LEFT_OPEN_WORDS);
      expect(document.body.textContent).not.toContain(LEFT_OPEN_SENTENCE);
    }
  });

  it("shows a record that names the part before it says the part was left open", async () => {
    ANSWERS = {
      ...graph({ left_open: [BATTERY] }),
      "/api/runs/0/a/gate-checks": JSON.stringify(releaseCheck(BATTERY, "fail")),
    };
    await show(BATTERY);
    expect(row("Battery")?.querySelector(".pg-verdict-fail")).not.toBeNull();
    expect(document.body.textContent).not.toContain(LEFT_OPEN_SENTENCE);
  });
});

describe("the history of a part a person stated", () => {
  const NO_WRITE = "no write recorded in the run's log";

  it("says no person signed values a rule of the run took from the parts sheet", async () => {
    ANSWERS = {
      ...RECORDED,
      [historyOf(DRIVE)]: { node_id: DRIVE, baseline: 0, history: [written(DRIVE, 2, "rule")] },
    };
    await show(DRIVE);
    const entry = panel.querySelector(".pg-history-entry");
    expect(entry?.textContent).toContain(STATED_BY.rule);
    expect(entry?.textContent).not.toContain(STATED_BY.person);
    expect(entry?.textContent).not.toMatch(/by try|agent/);
    expect(panel.textContent).not.toContain(NO_WRITE);
  });

  it("says a person stated the values, and names no try and no role for them", async () => {
    ANSWERS = {
      ...RECORDED,
      [historyOf(DRIVE)]: {
        node_id: DRIVE,
        baseline: 0,
        history: [written(DRIVE, 1, "person"), written(DRIVE, 2, { subtask_id: "s1", attempt: 2 })],
      },
    };
    await show(DRIVE);
    const [changed, created] = [...panel.querySelectorAll(".pg-history-entry")];
    expect(created?.textContent).toContain("Created at revision r1");
    expect(created?.textContent).toContain(STATED_BY.person);
    expect(created?.textContent).not.toMatch(/by try|agent/);
    expect(changed?.textContent).toContain("by try 2");
    expect(changed?.textContent).not.toContain(STATED_BY.person);
    expect(panel.textContent).not.toContain(NO_WRITE);
  });

  it("still says no write is recorded where the log names none", async () => {
    ANSWERS = {
      ...RECORDED,
      [historyOf(DRIVE)]: { node_id: DRIVE, baseline: 0, history: [written(DRIVE, 2, null)] },
    };
    await show(DRIVE);
    expect(panel.textContent).toContain(NO_WRITE);
    expect(panel.textContent).not.toContain(STATED_BY.person);
  });
});
