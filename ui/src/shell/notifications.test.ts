import { afterEach, describe, expect, it, vi } from "vitest";

import { openCount, openItems } from "./notifications";

type Answer = readonly [number, unknown];
const item = (id: string, source: string) => ({
  item_id: id,
  ts: "t",
  run_id: "r",
  subtask_id: "s1",
  source,
  decision_required: "d",
  artefact_diff: "",
  triggering_finding: "f",
  quantities: [],
  trajectories: [],
});
const status = (over: Record<string, unknown>) => ({
  next_step: { kind: "escalated", subtask_id: null },
  halted: null,
  owed_halt: null,
  completion: { owner: false, modules: [] },
  ...over,
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** The ids the bell lists for one run whose queue holds ``items``. */
async function listed(items: readonly unknown[], told: Answer): Promise<readonly string[]> {
  const answers: Record<string, Answer> = {
    "/api/runs": [
      200,
      {
        runs: [
          { root: 0, name: "a", run_id: "r", manifest_id: "m", gate_mode: "on", os_layer: null },
        ],
      },
    ],
    "/api/runs/0/a/queue": [200, { open: items, decided: [] }],
    "/api/runs/0/a/status": told,
  };
  vi.stubGlobal("fetch", (path: string) => {
    const [code, body] = answers[path] ?? [404, { error: "no route" }];
    return Promise.resolve(new Response(JSON.stringify(body), { status: code }));
  });
  const found = await openItems();
  if (!found.ok) throw new Error(found.refusal.error);
  const [queue] = found.value;
  if (queue?.open.ok !== true) throw new Error("the queue was not read");
  expect(openCount(found.value)).toBe(queue.open.value.length);
  return queue.open.value.map((i) => i.itemId);
}

const REVIEW = item("review", "review_unavailable");
const DRAWING = item("drawing", "drawing_release");
const LINE = item("line", "bom_line");

describe("the bell lists what waits for a person, and nothing else", () => {
  it("leaves out an item that another item's decision superseded", async () => {
    const told = status({
      next_step: { kind: "wait", subtask_id: null },
      superseded: { review: "x" },
    });
    expect(await listed([REVIEW, DRAWING], [200, told])).toEqual(["drawing"]);
  });

  it("leaves out a run's own items once it ended where decisions are only recorded", async () => {
    const told = status({ acts: false });
    // A drawing and a line of the parts list are put up after a run's end, and still wait.
    expect(await listed([REVIEW, DRAWING, LINE], [200, told])).toEqual(["drawing", "line"]);
  });

  it("keeps them where decisions act, and while such a run still goes on", async () => {
    expect(await listed([REVIEW], [200, status({ acts: true })])).toEqual(["review"]);
    const going = status({ acts: false, next_step: { kind: "attempt", subtask_id: "s2" } });
    expect(await listed([REVIEW], [200, going])).toEqual(["review"]);
    const ended = status({ acts: true, next_step: { kind: "done", subtask_id: null } });
    expect(await listed([REVIEW], [200, ended])).toEqual(["review"]);
  });

  it("hides nothing where it cannot tell: a status not read, or one of an older server", async () => {
    expect(await listed([REVIEW], [500, { error: "no" }])).toEqual(["review"]);
    expect(await listed([REVIEW], [200, status({})])).toEqual(["review"]);
  });
});
