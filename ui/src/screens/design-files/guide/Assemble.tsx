/**
 * The assembly, one step on the page at a time, each at its own address: the 3D view on one side,
 * what to do and with which parts on the other. The arrow keys change the step from anywhere on
 * the page but a field or the 3D view, whose own arrows turn it.
 */
import { type ReactNode, useEffect, useRef, useState } from "react";

import type { AssemblyStep, Guide, GuidePart, Source } from "../../../api/buildGuide";
import { Button } from "../../../design/components/actions/Button";
import { Icon } from "../../../design/components/icons/Icon";
import { notAShortcut } from "../../../shell/shortcuts";
import {
  madeBy,
  Nothing,
  PartPicture,
  RightWhen,
  Safety,
  Sources,
  Tick,
  useWorld,
  Warning,
  windowHeight,
} from "./parts";
import { StageView } from "./StageView";
import { useTicks } from "./ticks";
import { GUIDE_COPY as COPY } from "./words";

/** The kinds of part a step brings, each with how many, in the order they come in. */
/** What a quote calls a step, a joint or a table of its own, and a reader would look for here. */
const OWN_NUMBERS =
  /\b(?:steps?|joints?|tables?|figures?|figs?\.?|sections?|items?|notes?) \d|\bJ\d{1,2}\b/;

export function partsOf(guide: Guide, step: AssemblyStep): readonly (readonly [string, number])[] {
  const kind = new Map(guide.instances.map((one) => [one.id, one.part]));
  const found = new Map<string, number>();
  for (const move of step.arrivals)
    for (const id of move.instances) {
      const part = kind.get(id);
      if (part !== undefined) found.set(part, (found.get(part) ?? 0) + 1);
    }
  return [...found];
}

/** That something the step brings was put in its place, or moved, after the run, where it was. */
function arrangedIn(guide: Guide, step: AssemblyStep): readonly Source[] {
  const comes = new Set(step.arrivals.flatMap((move) => move.instances));
  return [
    ...guide.instances.filter((one) => comes.has(one.id)),
    ...guide.cables.filter((one) => one.step === step.id),
  ]
    .map((one) => one.source)
    .filter(
      (one) =>
        one.kind === "arranged_after_the_run" ||
        one.kind === "adjusted_after_the_run" ||
        one.kind === "fitted_after_the_run",
    );
}

/** The same by the name a reader sees: two kinds of one name are one row with their count. */
function rowsOf(guide: Guide, step: AssemblyStep) {
  const rows = new Map<string, { part: GuidePart; kinds: string[]; count: number }>();
  for (const [id, n] of partsOf(guide, step)) {
    const part = guide.parts.get(id);
    if (part === undefined) continue;
    const row = rows.get(part.name) ?? { part, kinds: [], count: 0 };
    row.kinds.push(id);
    row.count += n;
    rows.set(part.name, row);
  }
  return [...rows.values()];
}

/** What the design leaves open of how the step's parts of these kinds sit, each said once. */
function sitting(guide: Guide, step: AssemblyStep, kinds: readonly string[]): readonly string[] {
  const comes = new Set(step.arrivals.flatMap((move) => move.instances));
  const said = guide.instances
    .filter((one) => kinds.includes(one.part) && comes.has(one.id))
    .flatMap(({ unsure }) => (unsure === null ? [] : [unsure]));
  return [...new Set(said)];
}

/** What is only to be known of how the step was drawn, each with the part it is about. */
function drawing(
  guide: Guide,
  step: AssemblyStep,
  left: readonly { readonly part: string; readonly why: string }[],
): readonly string[] {
  const named = (part: string, said: string) =>
    COPY.about(guide.parts.get(part)?.name ?? part, said);
  const comes = new Set(step.arrivals.flatMap((move) => move.instances));
  return [
    ...new Set(
      guide.instances
        .filter((one) => comes.has(one.id))
        .flatMap((one) => [
          ...(one.sized === null ? [] : [named(one.part, one.sized)]),
          ...(one.hangs === null ? [] : [named(one.part, COPY.hangs(one.hangs))]),
        ]),
    ),
    ...left.map((one) => named(one.part, one.why)),
  ];
}

