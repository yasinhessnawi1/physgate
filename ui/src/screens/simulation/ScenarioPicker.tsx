/**
 * Choosing what the screen shows: a tab per design area that recorded a simulation, the area's
 * design task where it has several, and one simulation of it from a list grouped by the role's
 * own groups, with the previous and the next one beside it. The try shown is always named, with
 * where it stands. Only the attempt that was merged is offered at first; earlier tries are one
 * switch away, and always shown while the run is going. Every choice is an address, so a link
 * opens the same chart.
 */
import { useId, useState } from "react";

import type { Result } from "../../api/client";
import { Button } from "../../design/components/actions/Button";
import type {
  AttemptRecord,
  AttemptRecords,
  ListedAttempt,
  SeriesListing,
  Unread,
} from "../../api/series";
import { Term } from "../../design/components/help/Term";
import { ErrorState, LoadingState } from "../../design/components/status/States";
import {
  ATTEMPT_TAG_WORDS,
  heldWords,
  noSimulationsIn,
  ofWords,
  recordsCount,
  SERIES_COPY,
  setAsideWords,
  supersededWords,
  unreadWords,
} from "../../words/series";
import { recordAddress } from "../common/addresses";
import {
  type Area,
  areaOf,
  attemptTag,
  groupsOf,
  openingAttempt,
  openingSubtask,
  type Wait,
} from "./model";
import { withoutAbsolutePaths } from "./paths";
import { Tag } from "./Tag";

const TAG_ICONS = {
  merged: "git-pull-request-arrow",
  "refused-before-gate": "ban",
  "merged-earlier": "minus",
  "not-merged": "minus",
  "set-aside": "clock",
  "waiting-limit": "clock",
  "in-progress": "clock",
} as const;

/** A record's name in the list: the role's own title, or the sentence of why it is not shown. */
function optionWords(record: AttemptRecord): string {
  if (record.kind === "shown") return record.title;
  if (record.kind === "unread") return unreadWords(record.error);
  const why =
    record.refused === "seal"
      ? SERIES_COPY.notWhatWasSealed
      : record.refused === "format"
        ? heldWords(record.error)
        : `${record.refused}: ${record.error}`;
  return `${why} (${record.recordId})`;
}

/** The tabs: one per design area that recorded a simulation, and one line for those that did not. */
function AreaTabs({
  areas,
  current,
  run,
}: {
  readonly areas: readonly Area[];
  readonly current: Area | undefined;
  readonly run: string;
}) {
  const recorded = areas.filter((a) => a.recorded);
  const none = areas.filter((a) => !a.recorded).map((a) => a.label);
  return (
    <div className="pg-sim-areas-row">
      <nav className="pg-sim-areas" aria-label={SERIES_COPY.areas}>
        {recorded.map((area) => {
          const subtask = openingSubtask(area);
          const attempt = subtask === undefined ? undefined : openingAttempt(subtask.attempts);
          const on = area === current;
          return (
            <a
              key={area.role ?? ""}
              className={on ? "pg-sim-area pg-sim-on" : "pg-sim-area"}
              aria-current={on ? "page" : undefined}
              href={
                subtask === undefined || attempt === undefined
                  ? undefined
                  : recordAddress(run, subtask.subtaskId, attempt.attempt, null)
              }
            >
              {area.label}
            </a>
          );
        })}
      </nav>
      {none.length > 0 && <p className="pg-sim-none">{noSimulationsIn(none)}</p>}
    </div>
  );
}

/** The area's design tasks, where it has more than one. */
function Tasks({
  area,
  chosen,
  run,
  names,
  replaced,
}: {
  readonly area: Area;
  readonly chosen: ListedAttempt;
  readonly run: string;
  readonly names: ReadonlyMap<string, string>;
  readonly replaced: ReadonlySet<string>;
}) {
  if (area.subtasks.length < 2) return null;
  return (
    <nav className="pg-sim-tasks" aria-label={SERIES_COPY.task}>
      <span className="pg-sim-label">{SERIES_COPY.task}</span>
      {area.subtasks.map(({ subtaskId, attempts }) => {
        const on = subtaskId === chosen.subtaskId;
        const opening = openingAttempt(attempts);
        return (
          <a
            key={subtaskId}
            className={on ? "pg-sim-task pg-sim-on" : "pg-sim-task"}
            aria-current={on ? "true" : undefined}
            href={recordAddress(run, subtaskId, opening?.attempt ?? 1, null)}
          >
            {names.get(subtaskId) ?? SERIES_COPY.task}
            {replaced.has(subtaskId) && ` · ${SERIES_COPY.replacedTask}`}
          </a>
        );
      })}
    </nav>
  );
}

