/** The small pieces every section of the guide is made of. */
import {
  createContext,
  type ReactNode,
  useContext,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";

import type {
  Guide,
  GuideFile,
  GuidePart,
  GuideSection,
  RuleWarnings,
  Shown,
  Source,
  UnshownNote,
} from "../../../api/buildGuide";
import { guideFileRoute, hasPicture, isPlain } from "../../../api/buildGuide";
import { Icon } from "../../../design/components/icons/Icon";
import type { Quantity } from "../../../design/quantity";
import { unitSymbol, valueLabel } from "../../../design/quantity";
import type { Theme } from "../../../design/tokens";
import type { Shop } from "../../../guide3d/engine";
import { inApp } from "../../../shell/inApp";
import { useTicks } from "./ticks";
import { buildSays, GUIDE_COPY as COPY } from "./words";

/** How much of the page is seen at once, in pixels: the shell scrolls its content region, not the
 * window, except on a narrow page. */
export function windowHeight(of: HTMLElement): number {
  return Math.min(window.innerHeight, of.closest(".pg-content")?.clientHeight ?? Infinity);
}

/** What the sections share: the guide, the run's address, and the 3D parts once they are ready. */
export interface GuideWorld {
  readonly guide: Guide;
  readonly base: string;
  readonly shop: Shop | null;
  /** Why there is no 3D, once that is known. */
  readonly noShop: string | null;
  /** The address of a section, or of one assembly step. */
  readonly to: (section: string, step?: number) => string;
}
export const WorldContext = createContext<GuideWorld | null>(null);
export function useWorld(): GuideWorld {
  const world = useContext(WorldContext);
  if (world === null) throw new Error("a guide's section is drawn inside the guide");
  return world;
}

function watchTheme(changed: () => void): () => void {
  const watch = new MutationObserver(changed);
  watch.observe(document.documentElement, { attributeFilter: ["data-theme"] });
  return () => {
    watch.disconnect();
  };
}
const themeNow = (): Theme =>
  document.documentElement.dataset.theme === "dark" ? "dark" : "light";
/** The theme the page is drawn in now. */
export const useThemeNow = (): Theme => useSyncExternalStore(watchTheme, themeNow);

/** A figure as a reader says it: the number and its unit. */
export function figure({ value, unit }: Quantity): string {
  return unit === "%" ? `${valueLabel(value)}%` : `${valueLabel(value)} ${unitSymbol(unit)}`;
}

/** The sign that stands where nobody drew the thing. */
export function NoPicture({ className = "pg-guide-picture" }: { readonly className?: string }) {
  return (
    <span className={`${className} pg-guide-nopicture`}>
      <Icon name="package" size={24} />
      <small>{COPY.noPicture}</small>
    </span>
  );
}

/** A small drawn picture; decoration where its name stands beside it, else it says what it is.
 * Where there is no 3D, a plain sign of its kind stands in its place, so none is left empty. */
export function Picture({
  of,
  wide = 176,
  tall = 132,
  className = "pg-guide-picture",
}: {
  readonly of: Shown;
  readonly wide?: number;
  readonly tall?: number;
  readonly className?: string;
}) {
  const { guide, shop, noShop } = useWorld();
  const canvas = useRef<HTMLCanvasElement>(null);
  const theme = useThemeNow();
  useEffect(() => {
    if (canvas.current !== null) shop?.picture(canvas.current, of, theme);
  }, [shop, of, theme]);
  const said =
    of.kind === "build"
      ? ({ role: "img", "aria-label": buildSays(guide, of) } as const)
      : ({ "aria-hidden": true } as const);
  const part = of.kind === "part" ? guide.parts.get(of.part) : undefined;
  if (part !== undefined && !hasPicture(guide, part)) return <NoPicture className={className} />;
  if (noShop !== null)
    return (
      <span className={`${className} pg-guide-nopicture`} {...said}>
        <Icon name={of.kind === "supply" ? "hammer" : "package"} size={24} />
      </span>
    );
  const drawn = <canvas ref={canvas} width={wide} height={tall} className={className} {...said} />;
  if (part === undefined || !isPlain(guide, part)) return drawn;
  return (
    <span className="pg-guide-plain">
      {drawn}
      <small>{COPY.noPicture}</small>
    </span>
  );
}

/** The picture of one part. */
export function PartPicture({
  part,
  ...rest
}: { readonly part: string } & Omit<Parameters<typeof Picture>[0], "of">) {
  const of = useMemo((): Shown => ({ kind: "part", part }), [part]);
  return <Picture of={of} {...rest} />;
}

/** Whose shape a part's picture is. */
export function madeBy(guide: Guide, part: GuidePart): string {
  if (part.role === "printed") return COPY.printed;
  if (part.role === "made") return COPY.made;
  if (guide.models.has(part.id)) return COPY.makerModel;
  if (part.drawn === null || isPlain(guide, part)) return COPY.noPicture;
  // A shop's page is no datasheet: the guide says so where one gave the dimensions.
  return part.drawn.datasheet === null ? COPY.drawn : COPY.datasheet;
}

/** A tick a person makes, remembered in this browser. */
export function Tick({
  id,
  children,
  label,
}: {
  readonly id: string;
  readonly children?: ReactNode;
  /** The tick's name, where no words stand beside it. */
  readonly label?: string;
}) {
  const ticks = useTicks();
  const field = useId();
  return (
    <span className="pg-guide-tick">
      <input
        id={field}
        type="checkbox"
        checked={ticks.has(id)}
        aria-label={label}
        onChange={(event) => {
          ticks.set(id, event.currentTarget.checked);
        }}
      />
      {children !== undefined && <label htmlFor={field}>{children}</label>}
    </span>
  );
}

export function Warning({ children }: { readonly children: ReactNode }) {
  return (
    <p className="pg-guide-warning">
      <Icon name="octagon-x" size={18} />
      <span>
        <strong>{COPY.warning}.</strong> {children}
      </span>
    </p>
  );
}

/** What makes the work easier. It is no warning, and looks like none. */
export function Tip({ children }: { readonly children: ReactNode }) {
  return (
    <p className="pg-guide-tip">
      <strong>{COPY.tip}:</strong> {children}
    </p>
  );
}

/** Why a section is empty: nothing written for it passed, or the design has nothing for it. */
export function Nothing({
  of,
  children,
}: {
  readonly of: GuideSection;
  readonly children?: string;
}) {
  const { guide } = useWorld();
  const why = guide.missing.get(of);
  if (why !== undefined)
    return (
      <section className="pg-guide-ended" aria-label={COPY.missing}>
        <p>{COPY.missing}</p>
        <ul>
          {why.map((one) => (
            <li key={one}>{one}</li>
          ))}
        </ul>
      </section>
    );
  return (
    <p className="pg-guide-lead">
      {children ??
        (guide.run?.state === "unfinished" ? COPY.nothing.unfinished : COPY.nothing.none)}
    </p>
  );
}

/** The safety warnings of a place, in the server's own fixed words. */
export function Safety({ of }: { readonly of: RuleWarnings }) {
  if (of.length === 0) return null;
  return (
    <ul className="pg-guide-safety" aria-label={COPY.safety}>
      {of.map((one) => (
        <li key={one} className="pg-guide-warning">
          <Icon name="octagon-x" size={18} />
          <span>
            <strong>{COPY.safety}.</strong> {one}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function RightWhen({ children }: { readonly children: ReactNode }) {
  return (
    <p className="pg-guide-right">
      <Icon name="check" size={18} />
      <span>
        <strong>{COPY.rightWhen}:</strong> {children}
      </span>
    </p>
  );
}

/**
 * A page outside this server, a shop's or a maker's. In a browser it is a link. The desktop app
 * opens no other address and no browser, so there it is the address itself, to select and copy.
 */
export function Outside({
  url,
  icon = false,
  children,
}: {
  readonly url: string;
  readonly icon?: boolean;
  readonly children: ReactNode;
}) {
  if (inApp())
    return (
      <span>
        {children} <span className="mono pg-guide-address">{url}</span>
      </span>
    );
  return (
    <a href={url} target="_blank" rel="noreferrer">
      {children}
      {icon && (
        <>
          {" "}
          <Icon name="external-link" size={12} />
        </>
      )}
    </a>
  );
}

function sourceKey(source: Source): string {
  if (source.kind === "run") return `run ${source.file}`;
  if (source.kind === "run_log") return `log ${String(source.line)}`;
  if (source.kind === "adjusted_after_the_run")
    return `adjusted ${source.file} ${source.axis} ${String(source.by)}`;
  if (source.kind === "fitted_after_the_run")
    return `fitted ${source.file} ${String(source.residual)}`;
  return source.kind === "maker" ? `maker ${source.url}` : source.kind;
}

/** Where the entries above come from, each place once, and what is said of them, folded away. */
export function Sources({
  of,
  notes = [],
  unshown = [],
}: {
  readonly of: readonly Source[];
  readonly notes?: readonly string[];
  readonly unshown?: readonly UnshownNote[];
}) {
  const each = [...new Map(of.map((one) => [sourceKey(one), one])).values()];
  if (each.length + notes.length + unshown.length === 0) return null;
  return (
    <details className="pg-details pg-guide-sources">
      <summary>{COPY.sources}</summary>
      <ul>
        {each.map((one) => (
          <li key={sourceKey(one)}>
            {one.kind === "run" ? (
              <>
                {COPY.fromRun}: <span className="mono">{one.file}</span>
              </>
            ) : one.kind === "maker" ? (
              <Outside url={one.url}>{one.title}</Outside>
            ) : one.kind === "run_log" ? (
              COPY.fromLog(one.line)
            ) : one.kind === "arranged_after_the_run" ? (
              COPY.arranged
            ) : one.kind === "adjusted_after_the_run" ? (
              <>
                {COPY.adjusted(one.axis, one.by)}: <span className="mono">{one.file}</span>
              </>
            ) : one.kind === "fitted_after_the_run" ? (
              <>
                {COPY.fitted(one.residual)}: <span className="mono">{one.file}</span>
              </>
            ) : one.kind === "written_after_the_run_by_code" ? (
              COPY.byCode
            ) : one.kind === "found_after_the_run_by_a_fit_check" ? (
              COPY.byFitCheck
            ) : one.kind === "found_after_the_run_by_a_simulation" ? (
              COPY.bySimulation
            ) : (
              COPY.written
            )}
          </li>
        ))}
        {unshown.map((one) => (
          <li key={`${sourceKey(one.source)} ${String(one.first)} ${String(one.last)}`}>
            {COPY.unshown(one.first, one.last)}{" "}
            {one.source.kind === "run" && <span className="mono">{one.source.file}</span>}
          </li>
        ))}
        {[...new Set(notes)].map((one) => (
          <li key={one}>{one}</li>
        ))}
      </ul>
    </details>
  );
}

/** Save one of the guide's files; a program can be copied as well. */
export function FileLinks({
  file,
  copy = false,
}: {
  readonly file: GuideFile;
  readonly copy?: boolean;
}) {
  const { base } = useWorld();
  const [said, setSaid] = useState("");
  const href = guideFileRoute(base, file.sha256);
  return (
    <span className="pg-guide-files">
      {copy && (
        <button
          type="button"
          className="pg-btn pg-btn-browse"
          onClick={() => {
            void fetch(href, { credentials: "omit" })
              .then((answer) => (answer.ok ? answer.text() : Promise.reject(new Error("no file"))))
              .then((held) => navigator.clipboard.writeText(held))
              .then(
                () => {
                  setSaid(COPY.copied);
                },
                () => {
                  setSaid(COPY.copyFailed);
                },
              );
          }}
        >
          <Icon name="file-text" />
          {COPY.copy}
        </button>
      )}
      <a
        className="pg-btn pg-btn-browse"
        href={href}
        download
        aria-label={`${COPY.download} ${file.what}`}
      >
        <Icon name="download" />
        {COPY.download}
      </a>
      {copy && (
        <span role="status" className="pg-guide-said">
          {said}
        </span>
      )}
    </span>
  );
}
