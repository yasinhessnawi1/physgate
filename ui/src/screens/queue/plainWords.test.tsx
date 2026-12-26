// @vitest-environment happy-dom
/**
 * A queue item reads short first, for a person who knows parts and drawings and not the
 * harness: what it is about, one line of what it is for, and every line that must not be missed
 * outside every fold. Why a person is asked sits behind "Why?", and ids, digests and the record's
 * own words behind "Technical details". A decided part says its choice in words and when, and a
 * time to decide only where one is recorded.
 */
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { PlanComponent } from "../../api/events";
import { type Decided, itemView } from "../../api/queue";
import { PaletteProvider } from "../../shell/palette";
import drawingOpen from "../../api/served/drawing-release-queue-open.json";
import { decidedWords, POSITION_WORDS, SOURCE_WORDS } from "../../words/queue";
import { dayAndMinute } from "../../words/runs";
import { Decide } from "./Decide";
import { itemName } from "./model";
import { QueueItem } from "./QueueItem";

const SOURCE = { id: "run run-1", commit: "abcdef1234" };
const DIGEST = "c".repeat(64);

const DRAWING = itemView({
  position: 0,
  item_sha256: drawingOpen.open[0]?.item_sha256,
  open: true,
  item: drawingOpen.open[0],
  trajectories: [],
});

function part(over: Record<string, unknown> = {}) {
  return itemView({
    position: 2,
    item_sha256: DIGEST,
    open: false,
    item: {
      kind: "item",
      item_id: "e2e-run-parts-3",
      ts: "2026-12-01T12:00:00.000000Z",
      run_id: "e2e-run",
      subtask_id: "integration",
      source: "parts",
      decision_required: "Decide the part.",
      artefact_diff: "",
      triggering_finding:
        "The run asks which parts a person has; component mechanical.wheel is 3 of 12 the plan lists.",
      quantities: [],
      trajectories: [],
      ...over,
    },
    trajectories: [],
  });
}

const FOUND: Decided = {
  itemId: "e2e-run-parts-3",
  ts: "2026-12-01T12:27:27.820910Z",
  decision: "choose find",
  resolvedBy: "the operator",
  flag: null,
  taken: null,
  reviewTime: null,
  decompositionDefect: false,
  position: "find",
};

/** The page as markup, and as a document to query. */
function shown(node: React.ReactNode): HTMLElement {
  const host = document.createElement("div");
  host.innerHTML = renderToStaticMarkup(node);
  return host;
}

/** The text a person reads without opening anything: no fold, and no confirmation not opened. */
function visible(el: Element): string {
  const copy = el.cloneNode(true) as Element;
  for (const folded of copy.querySelectorAll("details, dialog:not([open])")) folded.remove();
  return copy.textContent;
}

const registry = { entries: [], register: () => undefined, unregister: () => undefined };

function drawingPage(): HTMLElement {
  return shown(
    <PaletteProvider registry={registry}>
      <QueueItem
        view={DRAWING}
        decided={undefined}
        source={SOURCE}
        subtaskName="The whole design"
        name={itemName(DRAWING, null, new Map())}
        drawingHref="#/orchestration/drawings?part=plate"
      >
        <Decide
          view={DRAWING}
          runId="run-1"
          operator={null}
          holdsToken={false}
          send={vi.fn()}
          onDecided={vi.fn()}
        />
      </QueueItem>
    </PaletteProvider>,
  );
}

