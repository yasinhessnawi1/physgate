/**
 * The fixed rules of a run in which no person decides, each as a sentence of its act. The rule
 * is named as the one who acted, always: a page never tells one as a person's decision. A Python
 * test holds the names to the harness's own list.
 */

/** Each rule's act on ``task`` ("the control task"), after "A fixed rule ". */
const RULE_ACTS: Readonly<Record<string, (task: string) => string>> = {
  no_verdict_rejected: (t) => `rejected the last try of ${t}: its review reached no verdict`,
  blocked_rejected: (t) => `rejected the last try of ${t}: its review stayed blocked`,
  blocked_refused: () => "refused a review that ended blocked, and had it judged again",
  ended_to_restart: (t) => `ended ${t} with nothing accepted, so that it can be started again`,
  restart_replan: (t) => `had ${t} started again`,
  restart_refused: (t) => `could not start ${t} again`,
  merge_unapproved: (t) =>
    `accepted the last try of ${t} into the design although its review did not pass: this module is unapproved`,
  ended_unmerged: (t) => `ended ${t} with nothing accepted into the design`,
  routed_back: (t) => `sent ${t} back for its next try`,
  sign_off_auto: (t) => `signed the values of ${t}: no person signed them`,
  part_make_and_find: () => "chose to have a part both made and found",
  part_have_from_sheet: () => "took a part as on hand, with the values the parts sheet states",
  part_blocked_make_and_find: () =>
    "took back the values stated for a part, and has it both made and found",
  plan_released: () => "let the plan run although its review did not pass",
  arbitration_sizing: () => "kept sizing's value in a dispute",
  contract_producer: () =>
    "kept the work of the module that hands a value over; the other one does its part again",
  integration_recorded: () => "recorded that the whole design failed the gate, and changed nothing",
  limit_resumed: () => "let the run go on once the usage limit had reset",
};

/** The rules with a sentence of their own, by the names the record gives them. */
export const RULE_NAMES: readonly string[] = Object.keys(RULE_ACTS);

/**
 * A rule's line as a sentence. ``took`` is whether its decision was taken: a rule's line is
 * written before its decision, and one whose decision was refused or never written did nothing.
 */
export function ruleRowWords(rule: string, task: string | null, took: boolean): string {
  const act = RULE_ACTS[rule]?.(task === null ? "the design task" : `the ${task}`);
  if (!took)
    return "A fixed rule of the run was due to decide here, and its decision was not taken";
  return `A fixed rule ${act ?? `of the run decided (${rule.replace(/_/g, " ")})`}`;
}