/** The room kept above and below a view that stays beside its text, in pixels. */
const AROUND = 32;

/**
 * Whether the 3D view stays in sight while the text beside it is read: only where that text is
 * longer than the window, and the whole view with its buttons fits in it.
 */
export function staysInView(view: number, text: number, window: number): boolean {
  return text > window && view + AROUND <= window;
}

/** The step's view with the buttons to walk the steps, or those alone where nothing has a place. */
function Stepped({ index, children }: { readonly index: number; readonly children: ReactNode }) {
  const { guide } = useWorld();
  if (guide.instances.length === 0) return <>{children}</>;
  return (
    <StageView show={{ kind: "step", index }} plays>
      {children}
    </StageView>
  );
}

/** What the design's own notes say of the step, or of what comes before its first line. */
function Quotes({ of: step, before }: { readonly of: AssemblyStep; readonly before: boolean }) {
  const quotes = step.quotes.filter((one) => one.before === before);
  if (quotes.length === 0) return null;
  return (
    <figure className={`pg-guide-quotes${step.stops ? " is-apart" : ""}`}>
      <figcaption>{COPY.designSays}</figcaption>
      {step.stops && <p>{before ? COPY.noAnswerBelow : COPY.noAnswer}</p>}
      {quotes.some((one) => OWN_NUMBERS.test(one.text)) && <p>{COPY.ownNumbers}</p>}
      {quotes.map((one) => (
        <blockquote key={one.text}>{one.text}</blockquote>
      ))}
      <p>{COPY.guideFirst}</p>
    </figure>
  );
}

