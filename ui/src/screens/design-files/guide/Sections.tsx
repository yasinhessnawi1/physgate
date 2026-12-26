/** The guide's other sections: the overview, the lists, the wiring, the programs and the tests. */
import { useMemo, useState } from "react";

import type {
  DoList,
  DoStep,
  Guide,
  GuideNote,
  RunEnd,
  ShoppingItem,
  Shown,
  Source,
  WiringStep,
} from "../../../api/buildGuide";
import { Button } from "../../../design/components/actions/Button";
import { Segmented } from "../../../design/components/actions/Segmented";
import { Icon } from "../../../design/components/icons/Icon";
import { wireCss } from "../../../guide3d/materials";
import {
  figure,
  FileLinks,
  NoPicture,
  Nothing,
  PartPicture,
  Picture,
  RightWhen,
  Safety,
  Sources,
  Tick,
  useWorld,
  Warning,
} from "./parts";
import { StageView, useStill } from "./StageView";
import { type Ticks, useTicks } from "./ticks";
import { GUIDE_COPY as COPY, isListed, type SectionId, SECTIONS } from "./words";

/** What says stop, not yet or ask is never done, so it has no tick and is not counted. */
const tickable = (one: { readonly stops: boolean }) => !one.stops;

/** The ticks a section holds, by their names. */
export function ticksOf(guide: Guide, section: SectionId): readonly string[] {
  const steps = (lists: readonly DoList[]) =>
    lists.flatMap((one) => one.steps.filter(tickable).map((step) => `do.${step.id}`));
  switch (section) {
    case "get":
      return guide.shopping.map((one) => `get.${one.id}`);
    case "print":
      return [
        ...guide.prints.map((one) => `print.${one.part}`),
        ...guide.making.map((one) => `make.${one.part}`),
      ];
    case "assemble":
      return guide.assembly.filter(tickable).map((one) => `assemble.${one.id}`);
    case "wire":
      return [
        ...steps(guide.wiringFirst === null ? [] : [guide.wiringFirst]),
        ...guide.wiring.filter(tickable).map((one) => `wire.${one.id}`),
        ...steps(guide.wiringChecks === null ? [] : [guide.wiringChecks]),
      ];
    case "program":
      return steps(guide.program);
    case "test":
      return steps(guide.tests);
    case "overview":
    case "fix":
      return [];
  }
}

export function doneIn(guide: Guide, section: SectionId, ticks: Ticks): readonly [number, number] {
  const all = ticksOf(guide, section);
  return [all.filter((id) => ticks.has(id)).length, all.length];
}

