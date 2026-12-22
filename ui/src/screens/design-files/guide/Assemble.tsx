/**
 * The assembly, one step on the page at a time, each at its own address: the 3D view on one side,
 * what to do and with which parts on the other. The arrow keys change the step from anywhere on
 * the page but a field or the 3D view, whose own arrows turn it.
 */
import { useEffect } from "react";

import type { AssemblyStep, Guide } from "../../../api/buildGuide";
import { Button } from "../../../design/components/actions/Button";
import { Icon } from "../../../design/components/icons/Icon";
import { notAShortcut } from "../../../shell/shortcuts";
import { madeBy, Picture, RightWhen, Sources, Tick, useWorld, Warning } from "./parts";
import { StageView } from "./StageView";
import { useTicks } from "./ticks";
import { GUIDE_COPY as COPY } from "./words";

/** The kinds of part a step brings, each with how many, in the order they come in. */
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
  if (step === undefined) return null;
  return (
    <div className="pg-guide-assembly">
      <div className="pg-guide-left">
        <StageView show={{ kind: "step", index }} again>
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
        </StageView>
        <p className="pg-guide-hint">{COPY.newParts}</p>
      </div>
      <article className="pg-guide-step" aria-live="polite">
        <header>
          <p className="pg-guide-count">{COPY.stepOf(index + 1, guide.assembly.length)}</p>
          <h2>{step.title}</h2>
        </header>
        {step.warning !== null && <Warning>{step.warning}</Warning>}
        <ol className="pg-guide-do">
          {step.text.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ol>
        {step.link !== null && (
          <p>
            <a className="pg-btn pg-btn-browse" href={to(step.link)}>
              {COPY.open[step.link]}
              <Icon name="arrow-right" />
            </a>
          </p>
        )}
        <RightWhen>{step.rightWhen}</RightWhen>
        <Tick id={`assemble.${step.id}`}>{COPY.done}</Tick>
        <section aria-label={COPY.parts}>
          <h3>{COPY.parts}</h3>
          <ul className="pg-guide-parts">
            {partsOf(guide, step).map(([id, n]) => {
              const part = guide.parts.get(id);
              if (part === undefined) return null;
              return (
                <li key={id}>
                  <Picture part={id} />
                  <span>
                    <strong>
                      {n} × {part.name}
                    </strong>
                    {part.role !== "fastener" && <small>{madeBy(guide, part)}</small>}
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
            ...partsOf(guide, step).flatMap(([id]) => guide.parts.get(id)?.source ?? []),
          ]}
        />
      </article>
    </div>
  );
}