export function Assemble({ index }: { readonly index: number }) {
  const { guide, to } = useWorld();
  const ticks = useTicks();
  const last = guide.assembly.length - 1;
  const go = (at: number) => {
    if (at >= 0 && at <= last) window.location.hash = to("assemble", at).slice(1);
  };
  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.defaultPrevented || event.shiftKey || notAShortcut(event)) return;
      if (event.key === "ArrowRight") go(index + 1);
      else if (event.key === "ArrowLeft") go(index - 1);
      else return;
      event.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
    };
  });
  const step = guide.assembly[index];
  const view = useRef<HTMLDivElement>(null);
  const words = useRef<HTMLElement>(null);
  const [follows, setFollows] = useState(false);
  useEffect(() => {
    const [left, right] = [view.current, words.current];
    if (left === null || right === null) return;
    const measure = () => {
      setFollows(staysInView(left.offsetHeight, right.offsetHeight, windowHeight(left)));
    };
    measure();
    window.addEventListener("resize", measure);
    const sizes = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    sizes?.observe(left);
    sizes?.observe(right);
    return () => {
      window.removeEventListener("resize", measure);
      sizes?.disconnect();
    };
  }, [index]);
  if (step === undefined) return <Nothing of="assembly">{COPY.noAssembly}</Nothing>;
  const kindOf = new Map(guide.instances.map((one) => [one.id, one.part]));
  const blocked = new Set(
    step.blocked.map((id) => guide.parts.get(kindOf.get(id) ?? "")?.name ?? id),
  );
  const missing = guide.unplaced.filter((one) => one.step === step.id);
  const found = guide.foundAfter.filter((one) => one.step === step.id);
  return (
    <div className="pg-guide-assembly">
      <div className="pg-guide-left" ref={view} data-follows={follows}>
        <Stepped index={index}>
          <div className="pg-guide-walk">
            <Button
              icon="arrow-left"
              disabled={index === 0}
              onClick={() => {
                go(index - 1);
              }}
            >
              {COPY.back}
            </Button>
            <ol className="pg-guide-dots" aria-label={COPY.steps}>
              {guide.assembly.map((one, at) => (
                <li key={one.id}>
                  <a
                    href={to("assemble", at)}
                    aria-label={COPY.stepName(at + 1, one.title)}
                    title={one.title}
                    aria-current={at === index ? "step" : undefined}
                    data-done={ticks.has(`assemble.${one.id}`)}
                  >
                    {ticks.has(`assemble.${one.id}`) && at !== index ? (
                      <Icon name="check" size={14} />
                    ) : (
                      at + 1
                    )}
                  </a>
                </li>
              ))}
            </ol>
            <button
              type="button"
              className="pg-btn pg-guide-next"
              disabled={index === last}
              onClick={() => {
                go(index + 1);
              }}
            >
              {COPY.next}
              <Icon name="arrow-right" />
            </button>
          </div>
        </Stepped>
        {guide.instances.length > 0 && <p className="pg-guide-hint">{COPY.newParts}</p>}
      </div>
      <article className="pg-guide-step" aria-live="polite" ref={words}>
        <header>
          <p className="pg-guide-count">{COPY.stepOf(index + 1, guide.assembly.length)}</p>
          <h2>{step.title}</h2>
        </header>
        <Safety of={step.ruleWarnings} />
        {step.warning !== null && <Warning>{step.warning}</Warning>}
        {found.map((one) => (
          <Warning key={one.title}>{COPY.foundHere(one.title, one.text)}</Warning>
        ))}
        {blocked.size > 0 && <Warning>{COPY.blocked([...blocked])}</Warning>}
        {(step.before.length > 0 || step.quotes.some((one) => one.before)) && (
          <section className="pg-guide-before" aria-label={COPY.beforeYouStart}>
            <h3>{COPY.beforeYouStart}</h3>
            {step.before.map((one) => (
              <p key={one}>{one}</p>
            ))}
            <Quotes of={step} before />
          </section>
        )}
        <ol className="pg-guide-do">
          {step.text.map((line, at) => (
            <li key={at}>{line}</li>
          ))}
        </ol>
        {step.remarks.length > 0 && (
          <div className="pg-guide-know">
            {step.remarks.map((one) => (
              <p key={one}>{one}</p>
            ))}
          </div>
        )}
        <Quotes of={step} before={false} />
        {step.unshown.length > 0 && <p className="pg-guide-more">{COPY.moreNotes}</p>}
        {step.link !== null && !step.stops && (
          <p>
            <a className="pg-btn pg-btn-browse" href={to(step.link)}>
              {COPY.open[step.link]}
              <Icon name="arrow-right" />
            </a>
          </p>
        )}
        <RightWhen>{step.rightWhen}</RightWhen>
        {!step.stops && <Tick id={`assemble.${step.id}`}>{COPY.done}</Tick>}
        <section aria-label={COPY.parts}>
          <h3>{COPY.parts}</h3>
          <ul className="pg-guide-parts">
            {rowsOf(guide, step).map(({ part, kinds, count }) => (
              <li key={part.id}>
                <PartPicture part={part.id} />
                <span>
                  <strong>
                    {count} × {part.name}
                  </strong>
                  {part.role !== "fastener" && <small>{madeBy(guide, part)}</small>}
                  {sitting(guide, step, kinds).map((said) => (
                    <small key={said}>{said}</small>
                  ))}
                </span>
              </li>
            ))}
            {missing.map((one) => {
              const part = guide.parts.get(one.part);
              if (part === undefined) return null;
              return (
                <li key={`unplaced ${one.part}`}>
                  <PartPicture part={one.part} />
                  <span>
                    <strong>{COPY.times(one.count, part.name)}</strong>
                    <small>{part.role === "fastener" ? COPY.notPictured : COPY.notPlaced}</small>
                  </span>
                </li>
              );
            })}
          </ul>
        </section>
        {step.tools.length > 0 && (
          <p className="pg-guide-tools">
            <Icon name="hammer" />
            <span>
              <strong>{COPY.tools}:</strong> {step.tools.join(", ")}
            </span>
          </p>
        )}
        <Sources
          of={[
            step.source,
            ...step.quotes.map((one) => one.source),
            ...found.map((one) => one.source),
            ...arrangedIn(guide, step),
            ...missing.map((one) => one.source),
            ...partsOf(guide, step).flatMap(([id]) => guide.parts.get(id)?.source ?? []),
          ]}
          notes={drawing(guide, step, missing)}
          unshown={step.unshown}
        />
      </article>
    </div>
  );
}
