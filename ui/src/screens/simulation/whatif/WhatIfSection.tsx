/**
 * A what-if on the run's exported design: its own labelled section of the Simulation screen,
 * below the run's records and never among them.
 *
 * The form is the server's closed list of parameters, grouped as the exported law's and the
 * plant's, each with its value as exported, its unit and its domain in the server's words. The
 * person picks some and types a new value for each; the page checks only that a value is a
 * decimal number the request can carry, and the server judges the rest and says why.
 *
 * The form says, in the server's words, which plant is stepped (the evaluation's frozen plant,
 * never the run's own model of itself) and that only the nominal lane is; a what-if's numbers
 * are shown beside what the model bears of them.
 *
 * One what-if is a read: the model computed as exported (the base) and with the changes, drawn
 * as one plot per trace with the base solid and the what-if dashed, one chart at a time as the
 * records are, always under the server's label, shown as sent. The base is computed, not recorded, and the section says so in full.
 * Nothing here writes, nothing is added to the run's records, and nothing is given a verdict.
 *
 * A run with no export beside it, or with one the server refuses, shows the server's sentence
 * and nothing else: no form and no what-if element.
 */
import "./whatif.css";

import { type SyntheticEvent, useId, useMemo, useState } from "react";

import {
  carriesNumber,
  changesSegment,
  formRoute,
  type Numbers,
  type OfferedForm,
  type Parameter,
  PARAMETER_GROUPS,
  whatIfForm,
  whatIfRoute,
  type WhatIfRun,
  whatIfRun,
} from "../../../api/whatif";
import { Button } from "../../../design/components/actions/Button";
import { Id } from "../../../design/components/data/Id";
import { Quantity } from "../../../design/components/data/Quantity";
import { sourceAttribute } from "../../../design/components/data/source";
import { ChartStrip } from "../../../design/components/plot/ChartStrip";
import { Plot, PlotTable } from "../../../design/components/plot/Plot";
import { PlotFrame } from "../../../design/components/plot/PlotFrame";
import { Sparkline } from "../../../design/components/plot/Sparkline";
import { StateBanner } from "../../../design/components/status/StateBanner";
import { LoadingState, type Refusal } from "../../../design/components/status/States";
import { WhatIfMarker } from "../../../design/components/status/WhatIfMarker";
import type { Quantity as QuantityValue } from "../../../design/quantity";
import { quantityLabel } from "../../../words/humanise";
import { asSentence } from "../../../words/series";
import {
  exportRefusedWords,
  formErrorWords,
  GROUP_WORDS,
  mostWords,
  newValueLabel,
  notReadWords,
  refusedWords,
  WHATIF_COPY,
} from "../../../words/whatif";
import { useJson } from "../../common/read";
import { exportSource, plotsOf } from "./plots";

/** A sentence that stands where a form or a what-if would: neutral ink, never an alarm. */
function Said({
  words,
  again,
  onAgain,
}: {
  readonly words: string;
  readonly again?: string;
  readonly onAgain?: () => void;
}) {
  return (
    <div className="pg-state pg-wi-said" role="status">
      <p className="pg-wi-said-words">{words}</p>
      {again !== undefined && onAgain !== undefined && <Button onClick={onAgain}>{again}</Button>}
    </div>
  );
}

/** The statuses the server answers a refused change with: its sentence is the whole story. */
const REFUSED = new Set([404, 422]);

/** A what-if the server did not compute, or the page could not read: why, and asking again. */
function NotComputed({
  refusal,
  onAgain,
}: {
  readonly refusal: Refusal;
  readonly onAgain: () => void;
}) {
  if (REFUSED.has(refusal.status)) return <Said words={refusedWords(refusal.error)} />;
  if (refusal.status === 503)
    return <Said words={WHATIF_COPY.busy} again={WHATIF_COPY.askAgain} onAgain={onAgain} />;
  return (
    <Said words={notReadWords(refusal.error)} again={WHATIF_COPY.askAgain} onAgain={onAgain} />
  );
}

/** One of a computation's numbers: the value with its unit, or what a missing one means. */
function NumberCell({
  value,
  missing,
  lead,
  changed,
}: {
  readonly value: QuantityValue | null;
  readonly missing: string;
  readonly lead?: string;
  readonly changed: boolean;
}) {
  if (value === null) return <span>{missing}</span>;
  return (
    <span className="pg-wi-number">
      {lead !== undefined && <span>{lead}</span>}
      <Quantity {...value} whatIf={changed} />
    </span>
  );
}