/** The tries of the chosen task, each with its neutral tag: shown when asked for. */
function Tries({
  attempts,
  chosen,
  run,
  going,
  wait,
}: {
  readonly attempts: readonly ListedAttempt[];
  readonly chosen: ListedAttempt;
  readonly run: string;
  readonly going: boolean;
  readonly wait: Wait | null;
}) {
  return (
    <ul className="pg-sim-attempts" aria-label={SERIES_COPY.tries}>
      {attempts.map((attempt) => {
        const on = attempt.attempt === chosen.attempt;
        const tag = attemptTag(attempt, attempts, going, wait);
        return (
          <li key={attempt.attempt}>
            <a
              className={on ? "pg-sim-attempt pg-sim-on pg-hit" : "pg-sim-attempt pg-hit"}
              aria-current={on ? "true" : undefined}
              href={recordAddress(run, attempt.subtaskId, attempt.attempt, null)}
            >
              <span>Try {attempt.attempt}</span>
              <Tag icon={TAG_ICONS[tag]} kind={tag}>
                {ATTEMPT_TAG_WORDS[tag]}
              </Tag>
              <span className="pg-sim-count">
                {recordsCount(attempt.records.filter((r) => r.kind === "sealed").length, going)}
              </span>
            </a>
          </li>
        );
      })}
    </ul>
  );
}

/** The list of the attempt's simulations, grouped, with the previous and next beside it. */
function Scenarios({
  records,
  attempt,
  chosen,
  run,
}: {
  readonly records: AttemptRecords;
  readonly attempt: ListedAttempt;
  readonly chosen: string | null;
  readonly run: string;
}) {
  const id = useId();
  const [find, setFind] = useState("");
  const groups = groupsOf(records.records);
  const ordered = groups.flatMap((g) => g.records).filter((r) => r.recordId !== null);
  const at = ordered.findIndex((r) => r.recordId === chosen);
  const href = (record: AttemptRecord | undefined) =>
    record?.recordId == null
      ? undefined
      : recordAddress(run, attempt.subtaskId, attempt.attempt, record.recordId);
  const wanted = find.trim().toLowerCase();
  const kept = (record: AttemptRecord) =>
    wanted === "" ||
    record.recordId === chosen ||
    optionWords(record).toLowerCase().includes(wanted);
  const previous = at > 0 ? href(ordered[at - 1]) : undefined;
  const next = at >= 0 && at < ordered.length - 1 ? href(ordered[at + 1]) : undefined;
  return (
    <div className="pg-sim-scenarios">
      <div className="pg-sim-choose">
        <label className="pg-sim-label" htmlFor={`${id}-list`}>
          {SERIES_COPY.pickerLabel}
        </label>
        <span className="pg-field pg-sim-select">
          <select
            id={`${id}-list`}
            value={chosen ?? ""}
            onChange={(event) => {
              const to = recordAddress(run, attempt.subtaskId, attempt.attempt, event.target.value);
              window.location.hash = to.slice(1);
            }}
          >
            {groups.map((group) => {
              const shown = group.records.filter(kept);
              if (shown.length === 0) return null;
              return (
                <optgroup key={group.key} label={group.label}>
                  {shown.map((record, i) => (
                    <option
                      key={record.recordId ?? `unread-${String(i)}`}
                      value={record.recordId ?? ""}
                      disabled={record.recordId === null}
                    >
                      {optionWords(record)}
                    </option>
                  ))}
                </optgroup>
              );
            })}
          </select>
        </span>
        {ordered.length > 8 && (
          <div className="pg-sim-find">
            <label className="pg-visually-hidden" htmlFor={`${id}-find`}>
              {SERIES_COPY.pickerFind}
            </label>
            <span className="pg-field">
              <input
                id={`${id}-find`}
                type="search"
                autoComplete="off"
                placeholder={SERIES_COPY.pickerFindHint}
                aria-controls={`${id}-list`}
                value={find}
                onChange={(event) => {
                  setFind(event.target.value);
                }}
              />
            </span>
          </div>
        )}
        <span className="pg-sim-step">
          {previous === undefined ? (
            <Button size="sm" disabled>
              {SERIES_COPY.previous}
            </Button>
          ) : (
            <a className="pg-btn pg-btn-browse pg-btn-sm" href={previous}>
              {SERIES_COPY.previous}
            </a>
          )}
          <span className="pg-sim-count" aria-live="polite">
            {ofWords(at + 1, ordered.length)}
          </span>
          {next === undefined ? (
            <Button size="sm" disabled>
              {SERIES_COPY.next}
            </Button>
          ) : (
            <a className="pg-btn pg-btn-browse pg-btn-sm" href={next}>
              {SERIES_COPY.next}
            </a>
          )}
        </span>
      </div>
    </div>
  );
}

