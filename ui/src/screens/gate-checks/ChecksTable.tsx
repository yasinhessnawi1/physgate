/**
 * The gate's per-check records, read the way an engineer reads a test report: at the top one
 * headline and one card per kind of check, each with a bar of what passed on a real value, what
 * had nothing to check, what the gate could not judge and what failed; below, a table of three
 * columns (the check in words with what it looked at, its outcome in the mode it ran in, the
 * value against its limit), grouped by the design task and try the gate call came from. The
 * gate's own sentence for a record, its id and what the reviewer said of the work are one click
 * away in each row's fold; a failed check's fold is open. Records of one
 * check over one subject in one call, with one outcome, read as one row with their count.
 */
import type { CheckName as CheckKind, GateCheck } from "../../api/run";
import { CHECK_NAMES } from "../../api/run";
import { Id } from "../../design/components/data/Id";
import type { Source } from "../../design/components/data/source";
import { Icon } from "../../design/components/icons/Icon";
import { GateOutcome } from "../../design/components/verdict/GateMode";
import { tallyOfChecks } from "../../design/tally";
import { CHECK_WORDS, RELEASE_GROUP } from "../../words/checks";
import { Bound, CheckName, checkId, Measured, sentenceOf, subjectOf } from "../common/checks";

/**
 * Which records a filter keeps: the problems (what failed or warned), what the gate could not
 * judge, everything, or everything that did not pass.
 */
export type Filter = "problems" | "unchecked" | "all" | "not-passed";

export function kept(
  checks: readonly GateCheck[],
  filter: Filter,
  kind: CheckKind | null = null,
): readonly GateCheck[] {
  const ofKind = kind === null ? checks : checks.filter((c) => c.name === kind);
  if (filter === "problems")
    return ofKind.filter((c) => c.outcome === "fail" || c.outcome === "warn");
  if (filter === "not-passed") return ofKind.filter((c) => c.outcome !== "pass");
  if (filter === "unchecked") return ofKind.filter((c) => c.outcome === "unchecked");
  return ofKind;
}

/**
 * What the reviewer said of the work, in words. A try is reviewed after its gate call; the whole
 * design's call comes after the reviews of the tries that wrote it. ``null`` is a record with no
 * pass or fail from a reviewer: not reviewed, or a review that reached no verdict.
 */
function reviewer(check: GateCheck): string {
  const passed = check.reviewerHadPassed;
  if (passed === null) return "No pass or fail from a reviewer is recorded.";
  if (check.subtask === "integration")
    return passed
      ? "The reviewer of the try that wrote it had approved that try, before this check."
      : "The reviewer of the try that wrote it had not approved that try, before this check.";
  return passed
    ? "The reviewer of this try approved it, after the gate."
    : "The reviewer of this try did not approve it, after the gate.";
}

/** The gate call a record came from, in words: the design task and its try, or the whole robot. */
export function callOf(check: GateCheck, names: ReadonlyMap<string, string>): string {
  return check.subtask === "integration"
    ? "The whole design, after every design task was accepted"
    : `${names.get(check.subtask) ?? check.subtask} · try ${String(check.attempt ?? "")}`;
}

/** What makes two records of one gate call alike enough to share a row. */
function alike(check: GateCheck): string {
  return [
    check.name,
    String(check.check),
    subjectOf(check),
    check.mode,
    check.outcome,
    String(check.reviewerHadPassed),
  ].join("|");
}

/** Consecutive records alike, each run of them one row. */
export function rowsOf(checks: readonly GateCheck[]): readonly (readonly GateCheck[])[] {
  const rows: GateCheck[][] = [];
  for (const check of checks) {
    const last = rows.at(-1);
    const first = last?.[0];
    if (last !== undefined && first !== undefined && alike(first) === alike(check))
      last.push(check);
    else rows.push([check]);
  }
  return rows;
}

/** The figures a person reads first, from the one tally: what passed on a value, and the rest. */
export interface Headline {
  readonly passedOnValues: number;
  readonly nothingToCheck: number;
  readonly failed: number;
  readonly warned: number;
  readonly unchecked: number;
}

export function headlineOf(checks: readonly GateCheck[]): Headline {
  const t = tallyOfChecks(checks);
  const nothing = t.overNothing ?? 0;
  return {
    passedOnValues: t.pass - nothing,
    nothingToCheck: nothing,
    failed: t.fail,
    warned: t.warn,
    unchecked: t.unchecked,
  };
}

/**
 * The run's checks in one line of figures, each with its icon, colour and word. Under observe a
 * failure did not stop the work, and the line says so; while the run goes, the figures are so far.
 */
