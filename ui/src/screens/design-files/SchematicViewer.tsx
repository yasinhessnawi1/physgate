/**
 * The circuit a run designed, drawn in the page from the module's own KiCad file, to explore.
 *
 * The server serves the module's one ``.kicad_sch`` file as the run left it, by the run and the
 * module's id (``schematicSourceRoute``), and KiCanvas, bundled with the app from a pinned commit
 * (``vendor/kicanvas``), draws it on a canvas: drag to move, scroll to zoom, click a part to see
 * its reference, its value and the fields the file gives it, which this component shows as text.
 *
 * **The static picture is the fallback, and the first thing shown.** Until the drawing is ready
 * the picture (or what the screen says in its place) stays where it is; where this browser cannot
 * draw on a canvas, the file is not served, the viewer does not load or does not finish in
 * ``READY_WITHIN_MS``, the picture is all that is shown, with a plain sentence saying why (the
 * server's refusal in its own words: a file it judges too costly to draw is one). Once the
 * drawing is shown, KiCad's own picture is kept one click away beneath it.
 *
 * **Nothing here is checked by the harness.** The drawing is a second program's reading of the
 * file the module recorded; the fields are the file's own words, shown as text and never run.
 */
import "./schematic-viewer.css";

import { type ReactNode, useEffect, useRef, useState } from "react";

import { getText } from "../../api/client";

/** The words this component shows. */
export const VIEWER_COPY = {
  caption: "The circuit the run designed: drag to move, scroll to zoom, click a part.",
  drawnBy:
    "Drawn in the page by KiCanvas from the module's KiCad file as the run left it; not checked by the harness.",
  drawing: (name: string) => `The schematic ${name}, drawn to explore`,
  partTitle: "The part you clicked",
  noPart: "No part chosen yet: click a symbol on the drawing.",
  notAPart: "That is not a part: click a symbol for its reference, value and fields.",
  reference: "Reference",
  value: "Value",
  library: "Library symbol",
  picture: "KiCad's own picture of this schematic",
  notDrawn: "The circuit is not drawn in the page:",
  notLoaded: "the viewer could not be loaded",
  late: (seconds: number) => `it was not drawn within ${String(seconds)} s`,
} as const;

/** How long the drawing may take before the picture is kept instead, in milliseconds. */
export const READY_WITHIN_MS = 20_000;
/** How often the drawing is looked at while it is being made, in milliseconds. */
const LOOK_EVERY_MS = 100;

/** The module's schematic as KiCad wrote it: text, for the drawing, never a path. */
export function schematicSourceRoute(base: string, subtask: string): string {
  return `${base}/design-files/${encodeURIComponent(subtask)}/schematic/source`;
}

/** What defines the viewer's elements in the page. */
export type Loader = () => Promise<unknown>;
/** What reads the schematic's text from its route. */
export type Reader = (route: string, signal: AbortSignal) => Promise<string>;

/** The bundled KiCanvas, loaded from this server only when a schematic is drawn. */
const loadKiCanvas: Loader = () => import("../../vendor/kicanvas/kicanvas.js");

const readSource: Reader = async (route, signal) => {
  const answer = await getText(route, { signal });
  if (!answer.ok) throw new Error(answer.refusal.error);
  return answer.value;
};

/** Whether this browser can draw on a canvas at all: without it, the picture is kept. */
export function canDraw(doc: Document = document): boolean {
  try {
    return (
      typeof customElements !== "undefined" && doc.createElement("canvas").getContext("2d") !== null
    );
  } catch {
    return false;
  }
}

/** A part as the file gives it: its reference, its value, its library symbol and its fields. */
export interface PartFields {
  readonly reference: string;
  readonly value: string;
  readonly library: string;
  /** Every other field the file gives the part, by name, in the file's order; none empty (KiCad's
   * ``~`` is its mark for an empty field). */
  readonly fields: readonly (readonly [string, string])[];
}

/** A field KiCad writes as empty: no text, or its own mark for none. */
const EMPTY = new Set(["", "~"]);

