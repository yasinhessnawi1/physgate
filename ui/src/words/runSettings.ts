/**
 * What a run's recorded settings say in words: who reviewed, what was switched off, and in what
 * two runs differ. A setting the run did not record is never guessed at.
 */
import type { RunConfig } from "../api/records";
import { modelNames, quantityLabel } from "./humanise";

const OFF = "switched off for this run";

/** The reviewer key the plan's own reviewer is pinned under. */
const PLAN = "design";

/** Whether the run switched its modules' reviewers off. A model may still be pinned for them. */
export function reviewersOff(config: RunConfig): boolean {
  return config.reviewers === "off";
}

/**
 * The AI that reviewed, by name. A run whose reviewers were off still pins their models, and one
 * that did not review its plan may pin a plan reviewer: neither reviewed anything, so neither is
 * named. A run that recorded no such setting reads by the models it pinned.
 */
export function reviewedByWords(config: RunConfig): string {
  const { [PLAN]: plan, ...modules } = config.reviewerModels;
  const planned = plan === undefined || config.designReview === "off" ? {} : { [PLAN]: plan };
  if (!reviewersOff(config)) return modelNames({ ...modules, ...planned }) || "not recorded";
  const alone = modelNames(planned);
  return alone === ""
    ? `No reviewer: ${OFF}`
    : `${alone}, the plan alone; no module's reviewer: ${OFF}`;
}

/** What else the run switched off or left out on purpose, or ``null`` where it records nothing. */
export function switchedOffWords(config: RunConfig): string | null {
  const off = [
    ...(reviewersOff(config) ? ["the reviewers"] : []),
    ...(config.reviewers === "generalist" ? ["the reviewers' own rules and files for a role"] : []),
    ...(config.skills === "off" ? ["the roles' skill files"] : []),
    ...(config.hooks === "off" ? ["the hooks that hold the design rules"] : []),
  ];
  const parts = [
    ...(off.length === 0 ? [] : [off.join(", ")]),
    ...(config.ablation === true
      ? ["An ablation run: a part is left out on purpose, to measure what it does"]
      : []),
  ];
  return parts.length === 0 ? null : parts.join(". ");
}

/** What a setting is called, by its place in the record; any other is spelt out as written. */
const SETTING_NAMES: Readonly<Record<string, string>> = {
  "harness.commit": "The harness commit",
  harness: "The state of the harness's checkout",
  "models.decomposition": "The model that plans the design tasks",
  bounds: "The session limits (time, turns, tries)",
  limits: "The limits the harness sets itself",
  reviewers: "Who reviews the work",
  skills: "Whether the roles get their skill files",
  hooks: "Whether hooks hold the design rules",
  design_review: "Whether the plan is reviewed",
  autonomy: "Who takes the decisions",
  queue_decisions: "Whether a person's decisions act",
  review_repair_resumes: "How often a reviewer may correct a refused verdict",
  session_limit_end: "Whether a design session that reached its limit used up an attempt",
  target_head: "The target repository's starting commit",
  claude_version: "The session binary's version",
  os_layer: "The OS layer",
  auth: "The credential",
};

export function settingName(path: string): string {
  const role = /^models\.(roles|reviewers)\.(.+)$/.exec(path);
  if (role !== null)
    return role[1] === "roles"
      ? `The model the ${role[2] ?? ""} role runs on`
      : `The model the ${role[2] ?? ""} reviewer runs on`;
  return SETTING_NAMES[path] ?? quantityLabel(path);
}
