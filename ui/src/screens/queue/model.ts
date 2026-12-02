/**
 * What the Queue screen says about its records, as pure functions a test can read: which item
 * is chosen, the seal status in words, and the exact line a decision writes, which the
 * confirmation shows before anything is sent.
 */
import { tokenLostOnReload } from "../../api/client";
import type { ItemView, Position, TrajectoryStatus, Verb } from "../../api/queue";
import { decisionText, isBlank } from "../../api/queue";
import type { StatusKind } from "../../design/components/status/StatusTag";
import type { PlanComponent } from "../../api/events";
import { DOMAINS, type Domain } from "../../api/graph";
import { nodeLabel } from "../../words/humanise";
import { componentOf } from "./parts";

/** Each seal status as a neutral tag: a seal is not a verdict. */
export const SEAL_TAG: Readonly<Record<TrajectoryStatus, StatusKind>> = {
  holds: "seal-holds",
  tampered: "seal-tampered",
  missing: "seal-missing",
  no_seal: "seal-none",
  not_in_this_run: "seal-elsewhere",
  too_large: "seal-too-large",
};

/** The item the query's ``item`` names by position or id, else the first open one, else the first. */
export function chosenItem(
  views: readonly ItemView[],
  wanted: string | null,
): ItemView | undefined {
  const named = views.find(
    (view) => String(view.position) === wanted || view.item.itemId === wanted,
  );
  return named ?? views.find((view) => view.open) ?? views[0];
}

/** The seals in one line: all intact, or how many are not. */
export function sealLine(view: ItemView): string {
  const n = view.trajectories.length;
  const holding = view.trajectories.filter((t) => t.status === "holds").length;
  if (n === 0) return "The item links no AI agent transcript.";
  if (holding === n)
    return n === 1
      ? "The AI agent transcript is intact (sealed)."
      : `All ${String(n)} AI agent transcripts are intact (sealed).`;
  return `${String(n - holding)} of ${String(n)} AI agent transcripts are not as they were sealed, or cannot be read.`;
}

/**
 * Whether a transcript the item links does not hold its seal: then, and only then, the screen
 * says so outside every fold. Seals that hold, or none linked, are said one fold away.
 */
export function sealBroken(view: ItemView): boolean {
  return view.trajectories.some((t) => t.status !== "holds");
}

/**
 * The line a decision writes, as the queue writes it, but for its time: the server stamps that
 * when it records, so the confirmation says so rather than inventing one. Keys in the order the
 * record has them. ``null`` while the decision is not one (a rejection without a note).
 */
export function lineToWrite(
  view: ItemView,
  verb: Verb,
  note: string,
  operator: string,
  position?: Position,
): string | null {
  const decision = decisionText(verb, note, position);
  if (decision === null) return null;
  // The decision is bound to this view, so its line also names the verb, the note when there is
  // one, and the digest of the item as shown: exactly the fields the queue writes, in its order.
  return JSON.stringify({
    item_id: view.item.itemId,
    ts: "‹the time you confirm›",
    kind: "resolution",
    decision,
    resolved_by: operator,
    verb,
    ...(position === undefined ? {} : { position }),
    ...(isBlank(note) ? {} : { note }),
    shown_sha256: view.itemSha256,
  });
}

/** Why a verb cannot be chosen now, or ``null`` when it can. */
export function whyNot(
  operator: string | null,
  holdsToken = true,
  lostOnReload = tokenLostOnReload(),
): string | null {
  if (operator === null)
    return "This server was started without naming an operator, so no decision can be taken here.";
  if (!holdsToken && lostOnReload)
    return (
      "This page was reloaded, and a reload forgets the operator's token, which the page keeps " +
      "in memory only, so it can only read now. To decide again, open the operator address " +
      "from the run's ui.out once more (the newest one, ending in #act=…)."
    );
  if (!holdsToken)
    return (
      "This page was opened without the operator's address, so it can only read. To decide, " +
      "open the operator address from the run's ui.out (the newest one, ending in #act=…)."
    );
  return null;
}

/** A rejection without a reason is not a decision; anything else is. */
export function blankRejection(verb: Verb, note: string): boolean {
  return verb === "reject" && isBlank(note);
}

/** A node's key in words, its domain left out when the key starts with one: "Wheel". */
function partWords(key: string): string {
  const first = key.split(".")[0] ?? "";
  const domain = (DOMAINS as readonly string[]).includes(first) ? (first as Domain) : undefined;
  return nodeLabel(key, domain);
}

/** The node a part's item names, in its own text: "(node mechanical.wheel)" or "component …". */
function partNode(decisionRequired: string, finding: string): string | null {
  return (
    /\(node ([A-Za-z0-9_.-]+)\)/.exec(decisionRequired)?.[1] ??
    /\bcomponent ([A-Za-z0-9_]+\.[A-Za-z0-9_.]+?)\.?(?:\s|$)/.exec(finding)?.[1] ??
    null
  );
}

/** The part a drawing's item is about, from its id: "<run>-DRAWING-<part>-<16 hex>". */
function drawingPart(itemId: string): string | null {
  return /-DRAWING-(.+)-[0-9a-f]{16}$/.exec(itemId)?.[1] ?? null;
}

/**
 * What an item is about, in a person's words, for its list row and its card: a part's name (the
 * plan's own label, else its node's key in words), the part a drawing is of, else the design
 * task's name, else the whole design. Never the item's id.
 */
export function itemName(
  view: ItemView,
  components: readonly PlanComponent[] | null,
  names: ReadonlyMap<string, string>,
): string {
  const { item } = view;
  if (item.source === "parts") {
    const planned = componentOf(item.itemId, item.decisionRequired, components)?.label;
    if (planned !== undefined) return planned;
    const node = partNode(item.decisionRequired, item.triggeringFinding);
    if (node !== null) return partWords(node);
  }
  if (item.source === "drawing_release") {
    const part = drawingPart(item.itemId);
    if (part !== null) return partWords(part);
  }
  return names.get(item.subtaskId) ?? "The whole design";
}