export function CheckHeadline({
  checks,
  observed,
  partial,
}: {
  readonly checks: readonly GateCheck[];
  readonly observed: boolean;
  readonly partial: boolean;
}) {
  const h = headlineOf(checks);
  const problem = observed ? "pg-headline-observed" : "pg-headline-fail";
  return (
    <p className="pg-check-headline">
      <span className="pg-headline-figure pg-headline-pass">
        <Icon name="check" />
        <strong>{h.passedOnValues}</strong>{" "}
        {observed ? "would have passed on real values" : "passed on real values"}
      </span>
      <span className={`pg-headline-figure ${h.failed > 0 ? problem : "pg-headline-quiet"}`}>
        <Icon name="x" />
        <strong>{h.failed}</strong> {observed ? "would have failed (not enforced)" : "failed"}
      </span>
      {h.warned > 0 && (
        <span className={`pg-headline-figure ${observed ? problem : "pg-headline-warn"}`}>
          <Icon name="circle-dot" />
          <strong>{h.warned}</strong> {observed ? "would have warned" : "warned"}
        </span>
      )}
      <span className="pg-headline-figure pg-headline-unchecked">
        <Icon name="minus" />
        <strong>{h.unchecked}</strong> not checked (no rule for them yet, or a value the rule needs
        is missing)
      </span>
      {partial && <span className="pg-headline-note">so far: the run is still going</span>}
    </p>
  );
}

/**
 * One card per kind of check the run recorded: its picture and short name, how many passed on a
 * real value, and a bar of the four kinds of record. Pressing a card narrows the table to it.
 */