/** How the run ended, where that is more than that it finished. */
function Ended({ run }: { readonly run: RunEnd }) {
  if (run.state === "finished") return null;
  return (
    <section className="pg-guide-ended" aria-label={COPY.runEnd[run.state]}>
      <p>
        <strong>{COPY.runEnd[run.state]}</strong>
      </p>
      {run.why.map((one) => (
        <p key={one}>{one}</p>
      ))}
      {run.state === "unfinished" && (
        <ul>
          {run.modules.map((one) => (
            <li key={one.module}>
              <strong>{one.module}</strong>: {one.merged ? COPY.merged : COPY.notMerged}
              {one.shows !== null && `. ${one.shows}`}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function Overview() {
  const { guide, to } = useWorld();
  const ticks = useTicks();
  const [apart, setApart] = useState(0);
  const still = useStill();
  const [turning, setTurning] = useState(!still);
  // A new wish for less motion stops it; the end of one does not start it again.
  const [was, setWas] = useState(still);
  if (was !== still) {
    setWas(still);
    if (still) setTurning(false);
  }
  return (
    <>
      <div className="pg-guide-hero">
        {guide.instances.length > 0 && (
          <StageView
            show={{ kind: "whole", apart: apart / 100, turning }}
            onTaken={() => {
              setTurning(false);
            }}
          >
            <div className="pg-guide-walk">
              <label className="pg-guide-slider">
                <span>{COPY.apart}</span>
                <input
                  type="range"
                  min={0}
                  max={100}
                  step={1}
                  value={apart}
                  onChange={(event) => {
                    setApart(Number(event.currentTarget.value));
                  }}
                />
              </label>
              <Button
                icon={turning ? "pause" : "play"}
                onClick={() => {
                  setTurning((was) => !was);
                }}
              >
                {turning ? COPY.stop : COPY.turn}
              </Button>
            </div>
          </StageView>
        )}
        <div className="pg-guide-intro">
          <h2>{guide.title}</h2>
          <p className="pg-guide-summary">{guide.summary}</p>
          {guide.run !== null && (
            <>
              <Ended run={guide.run} />
              <p className="pg-guide-note">{COPY.from(guide.run.commit)}</p>
            </>
          )}
          <Safety of={guide.ruleWarnings} />
          <dl className="pg-guide-facts">
            {guide.facts.map((one) => (
              <div key={one.label}>
                <dt>{one.label}</dt>
                <dd>{figure(one.value)}</dd>
              </div>
            ))}
          </dl>
          <ol className="pg-guide-contents">
            {SECTIONS.filter((one) => one.id !== "overview" && isListed(guide, one.id)).map(
              (one) => {
                const [done, of] = doneIn(guide, one.id, ticks);
                return (
                  <li key={one.id}>
                    <a href={to(one.id)}>
                      <strong>{one.title}</strong>
                      <span>{done > 0 ? COPY.progress(done, of) : one.lead}</span>
                      <Icon name="arrow-right" />
                    </a>
                  </li>
                );
              },
            )}
          </ol>
        </div>
      </div>
      {guide.openPoints.length > 0 && (
        <section aria-label={COPY.openPoints}>
          <h3>{COPY.openPoints}</h3>
          <ul className="pg-guide-notes">
            {guide.openPoints.map((one) => (
              <li key={one.title}>
                <h4>{one.title}</h4>
                <p>{one.text}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
      <Found
        title={COPY.simulated}
        of={guide.foundAfter.filter((one) => bySimulation(one.source))}
      />
      <Found
        title={COPY.foundAfter}
        of={guide.foundAfter.filter((one) => !bySimulation(one.source))}
      />
      {guide.unplaced.length > 0 && (
        <section aria-label={COPY.noPosition}>
          <h3>{COPY.noPosition}</h3>
          <ul className="pg-guide-notes">
            {guide.unplaced.map((one) => (
              <li key={one.part}>
                <h4>{COPY.times(one.count, guide.parts.get(one.part)?.name ?? one.part)}</h4>
                <p>{one.why}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
      {guide.notes.length > 0 && (
        <section aria-label={COPY.goodToKnow}>
          <h3>{COPY.goodToKnow}</h3>
          <ul className="pg-guide-notes">
            {guide.notes.map((one) => (
              <li key={one.title}>
                <h4>{one.title}</h4>
                <p>{one.text}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
      {guide.changes.length > 0 && (
        <details className="pg-details pg-guide-changes">
          <summary>{COPY.changes}</summary>
          <ul className="pg-guide-notes">
            {guide.changes.map((one) => (
              <li key={one.title}>
                <h4>{one.title}</h4>
                <p>{one.text}</p>
              </li>
            ))}
          </ul>
        </details>
      )}
      <Sources
        of={[
          ...guide.facts,
          ...guide.openPoints,
          ...guide.foundAfter,
          ...guide.unplaced,
          ...guide.notes,
          ...guide.changes,
        ].map((one) => one.source)}
      />
    </>
  );
}

const bySimulation = (from: Source): boolean => from.kind === "found_after_the_run_by_a_simulation";

function Found({ title, of }: { readonly title: string; readonly of: readonly GuideNote[] }) {
  if (of.length === 0) return null;
  return (
    <section aria-label={title}>
      <h3>{title}</h3>
      <ul className="pg-guide-notes">
        {of.map((one) => (
          <li key={one.title}>
            <h4>{one.title}</h4>
            <p>{one.text}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}

type Filter = "all" | "lab" | "buy";

function Line({ item }: { readonly item: ShoppingItem }) {
  const ticks = useTicks();
  const { guide } = useWorld();
  // Every different thing the line gives has its own picture, and things of one name have one.
  const pictures = useMemo(
    (): readonly Shown[] => [
      ...[
        ...new Map(
          item.gives.map((part) => [guide.parts.get(part)?.name ?? part, part] as const),
        ).values(),
      ].map((part) => ({ kind: "part", part }) as const),
      ...item.supplies.map((supply) => ({ kind: "supply", supply }) as const),
    ],
    [item, guide],
  );
  // Of one thing by its name, all that the build takes of it: a row may give several kinds.
  const alike = new Set(item.gives.map((part) => guide.parts.get(part)?.name ?? part)).size === 1;
  const needed =
    alike && !item.counts.includes(null)
      ? item.counts.reduce<number>((sum, one) => sum + (one ?? 0), 0)
      : null;
  return (
    <li className="pg-guide-item" data-done={ticks.has(`get.${item.id}`)}>
      <Tick id={`get.${item.id}`} label={COPY.got(item.name)} />
      <span className="pg-guide-item-pictures">
        {pictures.map((one) => (
          <Picture
            key={`${one.kind} ${one.kind === "part" ? one.part : one.kind === "supply" ? one.supply : ""}`}
            of={one}
          />
        ))}
        {pictures.length === 0 && <NoPicture />}
      </span>
      <div className="pg-guide-item-words">
        <strong>{item.name}</strong> {item.lab && <span className="pg-guide-lab">{COPY.lab}</span>}
        {needed !== null && <p className="pg-guide-needed">{COPY.needed(needed)}</p>}
        <p>{item.why}</p>
        {item.note !== null && <p className="pg-guide-note">{item.note}</p>}
        <Safety of={item.ruleWarnings} />
      </div>
      <div className="pg-guide-item-shops">
        {item.price !== null && (
          <span className="pg-guide-price">
            {figure(item.price)}
            {item.priceEach ? ` ${COPY.each}` : ""}
          </span>
        )}
        {item.shops.map((shop) =>
          shop.url === null ? (
            <span key={shop.name}>{shop.name}</span>
          ) : (
            <a key={shop.name} href={shop.url} target="_blank" rel="noreferrer">
              {shop.name} <Icon name="external-link" size={12} />
            </a>
          ),
        )}
      </div>
    </li>
  );
}

export function Get() {
  const { guide } = useWorld();
  const ticks = useTicks();
  const [filter, setFilter] = useState<Filter>("all");
  const shown = guide.shopping.filter((one) => filter === "all" || (filter === "lab") === one.lab);
  const groups = [...new Set(shown.map((one) => one.group))];
  const [done, of] = doneIn(guide, "get", ticks);
  if (!isListed(guide, "get")) return <Nothing of="texts" />;
  return (
    <>
      <div className="pg-guide-bar">
        <Segmented
          label={COPY.filter}
          value={filter}
          onChange={setFilter}
          options={[
            { value: "all", label: COPY.everything },
            { value: "lab", label: COPY.askLab },
            { value: "buy", label: COPY.onlyBuy },
          ]}
        />
        <strong role="status">{COPY.leftToGet(of - done)}</strong>
      </div>
      <p className="pg-guide-lead">{COPY.labNote}</p>
      {guide.shopping.some((one) => one.supplies.length > 0) && (
        <p className="pg-guide-lead">{COPY.supplyNote}</p>
      )}
      {groups.map((group) => (
        <section key={group} aria-label={group}>
          <h3>{group}</h3>
          <ul className="pg-guide-items">
            {shown
              .filter((one) => one.group === group)
              .map((one) => (
                <Line key={one.id} item={one} />
              ))}
          </ul>
        </section>
      ))}
      {guide.shoppingNote !== null && <p className="pg-guide-lead">{guide.shoppingNote}</p>}
      <Sources
        of={guide.shopping.filter((one) => one.source.kind !== "maker").map((o) => o.source)}
      />
    </>
  );
}

export function Print() {
  const { guide } = useWorld();
  if (!isListed(guide, "print")) return <Nothing of="texts" />;
  return (
    <>
      <dl className="pg-guide-facts">
        {guide.printSettings.map((one) => (
          <div key={one.name}>
            <dt>{one.name}</dt>
            <dd>{typeof one.value === "string" ? one.value : figure(one.value)}</dd>
          </div>
        ))}
      </dl>
      <ul className="pg-guide-prints">
        {guide.prints.map((one) => {
          const name = guide.parts.get(one.part)?.name ?? one.part;
          return (
            <li key={one.part} className="pg-card">
              <PartPicture part={one.part} wide={520} tall={390} className="pg-guide-big" />
              <h3>
                {name} <span className="pg-guide-times">× {one.count}</span>
              </h3>
              <p>{one.text}</p>
              <FileLinks file={one.file} />
              <Tick id={`print.${one.part}`} label={COPY.printed_(name)}>
                {COPY.printed}
              </Tick>
            </li>
          );
        })}
      </ul>
      {guide.printNote !== null && <p className="pg-guide-lead">{guide.printNote}</p>}
      {guide.making.length > 0 && (
        <section aria-label={COPY.making}>
          <h3>{COPY.making}</h3>
          {guide.makingNote !== null && <p className="pg-guide-lead">{guide.makingNote}</p>}
          <ul className="pg-guide-prints">
            {guide.making.map((one) => {
              const name = guide.parts.get(one.part)?.name ?? one.part;
              return (
                <li key={one.part} className="pg-card">
                  <PartPicture part={one.part} wide={520} tall={390} className="pg-guide-big" />
                  <h3>
                    {name} <span className="pg-guide-times">× {one.count}</span>
                  </h3>
                  {one.material !== null && <p>{one.material}</p>}
                  <p>{one.text}</p>
                  <Safety of={one.ruleWarnings} />
                  <FileLinks file={one.file} />
                  <Tick id={`make.${one.part}`} label={COPY.made_(name)}>
                    {COPY.done}
                  </Tick>
                </li>
              );
            })}
          </ul>
        </section>
      )}
      <Sources
        of={[...guide.printSettings, ...guide.prints, ...guide.making].map((one) => one.source)}
      />
    </>
  );
}

/** One picture of the wiring: the pins by their printed names, joined in the wires' own colours. */
function Wiring({ step, at }: { readonly step: WiringStep; readonly at: number }) {
  return (
    <li className="pg-card pg-guide-wiring">
      <h3>
        <span className="pg-guide-number">{at + 1}</span> {step.title}
      </h3>
      {step.warning !== null && <Warning>{step.warning}</Warning>}
      <div className="pg-guide-ends">
        <div>
          {step.leftPart !== null && <PartPicture part={step.leftPart} />}
          <strong>{step.left}</strong>
        </div>
        <div>
          {step.rightPart !== null && <PartPicture part={step.rightPart} />}
          <strong>{step.right}</strong>
        </div>
      </div>
      <ul className="pg-guide-wires">
        {step.wires.map((wire, i) => (
          <li key={`${wire.start} ${wire.end}`}>
            <span className="pg-guide-pin">{wire.start}</span>
            <span className="pg-guide-line">
              <svg viewBox="0 0 100 32" preserveAspectRatio="none" aria-hidden="true">
                {["pg-guide-wire-rim", "pg-guide-wire"].map((name) => (
                  <path
                    key={name}
                    className={name}
                    d={i % 2 === 0 ? "M0 16C30 6 70 26 100 16" : "M0 16C30 26 70 6 100 16"}
                    {...(name === "pg-guide-wire" ? { stroke: wireCss(wire.colour) } : {})}
                  />
                ))}
              </svg>
              <span className="pg-guide-colour">
                <span className="pg-visually-hidden">, </span>
                {COPY.wireColour(wire.colour)}
                <span className="pg-visually-hidden"> to </span>
              </span>
            </span>
            <span className="pg-guide-pin">{wire.end}</span>
          </li>
        ))}
      </ul>
      {step.text !== null && <p>{step.text}</p>}
      {!step.stops && <Tick id={`wire.${step.id}`}>{COPY.wired}</Tick>}
    </li>
  );
}

export function Wire() {
  const { guide } = useWorld();
  if (!isListed(guide, "wire")) return <Nothing of="wiring" />;
  return (
    <>
      {guide.wiringFirst !== null && <Do list={guide.wiringFirst} />}
      {guide.wiringNote !== null && <p className="pg-guide-lead">{guide.wiringNote}</p>}
      {guide.wiringWarning !== null && <Warning>{guide.wiringWarning}</Warning>}
      <Safety of={guide.wiringRuleWarnings} />
      {guide.rails.length > 0 && (
        <section aria-label={COPY.rails}>
          <h3>{COPY.rails}</h3>
          <ul className="pg-guide-rails">
            {guide.rails.map((one) => (
              <li key={one.name}>
                <svg viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true">
                  <path className="pg-guide-wire-rim" d="M0 5H100" />
                  <path className="pg-guide-wire" d="M0 5H100" stroke={wireCss(one.colour)} />
                </svg>
                <strong>{one.name}</strong>
                <span className="pg-guide-colour">{COPY.wireColour(one.colour)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <ol className="pg-guide-wirings">
        {guide.wiring.map((step, at) => (
          <Wiring key={step.id} step={step} at={at} />
        ))}
      </ol>
      {guide.unwired.length > 0 && (
        <section aria-label={COPY.unwired}>
          <h3>{COPY.unwired}</h3>
          <p className="pg-guide-lead">{COPY.unwiredBody}</p>
          <ul className="pg-guide-parts">
            {guide.unwired.map((id) => (
              <li key={id}>
                <PartPicture part={id} />
                <strong>{guide.parts.get(id)?.name ?? id}</strong>
              </li>
            ))}
          </ul>
        </section>
      )}
      {guide.missing.has("wiring") && <Nothing of="wiring" />}
      {guide.wiringChecks !== null && <Do list={guide.wiringChecks} />}
      <Sources
        of={[
          ...(guide.wiringFirst?.steps ?? []),
          ...guide.wiring,
          ...(guide.wiringChecks?.steps ?? []),
        ].map((one) => one.source)}
      />
    </>
  );
}

function DoLine({ step }: { readonly step: DoStep }) {
  return (
    <li data-pictures={step.shows.length > 0}>
      <div className="pg-guide-do-body">
        <h4>
          {step.key !== null && (
            <span className="pg-guide-type">
              {COPY.type} <kbd className="pg-kbd">{step.key}</kbd>
            </span>
          )}
          {step.title}
        </h4>
        <p>{step.text}</p>
        {step.items.length > 0 && (
          <ul className="pg-guide-lines">
            {step.items.map((one) => (
              <li key={one}>{one}</li>
            ))}
          </ul>
        )}
        {step.warning !== null && <Warning>{step.warning}</Warning>}
        {step.file !== null && (
          <FileLinks file={step.file} copy={!step.file.file.endsWith(".zip")} />
        )}
        {step.rightWhen !== null && <RightWhen>{step.rightWhen}</RightWhen>}
        {!step.stops && (
          <Tick id={`do.${step.id}`} label={`${COPY.done}: ${step.title}`}>
            {COPY.done}
          </Tick>
        )}
      </div>
      {step.shows.length > 0 && (
        <div className="pg-guide-do-pictures">
          {step.shows.map((one, i) => (
            <Picture key={i} of={one} wide={400} tall={300} className="pg-guide-picture" />
          ))}
        </div>
      )}
    </li>
  );
}

function Do({ list }: { readonly list: DoList }) {
  return (
    <section aria-label={list.title}>
      <h3>{list.title}</h3>
      {list.intro !== null && <p className="pg-guide-lead">{list.intro}</p>}
      <Safety of={list.ruleWarnings} />
      {list.warning !== null && <Warning>{list.warning}</Warning>}
      <ol className="pg-guide-dos">
        {list.steps.map((step) => (
          <DoLine key={step.id} step={step} />
        ))}
      </ol>
    </section>
  );
}

export function DoLists({ lists }: { readonly lists: readonly DoList[] }) {
  if (lists.length === 0) return <Nothing of="texts" />;
  return (
    <>
      {lists.map((one) => (
        <Do key={one.id} list={one} />
      ))}
      <Sources of={lists.flatMap((one) => one.steps.map((step) => step.source))} />
    </>
  );
}

export function Fix() {
  const { guide } = useWorld();
  if (guide.troubles.length === 0) return <Nothing of="texts" />;
  return (
    <>
      <div className="pg-guide-troubles">
        <table>
          <thead>
            <tr>
              <th scope="col">{COPY.see}</th>
              <th scope="col">{COPY.reason}</th>
              <th scope="col">{COPY.fix}</th>
            </tr>
          </thead>
          <tbody>
            {guide.troubles.map((one) => (
              <tr key={one.see}>
                <th scope="row">{one.see}</th>
                <td data-label={COPY.reason}>{one.reason}</td>
                <td data-label={COPY.fix}>{one.fix}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Sources of={guide.troubles.map((one) => one.source)} />
    </>
  );
}
