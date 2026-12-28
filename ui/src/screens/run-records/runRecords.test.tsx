// @vitest-environment happy-dom
/** The Run records page over a run's routes, as the server answers them. */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import RunRecords from "./RunRecords";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const BASE = "/api/runs/0/run-a";
type Answer = readonly [number, unknown];

const CONFIG = {
  run_id: "r-a",
  gate_mode: "on",
  harness: { commit: "c".repeat(40) },
  auth: "api_key",
  brief_sha256: "a".repeat(64),
  seed: 7,
  models: {
    decomposition: "claude-sonnet-5",
    roles: { electrical: "claude-sonnet-5" },
    reviewers: { electrical: "claude-opus-5-5", design: "claude-haiku-5" },
  },
  os_layer: null,
};
const PAIRED = {
  reviewers: "paired",
  design_review: "on",
  skills: "on",
  hooks: "on",
  ablation: false,
};
const config = (over: Record<string, unknown>): Answer => [
  200,
  { manifest_id: "m".repeat(64), repair_budget: 3, config: { ...CONFIG, ...over } },
];
const STATUS = {
  next_step: { kind: "done", subtask_id: null },
  halted: null,
  owed_halt: null,
  completion: { owner: false, modules: [] },
};
const COST = {
  usd: "0.25",
  nok: "2.37",
  basis: "list_price_estimate",
  prices_date: "2026-10-16",
  partial: false,
  rows: [],
  reconciliation: null,
  lower_bound: false,
};
const usage = {
  input_tokens: 1,
  output_tokens: 1,
  cache_read_input_tokens: 0,
  cache_creation_input_tokens: 0,
};
const EVENTS = [
  { seq: 1, ts: "2026-12-01T10:00:00Z", kind: "run_started", run_id: "r-a", gate_mode: "on" },
  {
    seq: 2,
    ts: "2026-12-01T10:00:01Z",
    kind: "subtask_planned",
    subtask_id: "s1",
    assigned_role: "electrical",
  },
  {
    seq: 3,
    ts: "2026-12-01T10:10:00Z",
    kind: "session_ended",
    subtask_id: "s1",
    attempt: 1,
    session_id: "sess",
    outcome: "completed",
    trajectory_seal: { sha256: "d".repeat(64), length: 5 },
  },
];
const lines = (rows: readonly unknown[]): string => rows.map((r) => JSON.stringify(r)).join("\n");
const gate = (over: Record<string, unknown>) => ({
  seq: 10,
  subtask_id: "s1",
  name: "units",
  scope: "subtask",
  gate_mode: "on",
  outcome: "pass",
  value: null,
  node: null,
  evaluated: 0,
  reviewer_had_passed: true,
  ...over,
});

let root: Root | null = null;
afterEach(() => {
  act(() => {
    root?.unmount();
  });
  root = null;
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

async function open(over: Record<string, Answer> = {}): Promise<HTMLElement> {
  const answers: Record<string, Answer> = {
    "/api/runs": [
      200,
      {
        runs: [
          {
            root: 0,
            name: "run-a",
            run_id: "r-a",
            manifest_id: "m",
            gate_mode: "on",
            os_layer: null,
          },
        ],
      },
    ],
    "/api/prices": [200, { prices: ["2026-10-16"] }],
    [`${BASE}/config`]: config(PAIRED),
    [`${BASE}/status`]: [200, STATUS],
    [`${BASE}/events`]: [200, lines(EVENTS)],
    [`${BASE}/ledger`]: [200, ""],
    [`${BASE}/gate-events`]: [200, lines([gate({}), gate({ evaluated: 3 })])],
    [`${BASE}/tokens`]: [
      200,
      {
        by_attribution: { "session:sess": usage },
        by_kind: { session: usage },
        total: usage,
        not_in_binary_totals_billing_unknown: {},
      },
    ],
    [`${BASE}/queue`]: [200, { open: [], decided: [] }],
    [`${BASE}/decisions`]: [200, { decisions: [] }],
    [`${BASE}/cost/2026-10-16`]: [200, COST],
    ...over,
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string) => {
      const found =
        answers[path] ??
        (path.includes("/sess")
          ? (over.transcript ?? [200, '{"type":"x"}\n'])
          : [404, { error: "no route" }]);
      const [status, body] = found;
      return Promise.resolve(
        new Response(typeof body === "string" ? body : JSON.stringify(body), { status }),
      );
    }),
  );
  const host = document.createElement("main");
  document.body.append(host);
  root = createRoot(host);
  act(() => {
    root?.render(<RunRecords setHeader={() => undefined} query={new URLSearchParams()} />);
  });
  for (let i = 0; i < 10; i += 1)
    await act(async () => {
      await Promise.resolve();
    });
  return host;
}

const text = (el: Element | null | undefined) => (el?.textContent ?? "").replace(/\s+/g, " ");
const section = (host: HTMLElement, name: string) =>
  host.querySelector(`section[aria-label="${name}"]`);
/** The value beside a label in the facts of the set-up. */
function fact(host: HTMLElement, label: string): string | null {
  const dt = [...(section(host, "Configuration")?.querySelectorAll("dt") ?? [])].find(
    (d) => text(d) === label,
  );
  return dt === undefined ? null : text(dt.nextElementSibling);
}

