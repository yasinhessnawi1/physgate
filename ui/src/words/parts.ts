/**
 * Every sentence the Queue screen says about a part of the plan a person decides (ARCH-122): the
 * three choices, what each states, the hints under the values, why a choice cannot be recorded
 * yet, a part the release gate raised again, and the run released once every part is decided.
 * Plain words: no command, no record's raw field, and never more than the run does.
 */
import type { PartsPosition, StatedPart } from "../api/queue";
import { countOf } from "./count";
import { quantityLabel } from "./humanise";

/** Each choice as its radio button names it, and the line under it. */
export const CHOICE_WORDS: Readonly<
  Record<PartsPosition, { readonly label: string; readonly said: string }>
> = {
  have: {
    label: "I have it",
    said: "You own this part. State its real values, each with its unit.",
  },
  make: {
    label: "I will make it",
    said: "You will make this part. State what it must meet: values, short texts, or both.",
  },
  find: {
    label: "Buy it",
    said: "The system picks a part to buy and sizes it, as it would without asking. You state nothing.",
  },
};

export const PARTS_COPY = {
  legend: "What will you do with this part?",
  values: "Its values",
  valuesHint:
    "Leave a row empty to state nothing of it. Write each unit as the physics gate reads it: " +
    "V, A, ohm, N*m (not N·m), rpm (not rev/min), kg, m, and 1 for a ratio.",
  addQuantity: "Add another quantity",
  texts: "What it must meet, in words",
  textsHint: "Each text is at most 500 characters; at most 8 texts.",
  addText: "Add a text",
  record: "Record this choice…",
  fixProblems: "Correct what is listed above first.",
  findAllLead:
    "Or buy every part still open in one step: the system picks and sizes each, and you state " +
    "nothing of any. A part raised again is left as it is.",
  findAllLabel: "Buy every remaining part…",
  findAllTitle: "Record that every remaining part is to be bought?",
  findAllCheck:
    "that each item is still the one shown (its digest is in its line), one part at a time in " +
    "the queue's order; the first part the server refuses stops the rest, and those before it " +
    "stay recorded",
  findAllOutcome: "The system picks and sizes each part to buy.",
  findAllWritten:
    "None can be edited or undone; each item closes. Each time is stamped when it is written.",
  findAllSending: "Recording each part in turn…",
  findAllTime: "‹the time it is written›",
  noOperator: "no operator: this page names none",
  raisedTitle: "The physics gate stopped this part at the release",
  raisedTitleInterface:
    "At the release, an interface the design produced holds another value than one stated for " +
    "this part",
  raisedTitleUnread: "This part was raised again at the release",
  raisedRule:
    "Choose I have it or I will make it again, and state every value you stated before, with " +
    "the value it now has. Buy it is not offered: the values are already in the design.",
  noComponent:
    "The plan's line for this part could not be read, so its design area and the quantities it " +
    "states are not shown; the item's own text is under Technical details. You may still state " +
    "values.",
  declare:
    "Once every part is decided, the run writes what you stated into the design as fixed " +
    "values, and the physics gate checks each value's unit, and its range only where the harness " +
    "has a sourced one, before any AI agent starts. No AI agent may change them. A value the gate stops comes back to you as this part " +
    "again.",
  find: "The system picks a part to buy and sizes it.",
  refused: "The server refused this choice, and nothing was written:",
  refusedReread:
    "The queue is read again: if the part changed or was decided meanwhile, the page now shows " +
    "it as it is.",
  unchecked:
    "The physics gate's catalogue does not list this exact name. Where the name's ending says what " +
    "kind of quantity it is, a unit of another kind is refused when you record it, and the gate " +
    "sometimes checks the range. For any other name, any unit the gate can read is taken, and " +
    "the value is recorded as unchecked.",
  next:
    "Every part is decided. The run takes up your decisions when it goes on, or when it is " +
    "resumed if it is not going now: it writes what you stated into the design, and the " +
    "physics gate checks each value's unit, and its range where the harness has a sourced one. The run then continues, or brings the " +
    "part back here with the gate's finding.",
  written:
    "This cannot be edited or undone; the item closes. The time is stamped when it is written.",
} as const;