function text(value: unknown): string {
  return typeof value === "string" ? value : "";
}

/**
 * The part the viewer says was clicked, or ``null`` when what was clicked is not a part: a
 * symbol is the one item with a library symbol and a list of named fields.
 */
export function partOf(item: unknown): PartFields | null {
  if (typeof item !== "object" || item === null) return null;
  const { lib_id: library, properties } = item as { lib_id?: unknown; properties?: unknown };
  if (typeof library !== "string" || !(properties instanceof Map)) return null;
  const named: (readonly [string, string])[] = [];
  for (const field of (properties as Map<unknown, unknown>).values()) {
    if (typeof field !== "object" || field === null) continue;
    const { name, text: said } = field as { name?: unknown; text?: unknown };
    if (typeof name === "string") named.push([name, text(said)]);
  }
  const of = (wanted: string) => named.find(([name]) => name === wanted)?.[1] ?? "";
  return {
    reference: of("Reference"),
    value: of("Value"),
    library,
    fields: named.filter(
      ([name, said]) => name !== "Reference" && name !== "Value" && !EMPTY.has(said.trim()),
    ),
  };
}

/** The drawing's own element and the viewer it carries, once both are there and drawn. */
function drawnViewer(embed: Element): EventTarget | null {
  const app = embed.shadowRoot?.querySelector("kc-schematic-app");
  const element = app?.shadowRoot?.querySelector("kc-schematic-viewer");
  if (element === null || element === undefined || !element.hasAttribute("loaded")) return null;
  const { viewer } = element as Element & { viewer?: unknown };
  return viewer instanceof EventTarget ? viewer : null;
}

type Shown = "waiting" | "drawn" | "picture";

/** What a click on the drawing chose: nothing yet, something that is not a part, or a part. */
type Chosen =
  { readonly kind: "none" } | { readonly kind: "other" } | (PartFields & { readonly kind: "part" });

export interface SchematicViewerProps {
  /** The schematic's name, as the module's file is named. */
  readonly name: string;
  /** The route the module's schematic is served at as text. */
  readonly source: string;
  /** What the screen shows for the schematic without the drawing: KiCad's picture, or why none. */
  readonly picture: ReactNode;
  /** Whether ``picture`` is KiCad's picture itself, kept beneath the drawing once it is shown. */
  readonly pictureServed: boolean;
  readonly load?: Loader;
  readonly read?: Reader;
  readonly drawable?: () => boolean;
  readonly readyWithinMs?: number;
}

