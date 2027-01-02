/**
 * The physics gate's nine checks in words: one human name and a one-line explanation each. The
 * table is keyed by the schema's own list of check names, so a check the gate gains and this
 * table lacks is a type error, and a test holds the list to the schema.
 */
import type { CheckName } from "../api/run";
import type { IconName } from "../design/components/icons/Icon";

export interface CheckWords {
  /** What a person reads first: "Power balance check". */
  readonly name: string;
  /** One sentence: what the check looks at. */
  readonly explains: string;
  /** The check's name on its summary card, without "check": "Power balance". */
  readonly short: string;
  /** The picture on its summary card. */
  readonly icon: IconName;
}

/**
 * What is said of a part whose accepted try's call passed and names it nowhere. It is never
 * called a pass: the gate passes all parts together and says nothing of one alone.
 */
export const TOGETHER_WORDS = "checked together with others, nothing found on it";

/**
 * What is said of a part whose stated values the gate checked when the parts were released, where
 * that check failed on another part or found something it tied to no part. The check ran, so it is
 * never said that there is none; it cleared nothing and blamed nothing here, so neither is said.
 */
export const LEFT_OPEN_WORDS = "left open by the check when the parts were released";

/** The same, as the sentence in the part's own panel. */
export const LEFT_OPEN_SENTENCE =
  "The gate checked these values when the parts were released, and it is still open whether they are right.";

/**
 * The Gate checks page's group for the gate's check when the parts were released. Who stated their
 * values, a person or a rule of the run, is not said: the check is the same for both.
 */
export const RELEASE_GROUP = {
  title: "Check when the parts were released",
  about:
    "Before any design task started, the gate checked the values stated for the parts. " +
    "This check is shown on its own and is not counted in any total on this page.",
  /** What the group's table says the check looked at: true of a round that took values off too. */
  call: "The parts at their release",
  /** Said where the page would otherwise say that the gate has not run at all. */
  onlyThis: "The gate has checked only the parts when they were released, shown below.",
  unread: "The check when the parts were released could not be read",
} as const;

export const CHECK_WORDS: Readonly<Record<CheckName, CheckWords>> = {
  units: {
    name: "Units check",
    explains: "Every quantity's unit is one the gate knows, and the units in each relation agree.",
    short: "Units",
    icon: "scan",
  },
  magnitude: {
    name: "Plausible value check",
    explains: "Each value lies inside the range a source gives for its kind of quantity.",
    short: "Plausible values",
    icon: "crosshair",
  },
  equilibrium: {
    name: "Static balance check",
    explains: "The loads on each mount are carried by its supports, so it is in equilibrium.",
    short: "Static balance",
    icon: "package",
  },
  power: {
    name: "Power balance check",
    explains: "What the consumers on a supply draw does not exceed what it supplies.",
    short: "Power balance",
    icon: "activity",
  },
  conservation: {
    name: "Conservation check",
    explains:
      "A module's mass is the sum of its parts', and a part's power in equals its power out plus its heat.",
    short: "Conservation",
    icon: "database",
  },
  thermal: {
    name: "Thermal margin check",
    explains: "Each part stays below its maximum temperature, and each module can reject its heat.",
    short: "Thermal margin",
    icon: "sun",
  },
  propagation: {
    name: "Change propagation check",
    explains: "A changed value reaches every part it sets a limit on, or that part says why not.",
    short: "Change propagation",
    icon: "git-compare-arrows",
  },
  laws: {
    name: "Closed-form laws check",
    explains:
      "Each sourced textbook formula over the design's values, such as power = voltage × current, holds; a formula still on trial only warns.",
    short: "Closed-form laws",
    icon: "book-open",
  },
  timing: {
    name: "Firmware timing budget check",
    explains:
      "The timing figures a firmware module declares fit its update period and the budget the plan declares; it compares declared numbers only, and only warns.",
    short: "Firmware timing",
    icon: "clock",
  },
};

/** The words for a check name as recorded; an unknown name is shown as written. */
export function checkWords(name: string): CheckWords {
  return (
    (CHECK_WORDS as Readonly<Record<string, CheckWords>>)[name] ?? {
      name,
      explains: "",
      short: name,
      icon: "list-checks",
    }
  );
}