/** A computation's four numbers, in the order the table lists them. */
function cells(numbers: Numbers, changed: boolean) {
  return [
    <NumberCell
      key="steady"
      value={numbers.steadySpeed}
      missing={WHATIF_COPY.fellFirst}
      changed={changed}
    />,
    <NumberCell
      key="peak"
      value={numbers.peakTiltAfterPush}
      missing={WHATIF_COPY.fellBeforePush}
      changed={changed}
    />,
    <NumberCell
      key="fall"
      value={numbers.fellAt}
      missing={WHATIF_COPY.didNotFall}
      lead={WHATIF_COPY.fellAt}
      changed={changed}
    />,
    <NumberCell key="limit" value={numbers.updatesBeyondTheLimit} missing="" changed={changed} />,
  ];
}

const NUMBER_ROWS = [
  WHATIF_COPY.steadySpeed,
  WHATIF_COPY.peakTilt,
  WHATIF_COPY.fall,
  WHATIF_COPY.beyondLimit,
] as const;

/**
 * One what-if as drawn: the server's label, the marker, what was changed, the plots, the two
 * computations' numbers side by side, and what the base rests on.
 */
export function WhatIfResult({
  run,
  runId,
  figures,
}: {
  readonly run: WhatIfRun;
  readonly runId: string;
  /** What the numbers are given to, in the server's words, shown by the numbers' table. */
  readonly figures: string;
}) {
  const source = useMemo(() => exportSource(runId, run.lawCommit), [runId, run.lawCommit]);
  const plots = useMemo(() => plotsOf(run, source), [run, source]);
  const base = cells(run.baseNumbers, false);
  const changed = cells(run.numbers, true);
  return (
    <article className="pg-wi-result" data-source={sourceAttribute(source)}>
      <StateBanner kind="whatif" title={run.label} />
      <p className="pg-wi-mark">
        <WhatIfMarker />
        <span>{WHATIF_COPY.notAResult}</span>
      </p>
      <p className="pg-wi-base">{WHATIF_COPY.baseComputed}</p>
      <section className="pg-wi-part" aria-label={WHATIF_COPY.changedTitle}>
        <h3 className="pg-wi-part-title">{WHATIF_COPY.changedTitle}</h3>
        <ul className="pg-list">
          {run.changed.map((change) => (
            <li key={change.name} className="pg-wi-changed" data-parameter={change.name}>
              <span>{quantityLabel(change.name)}</span> <Id value={change.name} copy={false} />{" "}
              <span className="pg-muted">{WHATIF_COPY.from}</span>
              <Quantity {...change.old} />
              <span className="pg-muted">{WHATIF_COPY.to}</span>
              <Quantity {...change.new} whatIf />
            </li>
          ))}
        </ul>
      </section>
      <div className="pg-wi-plots">
        <ChartStrip
          label={WHATIF_COPY.chartsLabel}
          charts={plots.map((plot) => ({
            key: plot.key,
            title: plot.title,
            thumb: <Sparkline spec={plot.spec} />,
          }))}
        >
          {(key) => {
            const plot = plots.find((p) => p.key === key);
            if (plot === undefined) return null;
            return (
              <PlotFrame
                title={plot.title}
                layout="fold"
                numbersLabel={WHATIF_COPY.numbersFold}
                legend={
                  <>
                    <span className="pg-wi-key">
                      <span className="pg-wi-swatch pg-wi-swatch-base" aria-hidden="true" />
                      {WHATIF_COPY.baseKey}
                    </span>
                    <span className="pg-wi-key">
                      <span className="pg-wi-swatch pg-wi-swatch-changed" aria-hidden="true" />
                      {WHATIF_COPY.changedKey}
                    </span>
                  </>
                }
                summary={plot.summary}
                source={source}
                whatIf
                plot={<Plot spec={plot.spec} height={340} />}
                data={<PlotTable spec={plot.spec} />}
              />
            );
          }}
        </ChartStrip>
      </div>
      <section className="pg-wi-part" aria-label={WHATIF_COPY.numbersTitle}>
        <h3 className="pg-wi-part-title">{WHATIF_COPY.numbersTitle}</h3>
        <table className="pg-table pg-wi-numbers" aria-label={WHATIF_COPY.numbersTitle}>
          <thead>
            <tr>
              <th scope="col">{WHATIF_COPY.numberColumn}</th>
              <th scope="col">{WHATIF_COPY.baseColumn}</th>
              <th scope="col">{WHATIF_COPY.changedColumn}</th>
            </tr>
          </thead>
          <tbody>
            {NUMBER_ROWS.map((name, i) => (
              <tr key={name}>
                <th scope="row" className="pg-wi-number-name">
                  {name}
                </th>
                <td className="pg-wrap">{base[i]}</td>
                <td className="pg-wrap">{changed[i]}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="pg-panel-note pg-wi-figures">{figures}</p>
      </section>
      <section className="pg-wi-part" aria-label={WHATIF_COPY.restsTitle}>
        <h3 className="pg-wi-part-title">{WHATIF_COPY.restsTitle}</h3>
        <p className="pg-wi-rests">{run.restsOn}</p>
      </section>
    </article>
  );
}

/** One parameter of the form: whether it is picked, and the new value typed for it. */
function Option({
  parameter,
  id,
  typed,
  locked,
  invalid,
  onPick,
  onType,
}: {
  readonly parameter: Parameter;
  readonly id: string;
  /** The text typed for it, or ``null`` while it is not picked. */
  readonly typed: string | null;
  /** Not picked, and no more may be: the most changes of one what-if are picked already. */
  readonly locked: boolean;
  readonly invalid: boolean;
  readonly onPick: (picked: boolean) => void;
  readonly onType: (text: string) => void;
}) {
  const picked = typed !== null;
  return (
    <li className="pg-wi-option" data-parameter={parameter.name} data-checked={picked}>
      <label className="pg-wi-pick">
        <input
          type="checkbox"
          checked={picked}
          disabled={locked}
          aria-describedby={`${id}-said`}
          onChange={(event) => {
            onPick(event.target.checked);
          }}
        />
        <span>{quantityLabel(parameter.name)}</span> <Id value={parameter.name} copy={false} />
      </label>
      <span className="pg-wi-exported" id={`${id}-said`}>
        <span className="pg-muted">{WHATIF_COPY.now}</span>
        <Quantity {...parameter.current} />
        <span className="pg-muted">{asSentence(parameter.domain)}</span>
      </span>
      {typed !== null && (
        <span className="pg-wi-new">
          <label htmlFor={`${id}-new`}>
            {newValueLabel(parameter.name, parameter.current.unit)}
          </label>
          <span className="pg-field pg-wi-field">
            <input
              id={`${id}-new`}
              inputMode="decimal"
              autoComplete="off"
              spellCheck={false}
              value={typed}
              aria-invalid={invalid}
              aria-describedby={invalid ? `${id}-problem` : undefined}
              onChange={(event) => {
                onType(event.target.value);
              }}
            />
          </span>
          {invalid && (
            <span className="pg-wi-problem" id={`${id}-problem`}>
              {WHATIF_COPY.notANumber}
            </span>
          )}
        </span>
      )}
    </li>
  );
}

/** The form over an export the server offers, and the what-if last asked for beneath it. */
function Offered({
  form,
  base,
  runId,
}: {
  readonly form: OfferedForm;
  readonly base: string;
  readonly runId: string;
}) {
  const id = useId();
  // The new value typed for each picked parameter, by name.
  const [typed, setTyped] = useState<ReadonlyMap<string, string>>(new Map());
  const [invalid, setInvalid] = useState<ReadonlySet<string>>(new Set());
  const [nonePicked, setNonePicked] = useState(false);
  const [segment, setSegment] = useState<string | null>(null);
  const asked = useJson(segment === null ? null : whatIfRoute(base, segment), whatIfRun);
  const busy = segment !== null && asked.result === null;
  const full = typed.size >= form.mostChanges;
  const optionId = (name: string) => `${id}-${name}`;

  const pick = (name: string, picked: boolean) => {
    const next = new Map(typed);
    if (picked) next.set(name, "");
    else next.delete(name);
    setTyped(next);
    setNonePicked(false);
    if (invalid.has(name)) setInvalid(new Set([...invalid].filter((n) => n !== name)));
  };
  const type = (name: string, text: string) => {
    setTyped(new Map(typed).set(name, text));
    if (invalid.has(name)) setInvalid(new Set([...invalid].filter((n) => n !== name)));
  };
  const compute = (event: SyntheticEvent) => {
    event.preventDefault();
    if (busy) return;
    // In the form's own order, each value as typed but for the space around it.
    const changes = form.parameters.flatMap((p) => {
      const value = typed.get(p.name);
      return value === undefined ? [] : [{ name: p.name, value: value.trim() }];
    });
    if (changes.length === 0) {
      setNonePicked(true);
      return;
    }
    const bad = changes.filter((c) => !carriesNumber(c.value)).map((c) => c.name);
    if (bad.length > 0) {
      setInvalid(new Set(bad));
      document.getElementById(`${optionId(bad[0] ?? "")}-new`)?.focus();
      return;
    }
    const next = changesSegment(changes, form.mostChanges);
    if (next === segment) asked.again();
    else setSegment(next);
  };

  return (
    <section
      className="pg-wi"
      aria-labelledby={`${id}-title`}
      data-source={sourceAttribute(exportSource(runId, form.lawCommit))}
    >
      <h2 className="pg-wi-title" id={`${id}-title`}>
        {WHATIF_COPY.title}
      </h2>
      <p className="pg-wi-lede">{WHATIF_COPY.lede}</p>
      <p className="pg-panel-note pg-wi-plant">{form.plant}</p>
      <p className="pg-panel-note pg-wi-lane">{form.lane}</p>
      <form className="pg-wi-form" onSubmit={compute} noValidate>
        <p className="pg-panel-note" id={`${id}-most`}>
          {mostWords(form.mostChanges)}
        </p>
        {PARAMETER_GROUPS.map((group) => {
          const parameters = form.parameters.filter((p) => p.group === group);
          if (parameters.length === 0) return null;
          return (
            <fieldset key={group} className="pg-wi-group">
              <legend className="pg-section-label">{GROUP_WORDS[group]}</legend>
              <ul className="pg-list">
                {parameters.map((p) => (
                  <Option
                    key={p.name}
                    parameter={p}
                    id={optionId(p.name)}
                    typed={typed.get(p.name) ?? null}
                    locked={full && !typed.has(p.name)}
                    invalid={invalid.has(p.name)}
                    onPick={(picked) => {
                      pick(p.name, picked);
                    }}
                    onType={(text) => {
                      type(p.name, text);
                    }}
                  />
                ))}
              </ul>
            </fieldset>
          );
        })}
        <div className="pg-wi-actions">
          <Button type="submit" icon="chart-line" disabled={busy} describedBy={`${id}-most`}>
            {WHATIF_COPY.compute}
          </Button>
          {nonePicked && <span className="pg-wi-problem">{WHATIF_COPY.pickOne}</span>}
        </div>
      </form>
      {busy ? (
        <LoadingState reading={WHATIF_COPY.readingRun} rows={1} />
      ) : asked.result === null ? null : asked.result.ok ? (
        <WhatIfResult run={asked.result.value} runId={runId} figures={form.figures} />
      ) : (
        <NotComputed refusal={asked.result.refusal} onAgain={asked.again} />
      )}
    </section>
  );
}

/** The section for the run at ``base``: reading, a sentence, or the form and its what-if. */
export function WhatIfSection({ base, runId }: { readonly base: string; readonly runId: string }) {
  const form = useJson(formRoute(base), whatIfForm);
  if (form.result === null) return <LoadingState reading={WHATIF_COPY.reading} rows={1} />;
  if (!form.result.ok)
    return (
      <Said
        words={formErrorWords(form.result.refusal.error)}
        again={WHATIF_COPY.readAgain}
        onAgain={form.again}
      />
    );
  const read = form.result.value;
  if (read.kind === "offered") return <Offered form={read} base={base} runId={runId} />;
  return (
    <section className="pg-wi-none" aria-label={WHATIF_COPY.noneLabel}>
      <p className="pg-muted">{read.kind === "none" ? read.why : exportRefusedWords(read.error)}</p>
    </section>
  );
}
