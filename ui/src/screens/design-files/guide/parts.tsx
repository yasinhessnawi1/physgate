/** The small pieces every section of the guide is made of. */
import {
  createContext,
  type ReactNode,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";

import type { Guide, GuideFile, GuidePart, Source } from "../../../api/buildGuide";
import { guideFileRoute } from "../../../api/buildGuide";
import { Icon } from "../../../design/components/icons/Icon";
import type { Quantity } from "../../../design/quantity";
import { unitSymbol, valueLabel } from "../../../design/quantity";
import type { Theme } from "../../../design/tokens";
import type { Shop } from "../../../guide3d/engine";
import { useTicks } from "./ticks";
import { GUIDE_COPY as COPY } from "./words";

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

/** A small drawn picture of one part; decoration, since its name is always beside it. */
export function Picture({
  part,
  wide = 176,
  tall = 132,
  className = "pg-guide-picture",
}: {
  readonly part: string;
  readonly wide?: number;
  readonly tall?: number;
  readonly className?: string;
}) {
  const { shop } = useWorld();
  const canvas = useRef<HTMLCanvasElement>(null);
  const theme = useThemeNow();
  useEffect(() => {
    if (canvas.current !== null) shop?.picture(canvas.current, part, theme);
  }, [shop, part, theme]);
  return (
    <canvas ref={canvas} width={wide} height={tall} className={className} aria-hidden="true" />
  );
}

/** Whose shape a part's picture is. */
export function madeBy(guide: Guide, part: GuidePart): string {
  if (part.role === "printed") return COPY.printed;
  if (guide.models.has(part.id)) return COPY.makerModel;
  return part.source.kind === "maker" ? COPY.datasheet : COPY.drawn;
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

function sourceKey(source: Source): string {
  if (source.kind === "run") return `run ${source.file}`;
  return source.kind === "maker" ? `maker ${source.url}` : source.kind;
}

/** Where the entries above come from, each place once, folded away. */
export function Sources({ of }: { readonly of: readonly Source[] }) {
  const each = [...new Map(of.map((one) => [sourceKey(one), one])).values()];
  if (each.length === 0) return null;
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
              <a href={one.url} target="_blank" rel="noreferrer">
                {one.title}
              </a>
            ) : (
              COPY.written
            )}
          </li>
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