describe("a drawing to sign off reads in one line, its safety unfolded", () => {
  it("says what the item is for and which part it is of, before any fold", () => {
    const host = drawingPage();
    const text = visible(host);
    expect(text).toContain("A drawing to sign off");
    expect(text).toContain("Plate");
    expect(text).toContain("A person signs a drawing before a workshop may use it.");
    expect(host.querySelector(".pg-queue-drawing-link a")?.getAttribute("href")).toContain(
      "drawings",
    );
  });

  it("keeps that the run is over and nothing in it changes, and that a rejection says why, unfolded", () => {
    const host = drawingPage();
    const over = host.querySelector(".pg-queue-records-only");
    expect(over?.textContent).toBe(
      "The run is over and nothing in it changes. Your approval signs this drawing off for release.",
    );
    expect(over?.closest("details")).toBeNull();
    // The approve button says it signs the drawing off, and the line under the buttons that a rejection
    // must say why; neither is folded.
    const approve = [...host.querySelectorAll(".pg-queue-actions button")].find((b) =>
      b.textContent.startsWith("Approve"),
    );
    expect(approve?.textContent).toContain("sign off");
    expect(approve?.closest("details")).toBeNull();
    const rule = [...host.querySelectorAll(".pg-queue-decide .pg-panel-note")].find((p) =>
      p.textContent.includes("a rejection must say why"),
    );
    expect(rule).toBeDefined();
    expect(rule?.closest("details")).toBeNull();
  });

  it("says why, in plain words and with what each verb binds, behind Why?", () => {
    const host = drawingPage();
    const why = host.querySelector<HTMLDetailsElement>("details.pg-queue-why");
    expect(why?.open).toBe(false);
    const said = why?.textContent ?? "";
    expect(said).toContain(SOURCE_WORDS.drawing_release.why);
    expect(said).toContain("approving signs off exactly those bytes");
    expect(said).toContain("rejecting is final for them");
    expect(said).toContain("no decision changes anything in it");
    // The exact binding stays in the fold, and no command is named.
    expect(SOURCE_WORDS.drawing_release.why).not.toMatch(/release command|ARCH-\d/);
  });

  it("shows no architecture reference anywhere, and no id or digest outside Technical details", () => {
    const host = drawingPage();
    expect(host.textContent).not.toMatch(/ARCH-\d/);
    const text = visible(host);
    expect(text).not.toContain(DRAWING.item.itemId);
    expect(text).not.toContain("sha256");
    expect(text).not.toContain("drawing_release");
    const tech = host.querySelector<HTMLDetailsElement>("details.pg-queue-tech");
    expect(tech?.open).toBe(false);
    expect(tech?.textContent).toContain(DRAWING.item.itemId);
    expect(tech?.textContent).toContain(DRAWING.itemSha256);
  });
});

describe("a part's item is named by its part, and its decision in words", () => {
  const plan: PlanComponent[] = [];

  it("names a part by its node in words when the plan is not read", () => {
    expect(itemName(part(), null, new Map())).toBe("Wheel");
    expect(itemName(part(), plan, new Map())).toBe("Wheel");
    expect(
      itemName(
        part({ decision_required: "Part 3 (node electrical.motor_driver), decide." }),
        null,
        new Map(),
      ),
    ).toBe("Motor driver");
  });

  it("a part found reads Decision: Buy, with the day and minute, and no time to decide", () => {
    const host = shown(
      <QueueItem view={part()} decided={FOUND} source={SOURCE} subtaskName="The whole design" />,
    );
    const said = host.querySelector(".pg-queue-decision-said");
    expect(said?.previousElementSibling?.textContent).toBe("Decision");
    expect(said?.textContent).toBe("Buy");
    expect(said?.closest("details")).toBeNull();
    expect(host.querySelector(".pg-queue-decided-at")?.textContent).toBe(dayAndMinute(FOUND.ts));
    expect(visible(host)).not.toContain(FOUND.ts);
    expect(visible(host)).not.toContain("choose find");
    expect(host.textContent).not.toContain("Time to decide");
    expect(host.textContent).not.toContain("None recorded");
    // The queue's own line, as written, is one fold away.
    const raw = host.querySelector(".pg-queue-decided-text");
    expect(raw?.textContent).toBe("choose find");
    expect(raw?.closest("details.pg-queue-tech")).not.toBeNull();
    expect(visible(host)).toContain("Decided by");
  });

  it("each recorded decision reads in words", () => {
    expect(decidedWords({ decision: "choose find" })).toBe("Buy");
    expect(decidedWords({ decision: "choose make", position: "make" })).toBe("Make it");
    expect(decidedWords({ decision: "choose have: on the shelf" })).toBe("Have it: on the shelf");
    expect(decidedWords({ decision: "approve" })).toBe("Approved");
    expect(decidedWords({ decision: "reject: too hot" })).toBe("Rejected: too hot");
    expect(decidedWords({ decision: "choose sizing", position: "sizing" })).toBe(
      `Chose ${POSITION_WORDS.sizing.toLowerCase()}`,
    );
    expect(decidedWords({ decision: "something else" })).toBe("something else");
  });
});
