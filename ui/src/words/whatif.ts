/**
 * The words of the what-if section of the Simulation screen: its sentences for each state, its
 * form's labels, and what each of the model's numbers is called.
 *
 * Every figure a sentence holds is a value the server sent, spelled by the one value label every
 * quantity uses, with its unit: none is computed here. The label a what-if is shown under is the
 * server's own and is never written here.
 */
import type { ParameterGroup } from "../api/whatif";
import { unitLabel, valueLabel } from "../design/quantity";
import { asSentence, inWords } from "./series";

/** Each kind of parameter, as the form's groups are headed. */
export const GROUP_WORDS: Readonly<Record<ParameterGroup, string>> = {
  law: "The exported law's coefficients",
  plant: "The plant's parameters",
};

/** The section's fixed sentences and labels. */
export const WHATIF_COPY = {
  title: "What-if on this run's exported design",
  /** What the section is called when it holds only a sentence: no export, or one refused. */
  noneLabel: "This run's exported design",
  lede: "Pick parameters of the model the export describes, give each a new value, and compute the model again beside its base. Nothing is written: not into the run, and not anywhere else.",
  reading: "whether this run has an exported design",
  readingRun: "the what-if",
  formError: "Whether this run has an exported design could not be read.",
  exportRefused: "The export beside this run is not shown.",
  readAgain: "Read again",
  now: "As exported",
  notANumber: "Write a decimal number, such as -1.2, 0.045 or 1e-3.",
  pickOne: "Pick at least one parameter to change.",
  compute: "Compute this what-if",
  busy: "Another what-if is being computed. Ask again when it has answered.",
  askAgain: "Ask again",
  notAResult:
    "A what-if, not a result of the design. The run recorded none of this, and nothing judged it.",
  baseComputed:
    "The base is computed, not recorded: the same model, computed here from the export's unchanged values. It is not a recording of the run.",
  restsTitle: "What the base rests on",
  changedTitle: "Changed for this what-if",
  from: "from",
  to: "to",
  numbersTitle: "The model's numbers, base and what-if",
  numberColumn: "Number",
  baseColumn: "Base (computed)",
  changedColumn: "What-if",
  baseKey: "Base, as exported: computed, not recorded",
  chartsLabel: "Charts of this what-if",
  numbersFold: "Numbers and every sample",
  changedKey: "What-if",
  steadySpeed: "Steady ground speed: the lowest sliding mean in the hold window",
  peakTilt: "Largest tilt from the push on",
  fall: "Fall",
  beyondLimit: "Updates whose command was beyond its limit, counted until a fall",
  fellFirst: "None: it fell first.",
  fellBeforePush: "None: it fell before the push.",
  didNotFall: "It did not fall.",
  fellAt: "It fell at",
} as const;

/** The most parameters one what-if may change, as the form says it. */
export function mostWords(most: number): string {
  return `At most ${String(most)} parameters can be changed in one what-if.`;
}

/** The label of the field a new value is typed in: the parameter in words, and its unit. */
export function newValueLabel(parameter: string, unit: string): string {
  return `New value of ${inWords(parameter)}, in ${unitLabel(unit)}`;
}

/** A change the server refused: that it was, then the server's own sentence. */
export function refusedWords(error: string): string {
  return `This what-if was refused. ${asSentence(error)}`;
}

/** An answer the page could not read, with the reason. */
export function notReadWords(error: string): string {
  return `The what-if could not be read. ${asSentence(error)}`;
}

/** The form's answer could not be read, with the reason. */
export function formErrorWords(error: string): string {
  return `${WHATIF_COPY.formError} ${asSentence(error)}`;
}

/** An export the server refused, with its own reason. */
export function exportRefusedWords(error: string): string {
  return `${WHATIF_COPY.exportRefused} ${asSentence(error)}`;
}

/** A trace of the base, as its series is named in the plot's data. */
export function baseSeries(title: string): string {
  return `${title}, base (computed)`;
}

/** A trace of the what-if, as its series is named in the plot's data. */
export function changedSeries(title: string): string {
  return `${title}, what-if`;
}

/** What a plot draws against what: "Tilt against time: the base and the what-if". */
export function plotSubtitle(title: string, x: string): string {
  return `${title} against ${inWords(x)}: the base and the what-if`;
}

/**
 * A plot's summary, from the columns the server sent alone: how many samples, over what span,
 * and which line is which. The values themselves are in the plot's data, row by row.
 */
export function plotSummary(
  title: string,
  x: { readonly name: string; readonly unit: string; readonly values: readonly number[] },
): string {
  const first = x.values[0];
  const last = x.values.at(-1);
  const span =
    first === undefined || last === undefined
      ? ""
      : ` from ${valueLabel(first)} ${unitLabel(x.unit)} to ${valueLabel(last)} ${unitLabel(x.unit)}`;
  return (
    `${title} against ${inWords(x.name)}: ${String(x.values.length)} samples${span}, twice. ` +
    "The solid line is the base, computed here from the export's unchanged values and not recorded. " +
    "The dashed line is the what-if. Every value of both is in the data."
  );
}