export function CheckCards({
  checks,
  observed,
  chosen,
  onChoose,
}: {
  readonly checks: readonly GateCheck[];
  readonly observed: boolean;
  readonly chosen: CheckKind | null;
  readonly onChoose: (kind: CheckKind | null) => void;
}) {
  const kinds = CHECK_NAMES.filter((name) => checks.some((c) => c.name === name));
  return (
    <ul className="pg-check-cards" aria-label="Each kind of check">
      {kinds.map((kind) => {
        const h = headlineOf(checks.filter((c) => c.name === kind));
        const words = CHECK_WORDS[kind];
        const problems = h.failed + h.warned;
        const problemClass = observed ? "pg-headline-observed" : "pg-headline-fail";
        const parts = [
          `${String(h.passedOnValues)} ${observed ? "would have passed" : "passed"}`,
          ...(problems > 0
            ? [`${String(problems)} ${observed ? "would not have passed" : "did not pass"}`]
            : []),
          ...(h.nothingToCheck > 0 ? [`${String(h.nothingToCheck)} nothing to check`] : []),
          ...(h.unchecked > 0 ? [`${String(h.unchecked)} not checked`] : []),
        ];
        return (
          <li key={kind}>
            <button
              type="button"
              className="pg-check-card"
              aria-pressed={chosen === kind}
              title={words.explains}
              onClick={() => {
                onChoose(chosen === kind ? null : kind);
              }}
            >
              <span className="pg-check-card-head">
                <Icon name={words.icon} />
                {words.short}
              </span>
              {problems > 0 ? (
                <span className={`pg-check-card-figure ${problemClass}`}>
                  <Icon name="x" /> {problems}
                </span>
              ) : h.passedOnValues > 0 ? (
                <span className="pg-check-card-figure pg-headline-pass">
                  <Icon name="check" /> {h.passedOnValues}
                </span>
              ) : (
                // Nothing passed on a value and nothing failed: no tick, since nothing was shown right.
                <span className="pg-check-card-figure pg-headline-quiet">
                  <Icon name="minus" /> 0
                </span>
              )}
              <span className="pg-check-bar" aria-hidden="true">
                <span className="pg-bar-pass" style={{ flexGrow: h.passedOnValues }} />
                <span
                  className={observed ? "pg-bar-observed" : "pg-bar-fail"}
                  style={{ flexGrow: problems }}
                />
                <span className="pg-bar-nothing" style={{ flexGrow: h.nothingToCheck }} />
                <span className="pg-bar-unchecked" style={{ flexGrow: h.unchecked }} />
              </span>
              <span className="pg-check-card-label">{parts.join(" · ")}</span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

/**
 * The counts a person cannot read alone, in a sentence each: what "not checked" means, and what
 * "nothing to check" is. Nothing is said of a count that is zero.
 */
export function CountsExplained({
  unchecked,
  overNothing,
}: {
  readonly unchecked: number;
  readonly overNothing: number;
}) {
  if (unchecked === 0 && overNothing === 0) return null;
  return (
    <ul className="pg-panel-note pg-counts-explained">
      {unchecked > 0 && (
        <li>
          Not checked ({unchecked}): the gate has no rule for these values yet, for example a
          quantity its catalogue does not know, or the design leaves out a value the rule needs,
          which can be added. They are neither passed nor failed. What the gate wrote beside each
          one says which it is.
        </li>
      )}
      {overNothing > 0 && (
        <li>
          Nothing to check ({overNothing}): the check ran but found no value to look at; the gate
          wrote it as a pass, but no value was shown to be right.
        </li>
      )}
    </ul>
  );
}

function CheckRow({ row }: { readonly row: readonly GateCheck[] }) {
  const [check] = row;
  if (check === undefined) return null;
  const many = row.length > 1;
  const passed = check.outcome === "pass";
  return (
    <tr>
      <td className="pg-wrap">
        <CheckName check={check} />
        {many && <span className="pg-check-count">{row.length} records</span>}
        <details className="pg-details pg-check-fold" open={check.outcome === "fail"}>
          <summary>{passed ? "Details" : "What the gate wrote"}</summary>
          {!passed &&
            (many ? (
              <ul className="pg-why-list">
                {row.map((c, i) => (
                  <li key={i} className="pg-why-line">
                    {sentenceOf(c.message)}
                  </li>
                ))}
              </ul>
            ) : (
              <span className="pg-why-line">{sentenceOf(check.message)}</span>
            ))}
          <span className="pg-why-line">{reviewer(check)}</span>
          <Id value={checkId(check)} copy={false} />
        </details>
      </td>
      <td>
        <GateOutcome mode={check.mode} outcome={check.outcome} />
      </td>
      <td className="pg-wrap">
        {many ? (
          <ul className="pg-measured-list">
            {row.map((c, i) => (
              <li key={i}>
                <span className="pg-measured">
                  <Measured check={c} />
                </span>
                <span className="pg-bound-line">
                  <Bound check={c} />
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <>
            <span className="pg-measured">
              <Measured check={check} />
            </span>
            <span className="pg-bound-line">
              <Bound check={check} />
            </span>
          </>
        )}
      </td>
    </tr>
  );
}

export function ChecksTable({
  checks,
  names,
  callLabel = (check) => callOf(check, names),
  label = "Gate checks",
  region = "Gate checks, by design task",
}: {
  readonly checks: readonly GateCheck[];
  /** Each subtask's name as a person reads it. */
  readonly names: ReadonlyMap<string, string>;
  /** What a gate call's own row says, from the first of its records. */
  readonly callLabel?: (check: GateCheck) => string;
  /** The table's name, and that of the region it scrolls in. */
  readonly label?: string;
  readonly region?: string;
  /** Where the records come from: the panel around the table shows it once. */
  readonly source?: Source;
}) {
  const calls: { key: string; label: string; rows: GateCheck[] }[] = [];
  for (const check of checks) {
    const key = String(check.seq);
    const last = calls.at(-1);
    if (last?.key === key) last.rows.push(check);
    else calls.push({ key, label: callLabel(check), rows: [check] });
  }
  return (
    <div className="pg-table-wrap" role="region" aria-label={region} tabIndex={0}>
      <table className="pg-table pg-checks-table pg-checks-table-plain" aria-label={label}>
        <thead>
          <tr>
            <th scope="col">Check</th>
            <th scope="col">Outcome</th>
            <th scope="col">Value against its limit</th>
          </tr>
        </thead>
        {calls.map((group) => (
          <tbody key={group.key}>
            <tr className="pg-group-row">
              <th scope="rowgroup" colSpan={3}>
                {group.label}
              </th>
            </tr>
            {rowsOf(group.rows).map((row, index) => (
              <CheckRow key={`${group.key}-${String(index)}`} row={row} />
            ))}
          </tbody>
        ))}
      </table>
    </div>
  );
}

/**
 * The gate's check of the values a person stated, made once when the parts were released and again
 * where a value had to be stated again. It belongs to no design task and is no gate event, so it
 * stands apart from the table above, outside every filter, and the group says it is not counted.
 * Every record is shown, a finding that names no part among them. Nothing where there is none.
 */
export function ReleaseChecks({ checks }: { readonly checks: readonly GateCheck[] }) {
  if (checks.length === 0) return null;
  const rounds = [...new Set(checks.map((c) => c.seq))];
  return (
    <section className="pg-release-checks" aria-label={RELEASE_GROUP.title}>
      <h3 className="pg-panel-title">{RELEASE_GROUP.title}</h3>
      <p className="pg-panel-note">{RELEASE_GROUP.about}</p>
      <ChecksTable
        checks={checks}
        names={new Map()}
        label={RELEASE_GROUP.title}
        region={`${RELEASE_GROUP.title}, as a table`}
        callLabel={(check) =>
          rounds.length === 1
            ? RELEASE_GROUP.call
            : `${RELEASE_GROUP.call}, check ${String(rounds.indexOf(check.seq) + 1)} of ${String(rounds.length)}`
        }
      />
    </section>
  );
}