/** How many of a part the plan says the design needs, and its part number: the plan's claims. */
export function planSays(part: {
  readonly quantity?: number;
  readonly partNumber?: string;
}): string | null {
  const said = [
    ...(part.quantity === undefined ? [] : [`${String(part.quantity)} needed`]),
    ...(part.partNumber === undefined ? [] : [`part number ${part.partNumber}`]),
  ];
  return said.length === 0 ? null : said.join(", ");
}

/** The confirmation's title for each choice. */
export const CONFIRM_TITLE: Readonly<Record<PartsPosition, string>> = {
  have: "Record that you have this part?",
  make: "Record that you will make this part?",
  find: "Record that this part is to be bought?",
};

/** The value a person stated of a name in the round before, after "Stated before: ". */
export function beforeWords(value: number, unit: string): string {
  return `Stated before: ${String(value)} ${unit}`;
}

/** One count of the parts a run released, as a card shows it: a figure and its label. */
export interface PartsCount {
  readonly key: "have" | "make" | "find";
  readonly count: number;
  /** "parts to make", "part you have", "parts to buy". */
  readonly label: string;
}

/** How many parts of each choice the run released with, leaving out a choice none took. */
export function releasedCounts(choices: readonly { readonly choice: string }[]): PartsCount[] {
  const count = (c: string) => choices.filter((x) => x.choice === c).length;
  const noun = (n: number) => (n === 1 ? "part" : "parts");
  const all: PartsCount[] = [
    { key: "have", count: count("have"), label: "" },
    { key: "make", count: count("make"), label: "" },
    { key: "find", count: count("find"), label: "" },
  ];
  return all
    .filter((c) => c.count !== 0)
    .map((c) => ({
      ...c,
      label:
        c.key === "have"
          ? `${noun(c.count)} you have`
          : `${noun(c.count)} to ${c.key === "make" ? "make" : "buy"}`,
    }));
}

/**
 * The run released once every part is decided, with how many of each choice: "2 parts to make,
 * 10 to buy". Only the first count names its noun.
 */
export function releasedWords(choices: readonly { readonly choice: string }[]): string {
  const said = releasedCounts(choices).map((c, i) =>
    i === 0
      ? `${String(c.count)} ${c.label}`
      : `${String(c.count)} ${c.label.replace(/^parts? /, "")}`,
  );
  return said.length === 0
    ? "The run asked about its parts, found none to ask, and went on."
    : `Every part is decided, and the run went on: ${said.join(", ")}.`;
}

/** What a decision stated of a part, each value with its unit and each text quoted. */
export function statedWords(stated: StatedPart): string {
  const values = Object.entries(stated.declared).map(
    ([name, q]) => `${quantityLabel(name)} ${String(q.value)} ${q.unit}`,
  );
  const texts = stated.texts.map((t) => `"${t}"`);
  return [...values, ...texts].join("; ");
}

/** What the find-all confirmation records, naming each part: `"A", "B"`. */
export function findAllSummary(who: string, labels: readonly string[]): string {
  return `This records: ${who} chose "${CHOICE_WORDS.find.label}" for ${countOf(labels.length, "part")}: ${labels.map((l) => `"${l}"`).join(", ")}.`;
}

/** Where the find-all's lines go. */
export function findAllLines(n: number, runId: string): string {
  return `${n === 1 ? "One line" : `${String(n)} lines, one per part,`} appended to queue_decisions.jsonl in run ${runId}.`;
}

/** Every remaining part recorded as to be found. */
export function foundAllWords(n: number, by: string): string {
  return `Recorded "buy" for ${countOf(n, "part")}, by ${by}.`;
}

/** The find-all stopped by a refusal: how many were recorded before it. */
export function foundAllStoppedWords(recorded: number, of: number): string {
  return `${String(recorded)} of ${countOf(of, "part")} were recorded as to buy before the server refused the next, and nothing was written for it or any after it:`;
}
