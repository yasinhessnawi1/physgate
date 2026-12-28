import type { RunConfig } from "../../api/records";
import { settingName } from "../../words/runSettings";

/**
 * The runs a gated run can be read against: the same brief, by digest, and the same seed, in a
 * different gate mode. Only these are offered, and the operator picks one; nothing is paired
 * silently, because two runs that differ in more than the mode say nothing about the mode: what
 * else differs is read from the two recorded configurations (``differences``) and said.
 */
export function pairable(
  chosen: RunConfig,
  configs: ReadonlyMap<string, RunConfig>,
): readonly (readonly [string, RunConfig])[] {
  return [...configs.entries()]
    .filter(
      ([, c]) =>
        c.runId !== chosen.runId &&
        c.briefSha256 === chosen.briefSha256 &&
        c.seed === chosen.seed &&
        c.gateMode !== chosen.gateMode,
    )
    .sort(([a], [b]) => a.localeCompare(b));
}

/** The settings two runs read against each other are expected to differ in. */
const EXPECTED: readonly string[] = ["run_id", "gate_mode"];

function isRecord(value: unknown): value is Readonly<Record<string, unknown>> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** A value as one text whatever order its fields were written in. */
function canonical(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (isRecord(value))
    return `{${Object.keys(value)
      .sort()
      .map((key) => `${JSON.stringify(key)}:${canonical(value[key])}`)
      .join(",")}}`;
  return value === undefined ? "absent" : JSON.stringify(value);
}

/** Each setting by its place: the commit apart from the checkout's state, and each model apart. */
function settingsOf(recorded: Readonly<Record<string, unknown>>): ReadonlyMap<string, string> {
  const found = new Map<string, string>();
  for (const [key, value] of Object.entries(recorded)) {
    if (EXPECTED.includes(key)) continue;
    if (key === "harness" && isRecord(value)) {
      const { commit, ...rest } = value;
      found.set("harness.commit", canonical(commit));
      found.set("harness", canonical(rest));
    } else if (key === "models" && isRecord(value)) {
      for (const [kind, models] of Object.entries(value))
        if (isRecord(models))
          for (const [role, model] of Object.entries(models))
            found.set(`models.${kind}.${role}`, canonical(model));
        else found.set(`models.${kind}`, canonical(models));
    } else found.set(key, canonical(value));
  }
  return found;
}

/**
 * What two runs' recorded configurations differ in besides the gate's mode, each setting named
 * once in words and never by its value. A setting only one of them recorded is a difference.
 * ``null`` where a configuration was not kept whole, so what else differs is not known.
 */
export function differences(a: RunConfig, b: RunConfig): readonly string[] | null {
  if (a.recorded === undefined || b.recorded === undefined) return null;
  const [mine, theirs] = [settingsOf(a.recorded), settingsOf(b.recorded)];
  const paths = new Set([...mine.keys(), ...theirs.keys()]);
  return [
    ...new Set([...paths].filter((path) => mine.get(path) !== theirs.get(path)).map(settingName)),
  ];
}
