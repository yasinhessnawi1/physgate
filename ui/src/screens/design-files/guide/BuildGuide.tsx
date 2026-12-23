/**
 * A run's build guide: how to get, print, assemble, wire, program and test what the run designed.
 *
 * One section is on the page at a time, each at its own address, and so is each assembly step, so
 * a link opens exactly there. The 3D parts are read once when the guide opens and shared by every
 * section; the engine that draws them is loaded only here.
 */
import "./guide.css";

import { type RefObject, useEffect, useMemo, useRef, useState } from "react";

import type { Guide } from "../../../api/buildGuide";
import { Icon } from "../../../design/components/icons/Icon";
import { type EngineLoader, loadGuideEngine, type Shop } from "../../../guide3d/engine";
import { hrefFor } from "../../../shell/route";
import { Assemble } from "./Assemble";
import { type GuideWorld, windowHeight, WorldContext } from "./parts";
import { doneIn, DoLists, Fix, Get, Overview, Print, Wire } from "./Sections";
import { TicksContext, useGuideTicks } from "./ticks";
import { GUIDE_COPY as COPY, isListed, sectionOf, SECTIONS, stepIndex } from "./words";

type Parts = { readonly shop: Shop | null; readonly why: string | null };
const WAITING: Parts = { shop: null, why: null };

function useShop(guide: Guide, base: string, engine: EngineLoader): Parts {
  const [parts, setParts] = useState<Parts>(WAITING);
  useEffect(() => {
    let gone = false;
    let mine: Shop | null = null;
    engine()
      .then((open) => open(guide, base))
      .then(
        (shop) => {
          if (gone) shop.destroy();
          else {
            mine = shop;
            setParts({ shop, why: null });
          }
        },
        (error: unknown) => {
          if (!gone)
            setParts({ shop: null, why: error instanceof Error ? error.message : String(error) });
        },
      );
    return () => {
      gone = true;
      mine?.destroy();
      setParts(WAITING);
    };
  }, [guide, base, engine]);
  return parts;
}

/** Whether what ``of`` holds is longer than one and a half windows, so its top is out of sight. */
function useLonger(of: RefObject<HTMLElement | null>): boolean {
  const [longer, setLonger] = useState(false);
  useEffect(() => {
    const held = of.current;
    if (held === null) return;
    const measure = () => {
      setLonger(held.offsetHeight > windowHeight(held) * 1.5);
    };
    measure();
    window.addEventListener("resize", measure);
    const sizes = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    sizes?.observe(held);
    return () => {
      window.removeEventListener("resize", measure);
      sizes?.disconnect();
    };
  }, [of]);
  return longer;
}

export function BuildGuide({
  guide,
  base,
  run,
  area,
  slug,
  query,
  engine = loadGuideEngine,
}: {
  readonly guide: Guide;
  readonly base: string;
  readonly run: string;
  readonly area: string;
  readonly slug: string;
  readonly query: URLSearchParams;
  readonly engine?: EngineLoader;
}) {
  const { shop, why } = useShop(guide, base, engine);
  const ticks = useGuideTicks(guide.sha256);
  const section = sectionOf(query.get("section"));
  const index = stepIndex(query.get("step"), guide.assembly.length);
  const world = useMemo(
    (): GuideWorld => ({
      guide,
      base,
      shop,
      noShop: why,
      to: (name, step) =>
        hrefFor(
          area,
          slug,
          new URLSearchParams({
            run,
            section: name,
            ...(step === undefined ? {} : { step: String(step + 1) }),
          }),
        ),
    }),
    [guide, base, shop, why, run, area, slug],
  );
  // On a narrow page the sections scroll sideways: the one shown is brought into sight.
  const tabs = useRef<HTMLUListElement>(null);
  useEffect(() => {
    const [list, here] = [tabs.current, tabs.current?.querySelector('[aria-current="page"]')];
    if (list === null || !(here instanceof HTMLElement)) return;
    list.scrollLeft = here.offsetLeft - list.offsetLeft - (list.clientWidth - here.offsetWidth) / 2;
  }, [section]);
  // Another section opens at its top, with the focus on its heading, wherever the last was left.
  const top = useRef<HTMLDivElement>(null);
  const before = useRef(section);
  const goToTop = () => {
    const heading = top.current?.querySelector<HTMLElement>(".pg-guide-section h2");
    if (heading != null) {
      heading.tabIndex = -1;
      heading.focus({ preventScroll: true });
    }
    top.current?.scrollIntoView({ block: "start" });
  };
  useEffect(() => {
    if (before.current === section) return;
    before.current = section;
    goToTop();
  }, [section]);
  const body = useRef<HTMLDivElement>(null);
  const long = useLonger(body);
  const listed = SECTIONS.filter((one) => one.id === section || isListed(guide, one.id));
  const at = listed.findIndex((one) => one.id === section);
  const here = listed[at];
  // Between two steps the way on is the next step, and a step that stops has none beside it.
  const step = section === "assemble" ? guide.assembly[index] : undefined;
  const goesOn = step === undefined || (index === guide.assembly.length - 1 && !step.stops);
  const next = goesOn ? listed[at + 1] : undefined;
  return (
    <WorldContext value={world}>
      <TicksContext value={ticks}>
        <div className="pg-guide" ref={top}>
          <nav className="pg-guide-nav" aria-label={COPY.sections}>
            <ul ref={tabs}>
              {listed.map((one) => {
                const [done, of] = doneIn(guide, one.id, ticks);
                return (
                  <li key={one.id}>
                    <a
                      href={world.to(one.id)}
                      aria-current={one.id === section ? "page" : undefined}
                    >
                      {of > 0 && done === of && <Icon name="check" size={14} />}
                      {one.title}
                    </a>
                  </li>
                );
              })}
            </ul>
          </nav>
          <div className="pg-guide-section" data-section={section} ref={body}>
            {section !== "overview" && section !== "assemble" && here !== undefined && (
              <header className="pg-guide-head">
                <h2>{here.title}</h2>
                <p>{here.lead}</p>
              </header>
            )}
            {section === "overview" && <Overview />}
            {section === "get" && <Get />}
            {section === "print" && <Print />}
            {section === "assemble" && <Assemble index={index} />}
            {section === "wire" && <Wire />}
            {section === "program" && <DoLists lists={guide.program} />}
            {section === "test" && <DoLists lists={guide.tests} />}
            {section === "fix" && <Fix />}
          </div>
          <div className="pg-guide-end">
            {next !== undefined && section !== "overview" && (
              <a className="pg-guide-onward" href={world.to(next.id)}>
                <span>
                  <strong>{next.title}</strong>
                  {next.lead}
                </span>
                <Icon name="arrow-right" size={20} />
              </a>
            )}
            {long && (
              <a
                className="pg-guide-top"
                href={world.to(section, section === "assemble" ? index : undefined)}
                onClick={(event) => {
                  event.preventDefault();
                  goToTop();
                }}
              >
                <Icon name="arrow-up" size={18} />
                {COPY.toTop}
              </a>
            )}
          </div>
        </div>
      </TicksContext>
    </WorldContext>
  );
}