/** What the attempt's sessions set aside, and what a later session recorded again: folded. */
export function AttemptExtras({ attempt }: { readonly attempt: ListedAttempt }) {
  return (
    <>
      {attempt.setAside.length > 0 && (
        <details className="pg-details pg-sim-fold">
          <summary>
            {SERIES_COPY.setAsideTitle} · {attempt.setAside.length}
          </summary>
          <p className="pg-panel-note">
            <Term term="set-aside" />
          </p>
          <ul className="pg-sim-notes">
            {attempt.setAside.map((entry, i) =>
              entry.kind === "unread" ? (
                <li key={`u${String(i)}`}>{unreadWords(entry.error)}</li>
              ) : (
                <li key={`${entry.sessionId}/${entry.name}/${String(i)}`}>
                  <span>{setAsideWords(entry.how, withoutAbsolutePaths(entry.reason))}</span>
                  <span className="pg-sim-file">{entry.name}</span>
                </li>
              ),
            )}
          </ul>
        </details>
      )}
      {attempt.superseded.length > 0 && (
        <details className="pg-details pg-sim-fold">
          <summary>
            {SERIES_COPY.supersededTitle} · {attempt.superseded.length}
          </summary>
          <p className="pg-panel-note">
            <Term term="superseded" />
          </p>
          <ul className="pg-sim-notes">
            {attempt.superseded.map((entry, i) => (
              <li key={`s${String(i)}`}>
                {entry.kind === "unread"
                  ? unreadWords(entry.error)
                  : supersededWords(entry.recordId)}
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}

export function ScenarioPicker({
  listing,
  areas,
  run,
  chosen,
  record,
  records,
  recordsRoute,
  onRecordsAgain,
  names,
  going,
  wait,
  replaced,
}: {
  readonly listing: SeriesListing;
  readonly areas: readonly Area[];
  readonly run: string;
  readonly chosen: ListedAttempt;
  /** The record shown, by its id. */
  readonly record: string | null;
  /** The chosen attempt's records; ``null`` while read, or when it sealed none. */
  readonly records: Result<AttemptRecords> | null;
  readonly recordsRoute: string | null;
  readonly onRecordsAgain: () => void;
  readonly names: ReadonlyMap<string, string>;
  readonly going: boolean;
  /** What the chosen task waits for, where it is neither worked on nor over. */
  readonly wait: Wait | null;
  /** The tasks another took the place of when their module was started again. */
  readonly replaced: ReadonlySet<string>;
}) {
  const area = areaOf(areas, chosen.subtaskId);
  const attempts = area?.subtasks.find((s) => s.subtaskId === chosen.subtaskId)?.attempts ?? [
    chosen,
  ];
  const earlier = openingAttempt(attempts)?.attempt !== chosen.attempt;
  const [tries, setTries] = useState(earlier);
  const tag = attemptTag(chosen, attempts, going, wait);
  const unread = listing.attempts.filter((a): a is Unread => a.kind === "unread");
  return (
    <div className="pg-sim-picker">
      <AreaTabs areas={areas} current={area} run={run} />
      <nav className="pg-sim-pick" aria-label={SERIES_COPY.title}>
        {area !== undefined && (
          <Tasks area={area} chosen={chosen} run={run} names={names} replaced={replaced} />
        )}
        <p className="pg-sim-shown-try">
          <span>Try {chosen.attempt}</span>{" "}
          <Tag icon={TAG_ICONS[tag]} kind={tag}>
            {ATTEMPT_TAG_WORDS[tag]}
          </Tag>
          {replaced.has(chosen.subtaskId) && (
            <span className="pg-muted"> · {SERIES_COPY.replacedModule}</span>
          )}
        </p>
        {chosen.records.length === 0 ? (
          <p className="pg-panel-empty">{SERIES_COPY.noSealed}</p>
        ) : records === null ? (
          <LoadingState reading={SERIES_COPY.readingRun} rows={1} />
        ) : !records.ok ? (
          <ErrorState
            title={SERIES_COPY.attemptError}
            {...records.refusal}
            route={recordsRoute}
            onRetry={onRecordsAgain}
          />
        ) : (
          <Scenarios records={records.value} attempt={chosen} chosen={record} run={run} />
        )}
        {attempts.length > 1 && !going && (
          <label className="pg-sim-tries-switch">
            <input
              type="checkbox"
              checked={tries}
              onChange={(event) => {
                setTries(event.target.checked);
              }}
            />
            {SERIES_COPY.earlierTries}
          </label>
        )}
        {/* While the run is going, its tries and their counts so far are always shown. */}
        {((tries && attempts.length > 1) || going) && (
          <Tries attempts={attempts} chosen={chosen} run={run} going={going} wait={wait} />
        )}
        {unread.map((entry, i) => (
          <p key={`unread-${String(i)}`} className="pg-sim-unread">
            {SERIES_COPY.unreadAttempt}: {entry.error}
          </p>
        ))}
      </nav>
    </div>
  );
}
