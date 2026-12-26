// @vitest-environment happy-dom
/**
 * What a person must see before deciding: every value the attempt only assumed, the round an
 * attempt was in where the module was started again, what a decision on a drawing or on a line
 * of the bill of materials does, and where an approve needs a reason too.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PlanComponent } from "../../api/events";
import { runEvent } from "../../api/events";
import { itemView } from "../../api/queue";
import { consequenceWords, effectWords } from "../../words/queue";
import { PARTS_COPY } from "../../words/parts";
import { Decide } from "./Decide";
import { PartsDecide } from "./PartsDecide";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
afterEach(() => {
  act(() => {
    root?.unmount();
  });
  root = null;
  document.body.innerHTML = "";
});

function mount(node: React.ReactNode): HTMLElement {
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  act(() => {
    root?.render(node);
  });
  return host;
}

const CONSEQUENCE = {
  attempt: 2,
  attempt_commit: "c".repeat(40),
  on_approve: "merge_attempt",
  on_reject: "retry",
  why_record_only: null,
  confirmed_indicators: [],
  scan_hits: [],
};
const RECORDS = { ...CONSEQUENCE, on_approve: "record_only", on_reject: "record_only" };
const AFTER = { ...RECORDS, attempt: null, attempt_commit: null, why_record_only: "source" };

function view(source: string, consequence: object, more: object = {}, linked = true) {
  const link = "/r/sessions/s-1/stdout.jsonl";
  return itemView({
    position: 0,
    item_sha256: "a".repeat(64),
    open: true,
    item: {
      kind: "item",
      item_id: "run-1-s1",
      ts: "2026-12-01T12:00:00.000000Z",
      run_id: "run-1",
      subtask_id: "s1",
      source,
      decision_required: "Decide.",
      artefact_diff: "",
      triggering_finding: "found",
      quantities: [],
      trajectories: linked ? [link] : [],
      consequence,
      ...more,
    },
    trajectories: linked ? [{ link, session_id: "s-1", status: "holds" }] : [],
  });
}

function decide(of: ReturnType<typeof view>, send = vi.fn()): HTMLElement {
  return mount(
    <Decide
      view={of}
      runId="run-1"
      operator="A Person"
      holdsToken
      send={send}
      onDecided={vi.fn()}
    />,
  );
}

const ASSUMED = {
  node_id: "mechanical.wheel",
  quantity: "rolling_resistance",
  value: 0.02,
  unit: "1",
  assumed: {
    basis: "deferred_measurement",
    reason: "the floor is not named, and hard rubber on wood is near this",
    acceptance_test: "pull the robot with a spring scale",
    affects: ["c1"],
  },
};

describe("the values an attempt assumed", () => {
  it("stand unfolded beside the decision: which, how much, why, and that approving takes them", () => {
    const host = decide(view("review_unavailable", CONSEQUENCE, { assumptions: [ASSUMED] }));
    const listed = host.querySelector(".pg-queue-assumed");
    expect(listed?.closest("details")).toBeNull();
    const said = listed?.textContent ?? "";
    expect(said).toContain("This try assumed 1 value that nobody gave it.");
    expect(said).toContain("Approving takes it into the design.");
    expect(said.toLowerCase()).toContain("rolling resistance");
    expect(said).toContain("0.02");
    expect(said).toContain(ASSUMED.assumed.reason);
    expect(said).toContain(ASSUMED.assumed.acceptance_test);
  });

  it("are not said to be taken where an approve only records", () => {
    const host = decide(
      view(
        "review_unavailable",
        { ...RECORDS, why_record_only: "gate" },
        { assumptions: [ASSUMED] },
      ),
    );
    expect(host.querySelector(".pg-queue-assumed")?.textContent).toContain(
      "An approve here takes in none.",
    );
  });

  it("are refused whole where one lacks its unit or its reason", () => {
    const bare = { ...ASSUMED, unit: undefined };
    expect(() => view("review_unavailable", CONSEQUENCE, { assumptions: [bare] })).toThrow();
    const silent = { ...ASSUMED, assumed: { basis: "source" } };
    expect(() => view("review_unavailable", CONSEQUENCE, { assumptions: [silent] })).toThrow();
  });

  it("an item that states none says nothing of them", () => {
    const host = decide(view("review_unavailable", CONSEQUENCE));
    expect(host.querySelector(".pg-queue-assumed")).toBeNull();
    expect(host.querySelector(".pg-queue-rounds")).toBeNull();
  });
});

describe("a module that was started again", () => {
  it("an attempt of an earlier round is named with its round", () => {
    const item = view("review_unavailable", {
      ...RECORDS,
      why_record_only: "indicator_in_history",
      confirmed_indicators: [
        { attempt: 2, kind: "hard_coded_values", round: 1 },
        { attempt: 2, kind: "hard_coded_values" },
      ],
    }).item.consequence;
    if (item === null) throw new Error("the item states a consequence");
    const named = "round 1, attempt 2 (hard_coded_values), attempt 2 (hard_coded_values)";
    expect(consequenceWords(item).approve).toContain(named);
    expect(effectWords(item)[0]?.text).toContain(named);
  });

  it("scan hits of two rounds' attempt 2 are not added up as one attempt's", () => {
    const hit = { kind: "hard_coded_values", evidence: "t1", what: "x", attempt: 2 };
    const item = view("review_unavailable", {
      ...RECORDS,
      why_record_only: "scan_hit",
      scan_hits: [hit, { ...hit, round: 1 }],
    }).item.consequence;
    if (item === null) throw new Error("the item states a consequence");
    expect(consequenceWords(item).approve).toContain(
      "judged: 1 in round 1, attempt 2 and 1 in attempt 2",
    );
  });

  it("its earlier rounds are listed, with who decided and who started it again", () => {
    const host = decide(
      view("review_unavailable", CONSEQUENCE, {
        earlier_rounds: [
          {
            round: 1,
            subtask_id: "s1",
            attempts: 3,
            decisions: [
              { item_id: "i1", verb: "reject", note: '"too heavy"', resolved_by: "A Person" },
            ],
            trajectories: [],
            restarted_by: "Another Person",
            change: '"use the lighter frame"',
          },
        ],
      }),
    );
    const said = host.querySelector(".pg-queue-rounds")?.textContent ?? "";
    expect(said).toContain("Round 1: 3 tries, then started again by Another Person");
    expect(said).toContain("use the lighter frame");
    expect(said).toContain('Rejected by A Person: "too heavy"');
  });
});

describe("a decision on an item raised after its run's end", () => {
  it.each([
    ["drawing_release", "Approve and sign off…", "releases exactly that drawing"],
    ["bom_line", "Approve the line as it is…", "accepts this line as it is"],
  ])("%s: says what the approval does, and is not called records only", (source, label, says) => {
    const host = decide(view(source, AFTER, {}, false));
    const [button] = host.querySelectorAll<HTMLButtonElement>(".pg-queue-actions button");
    expect(button?.textContent).toBe(label);
    expect(host.querySelector('.pg-queue-effects [data-verb="approve"]')?.textContent).toContain(
      says,
    );
    expect(host.textContent).not.toContain("will not merge or change anything");
    expect(host.textContent).not.toContain("records only");
  });
});

describe("an approve the server refuses without a reason", () => {
  const press = (host: HTMLElement) => {
    act(() => {
      host.querySelector<HTMLButtonElement>(".pg-queue-actions button")?.click();
    });
    const dialog = [...host.querySelectorAll("dialog")].find((d) => d.open);
    const confirm = [...(dialog?.querySelectorAll<HTMLButtonElement>("button") ?? [])].find(
      (b) => b.textContent === "Approve",
    );
    return { dialog, confirm };
  };

  it.each([
    ["review_blocked", CONSEQUENCE, true],
    ["bom_line", AFTER, false],
  ])("%s: the page says so, and its dialog cannot be confirmed empty", (source, c, linked) => {
    const send = vi.fn();
    const host = decide(view(source, c, {}, linked), send);
    expect(host.textContent).toContain("Approving and rejecting this item must both say why.");
    expect(host.textContent).not.toContain("Approving needs no reason");
    const { dialog, confirm } = press(host);
    expect(dialog?.textContent).toContain("Reason · required");
    expect(dialog?.textContent).toContain("nothing until the reason is written");
    act(() => {
      confirm?.click();
    });
    expect(send).not.toHaveBeenCalled();
  });

  it("every other item's approve needs none, as before", () => {
    const send = vi.fn(() => new Promise<never>(() => undefined));
    const host = decide(view("review_unavailable", CONSEQUENCE), send);
    expect(host.textContent).toContain("Approving needs no reason; a rejection must say why.");
    const { confirm } = press(host);
    act(() => {
      confirm?.click();
    });
    expect(send).toHaveBeenCalledWith("approve", "");
  });
});

describe("a part of the plan", () => {
  const planned = (over: object): PlanComponent => {
    const line = runEvent({
      seq: 1,
      ts: "2026-12-01T12:00:00.000000Z",
      kind: "decomposed",
      model: "m",
      subtasks: 1,
      interface_nodes: [],
      components: [
        {
          node: "electrical.motor",
          domain: "electrical",
          role: "electrical",
          label: "the drive motor",
          own: [],
          shared: [],
          ...over,
        },
      ],
    });
    const [one] = line.kind === "decomposed" ? (line.components ?? []) : [];
    if (one === undefined) throw new Error("the plan's line lists a part");
    return one;
  };
  const panel = (component: PlanComponent) =>
    mount(
      <PartsDecide
        view={view("parts", {
          ...AFTER,
          why_record_only: "source",
          on_choose: { have: "declare", make: "declare", find: "find" },
        })}
        component={component}
        total={1}
        earlier={null}
        runId="run-1"
        operator="A Person"
        holdsToken
        send={vi.fn()}
        onDecided={vi.fn()}
        onRefused={vi.fn()}
      />,
    );

  it("says how many the design needs and the part number, as the plan's words", () => {
    const host = panel(planned({ quantity: { value: 2, unit: "1" }, part_number: "GM-37/12" }));
    expect(host.textContent).toContain("The plan says2 needed, part number GM-37/12");
  });

  it("says neither on a plan made before it named them, and refuses a count that is none", () => {
    expect(panel(planned({})).textContent).not.toContain("The plan says");
    expect(() => planned({ quantity: { value: 0, unit: "1" } })).toThrow();
    expect(() => planned({ quantity: { value: 2, unit: "kg" } })).toThrow();
  });

  it("is promised no check of a range the harness does not have", () => {
    for (const said of [PARTS_COPY.declare, PARTS_COPY.next]) {
      expect(said).not.toContain("unit and range");
      expect(said).toMatch(/its range (only )?where the harness has a sourced one/);
    }
    expect(PARTS_COPY.unchecked).not.toContain("no unit or range");
  });

  it("is told where a unit that does not fit stops a value, and where it stops nothing", () => {
    expect(PARTS_COPY.unchecked).toContain("a unit of another kind is refused when you record it");
    expect(PARTS_COPY.unchecked).toContain(
      "For any other name, any unit the gate can read is taken",
    );
    expect(PARTS_COPY.unchecked).not.toContain("still checks its unit");
  });
});
