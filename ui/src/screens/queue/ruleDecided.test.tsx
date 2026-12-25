// @vitest-environment happy-dom
/**
 * A decision a rule took is never shown as a person's. Without a person, the harness's fixed
 * rules decide a run's items and sign each with one name that is nobody's: the page says "A rule"
 * there, with no person's badge. Any other name is the person's who gave it.
 */
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { type Decided, itemView } from "../../api/queue";
import { QueueItem } from "./QueueItem";

const VIEW = itemView({
  position: 0,
  item_sha256: "a".repeat(64),
  open: false,
  item: {
    kind: "item",
    item_id: "run-1-s1",
    ts: "2026-12-25T09:00:00.000000Z",
    run_id: "run-1",
    subtask_id: "s1",
    source: "repair_budget_exhausted",
    decision_required: "Subtask s1 was rejected on all 5 attempts. Decide.",
    artefact_diff: "",
    triggering_finding: "the gain changed silently",
    quantities: [],
    trajectories: [],
  },
  trajectories: [],
});

/** What the page of an item decided under ``resolvedBy`` shows beside "Decided by". */
function decidedBy(resolvedBy: string): Element {
  const decided: Decided = {
    itemId: "run-1-s1",
    ts: "2026-12-25T10:00:00.000000Z",
    decision: "approve",
    resolvedBy,
    flag: null,
    taken: null,
    reviewTime: null,
    decompositionDefect: false,
  };
  const host = document.createElement("div");
  host.innerHTML = renderToStaticMarkup(
    <QueueItem
      view={VIEW}
      decided={decided}
      source={{ id: "run run-1", commit: "abcdef1234" }}
      subtaskName="Subtask 1"
    />,
  );
  const label = [...host.querySelectorAll("dt")].find((dt) => dt.textContent === "Decided by");
  const said = label?.nextElementSibling;
  if (!said) throw new Error("the page does not say who decided");
  return said;
}

describe("who decided an item", () => {
  it("is a rule where the record holds the name the rules sign with, and no person", () => {
    const said = decidedBy("no person signed (level 5)");
    expect(said.textContent).toBe("A rule");
    expect(said.querySelector(".pg-actor-deterministic")).not.toBeNull();
    expect(said.querySelector(".pg-actor-human")).toBeNull();
  });

  it.each(["yasin", "rule", "No person signed (level 5)"])(
    "is the person who gave any other name: %s",
    (name) => {
      const said = decidedBy(name);
      expect(said.querySelector(".pg-actor-human .pg-actor-name")?.textContent).toBe(name);
      expect(said.querySelector(".pg-actor-deterministic")).toBeNull();
    },
  );
});