export function SchematicViewer({
  name,
  source,
  picture,
  pictureServed,
  load = loadKiCanvas,
  read = readSource,
  drawable = canDraw,
  readyWithinMs = READY_WITHIN_MS,
}: SchematicViewerProps) {
  const [can] = useState(drawable);
  const [shown, setShown] = useState<Shown>(can ? "waiting" : "picture");
  const [chosen, setChosen] = useState<Chosen>({ kind: "none" });
  /** Why the drawing was given up, said beside the picture; ``null`` until it is. */
  const [why, setWhy] = useState<string | null>(null);
  const stage = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const host = stage.current;
    if (!can || host === null) return;
    const stop = new AbortController();
    let embed: HTMLElement | null = null;
    let looking: ReturnType<typeof setInterval> | undefined;
    let viewer: EventTarget | null = null;
    const onSelect = (event: Event) => {
      const item = (event as CustomEvent<{ item?: unknown }>).detail.item;
      if (item === undefined || item === null) setChosen({ kind: "none" });
      else {
        const part = partOf(item);
        setChosen(part === null ? { kind: "other" } : { kind: "part", ...part });
      }
    };
    const giveUp = (reason: string) => {
      if (stop.signal.aborted) return;
      stop.abort();
      clearInterval(looking);
      embed?.remove();
      setWhy(reason);
      setShown("picture");
    };
    const deadline = setTimeout(() => {
      giveUp(VIEWER_COPY.late(Math.round(readyWithinMs / 1000)));
    }, readyWithinMs);
    void (async () => {
      try {
        const [, schematic] = await Promise.all([
          load().catch(() => {
            throw new Error(VIEWER_COPY.notLoaded);
          }),
          read(source, stop.signal),
        ]);
        if (stop.signal.aborted) return;
        embed = document.createElement("kicanvas-embed");
        embed.setAttribute("controls", "basic");
        embed.setAttribute("controlslist", "nodownload nofullscreen nooverlay");
        // The file is handed over as text, so the viewer asks the server for nothing itself.
        const file = document.createElement("kicanvas-source");
        file.setAttribute("name", `${name}.kicad_sch`);
        file.append(document.createTextNode(schematic));
        embed.append(file);
        host.append(embed);
        const drawing = embed;
        looking = setInterval(() => {
          // Once read, the text is taken out again: the page holds the drawing, not the file.
          if (drawing.hasAttribute("loaded")) file.remove();
          const found = drawnViewer(drawing);
          if (found === null) return;
          clearInterval(looking);
          clearTimeout(deadline);
          viewer = found;
          viewer.addEventListener("kicanvas:select", onSelect);
          setShown("drawn");
        }, LOOK_EVERY_MS);
      } catch (error) {
        // The server's refusal, in its own words, or why the viewer did not load.
        giveUp(
          error instanceof Error && error.message !== "" ? error.message : VIEWER_COPY.notLoaded,
        );
      }
    })();
    return () => {
      stop.abort();
      clearTimeout(deadline);
      clearInterval(looking);
      viewer?.removeEventListener("kicanvas:select", onSelect);
      embed?.remove();
    };
  }, [can, source, name, load, read, readyWithinMs]);

  const drawn = shown === "drawn";
  return (
    <div
      className="pg-schematic-viewer"
      data-viewer={shown}
      aria-busy={shown === "waiting" ? "true" : undefined}
    >
      {can && shown !== "picture" && (
        <figure className="pg-schematic-viewer-figure">
          <div
            ref={stage}
            className="pg-schematic-viewer-stage"
            role="group"
            aria-label={VIEWER_COPY.drawing(name)}
          />
          <figcaption className="pg-schematic-viewer-caption">
            <span className="pg-schematic-viewer-lead">{VIEWER_COPY.caption}</span>{" "}
            <span className="pg-muted">{VIEWER_COPY.drawnBy}</span>
          </figcaption>
        </figure>
      )}
      {shown === "picture" && why !== null && (
        <p className="pg-panel-note" data-not-drawn>
          {VIEWER_COPY.notDrawn} {why}.
        </p>
      )}
      {drawn && <ChosenPart chosen={chosen} />}
      {drawn && pictureServed ? (
        <details className="pg-schematic-viewer-picture">
          <summary>{VIEWER_COPY.picture}</summary>
          {picture}
        </details>
      ) : (
        picture
      )}
    </div>
  );
}

/** What the last click on the drawing chose, said in text beside it. */
function ChosenPart({ chosen }: { readonly chosen: Chosen }) {
  return (
    <section
      className="pg-schematic-viewer-part"
      aria-label={VIEWER_COPY.partTitle}
      aria-live="polite"
      data-chosen={chosen.kind}
    >
      <h4 className="pg-design-subtitle">{VIEWER_COPY.partTitle}</h4>
      {chosen.kind === "none" ? (
        <p className="pg-panel-empty">{VIEWER_COPY.noPart}</p>
      ) : chosen.kind === "other" ? (
        <p className="pg-panel-empty">{VIEWER_COPY.notAPart}</p>
      ) : (
        <dl className="pg-schematic-viewer-fields">
          {(
            [
              [VIEWER_COPY.reference, chosen.reference],
              [VIEWER_COPY.value, chosen.value],
              [VIEWER_COPY.library, chosen.library],
              ...chosen.fields,
            ] as const
          ).map(([field, said], i) => (
            // A field is named by the file and two may share a name: its place keys it.
            <div key={`${String(i)}-${field}`} className="pg-schematic-viewer-field">
              <dt>{field}</dt>
              <dd>{said}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}