describe("who reviewed", () => {
  it("names no model where the run's reviewers were switched off", async () => {
    const host = await open({
      [`${BASE}/config`]: config({ ...PAIRED, reviewers: "off", design_review: "off" }),
    });
    expect(fact(host, "AI that reviewed")).toBe("No reviewer: switched off for this run");
    expect(fact(host, "Reviewer models")).toContain("no module was reviewed");
  });

  it("names the plan's reviewer alone where only the plan was reviewed", async () => {
    const host = await open({ [`${BASE}/config`]: config({ ...PAIRED, reviewers: "off" }) });
    expect(fact(host, "AI that reviewed")).toBe(
      "Claude Haiku 5, the plan alone; no module's reviewer: switched off for this run",
    );
  });

  it("leaves out the plan's reviewer where the plan was not reviewed", async () => {
    const host = await open({ [`${BASE}/config`]: config({ ...PAIRED, design_review: "off" }) });
    expect(fact(host, "AI that reviewed")).toBe("Claude Opus 5.5");
  });

  it("names them as before for a run that recorded no such setting", async () => {
    const host = await open({ [`${BASE}/config`]: config({}) });
    expect(fact(host, "AI that reviewed")).toBe("Claude Opus 5.5, Claude Haiku 5");
    expect(fact(host, "Switched off")).toBeNull();
  });

  it("says what else was switched off, and that the run left it out on purpose", async () => {
    const host = await open({
      [`${BASE}/config`]: config({ ...PAIRED, skills: "off", hooks: "off", ablation: true }),
    });
    expect(fact(host, "Switched off")).toBe(
      "the roles' skill files, the hooks that hold the design rules. An ablation run: a part is left out on purpose, to measure what it does",
    );
  });
});

describe("the seal of a transcript", () => {
  const seal = (host: HTMLElement) => section(host, "Trajectories");
  const kinds = (host: HTMLElement) =>
    [...(seal(host)?.querySelectorAll("[data-status-kind]") ?? [])].map((e) =>
      e.getAttribute("data-status-kind"),
    );

  it("is broken where the server found other bytes than the sealed ones, or none", async () => {
    for (const refusal of [
      {
        error: "a trajectory is not what it was when its session ended",
        trajectory: "x",
        sealed: "a:1",
        found: "b:2",
      },
      { error: "a sealed trajectory is gone", trajectory: "x" },
    ]) {
      const host = await open({ transcript: [422, refusal] });
      expect(kinds(host)).toEqual(["seal-tampered"]);
      act(() => {
        root?.unmount();
      });
      document.body.innerHTML = "";
    }
  });

  it.each([
    [500, "the server failed to read this: OSError"],
    [403, "the path is refused"],
    [422, "the run's log could not be read"],
  ])("is not called broken when the read failed with %i", async (status, error) => {
    const host = await open({ transcript: [status, { error }] });
    expect(kinds(host)).toEqual([]);
    expect(text(seal(host))).toContain(`could not be read, so its seal was not checked: ${error}`);
  });

  it("holds for a transcript whose last line was cut: the server matched its bytes", async () => {
    const host = await open({ transcript: [200, '{"type":"x"}\n{"type":'] });
    expect(kinds(host)).toEqual(["seal-holds"]);
  });
});

describe("a cost read from an unfinished stream", () => {
  const partial = { [`${BASE}/cost/2026-10-16`]: [200, { ...COST, partial: true }] as Answer };

  it("may be short in a run that has ended, and can no longer change", async () => {
    const host = await open(partial);
    expect(text(section(host, "Cost"))).toContain("may be short of what was spent");
    expect(text(section(host, "Cost"))).not.toContain("can still change");
    expect(text(section(host, "Cost"))).not.toContain("so far");
    expect(text(section(host, "Run summary"))).not.toContain("so far");
  });

  it("is so far while the run goes on", async () => {
    const host = await open({
      ...partial,
      [`${BASE}/status`]: [200, { ...STATUS, next_step: { kind: "attempt", subtask_id: "s1" } }],
    });
    expect(text(section(host, "Cost"))).toContain("the figures can still change");
    expect(text(section(host, "Run summary"))).toContain("so far");
  });
});

describe("the gate's records", () => {
  it("say how many passes looked at nothing", async () => {
    const host = await open();
    expect(text(section(host, "Gate records"))).toContain("1 pass over nothing");
  });

  it("claim nothing of a pass that recorded no count", async () => {
    const old = gate({});
    delete (old as Record<string, unknown>).evaluated;
    const host = await open({ [`${BASE}/gate-events`]: [200, lines([old])] });
    expect(text(section(host, "Gate records"))).toContain("of 1 evaluated");
    expect(text(section(host, "Gate records"))).not.toContain("over nothing");
  });

  it("put the review of a try after the gate, and the whole design's before it", async () => {
    const host = await open({
      [`${BASE}/gate-events`]: [
        200,
        lines([
          gate({}),
          gate({ reviewer_had_passed: false }),
          gate({ reviewer_had_passed: null }),
          gate({ subtask_id: "integration", node: "electrical.imu" }),
        ]),
      ],
    });
    const table = section(host, "Gate records")?.querySelector("table");
    expect(text(table?.querySelector("thead"))).not.toContain("before");
    expect([...(table?.querySelectorAll("tbody tr td:last-child") ?? [])].map(text)).toEqual([
      "yes, after the gate",
      "no, after the gate",
      "no pass or fail recorded",
      "yes, before the gate",
    ]);
  });
});
