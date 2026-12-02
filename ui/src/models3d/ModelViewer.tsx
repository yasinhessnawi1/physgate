/**
 * One model in 3D: the drawing, its controls, a plain caption, and the parts it holds.
 *
 * The drawing turns, moves and zooms by mouse, by touch, by the buttons beside it and by the
 * keyboard once it has the focus; the buttons are reached with Tab like any other. The parts are
 * listed from the model's record, by name and colour, so a reader who cannot see the drawing, or
 * a browser that cannot draw it, still reads what it holds. The engine is loaded the first time a
 * model is shown; a test hands in a stand-in.
 */
import "./models3d.css";

import { type KeyboardEvent, type ReactNode, useEffect, useId, useRef, useState } from "react";

import type { ModelFacts, ModelPart } from "../api/models";
import { Quantity } from "../design/components/data/Quantity";
import { type EngineLoader, loadEngine, type ViewerHandle } from "./engine";
import { MODEL_COPY } from "./words";

/** One turn of a key or a button, in degrees; one step of zoom. */
const TURN = 15;
const ZOOM = 0.15;

type Shown =
  | { readonly state: "loading" }
  | { readonly state: "ready" }
  | { readonly state: "failed"; readonly why: string };

export interface ModelViewerProps {
  /** The GLB file's address on this server. A caller keys the viewer by it, so a new model is a
   * new viewer that starts loading again. */
  readonly url: string;
  /** The view's name, for a reader who cannot see it. */
  readonly label: string;
  /** A short tag shown over the view: whose model it is. */
  readonly tag?: string;
  /** The plain sentence under it. */
  readonly caption: ReactNode;
  readonly facts: ModelFacts;
  readonly engine?: EngineLoader;
}

function PartLine({ part }: { readonly part: ModelPart }) {
  return (
    <li className="pg-model-part">
      <span className="pg-model-swatches" aria-hidden="true">
        {part.colours.length === 0 ? (
          <span className="pg-model-swatch pg-model-swatch-none" />
        ) : (
          part.colours.map((colour) => (
            <span key={colour} className="pg-model-swatch" style={{ backgroundColor: colour }} />
          ))
        )}
      </span>
      <span className="pg-model-part-name">{part.name}</span>
      {part.instances > 1 && <span className="pg-muted">{MODEL_COPY.placed(part.instances)}</span>}
      <span className="pg-visually-hidden">
        {part.colours.length === 0 ? MODEL_COPY.noColour : `colours ${part.colours.join(", ")}`}
      </span>
    </li>
  );
}

export function PartList({ facts }: { readonly facts: ModelFacts }) {
  return (
    <div className="pg-model-parts">
      <h4 className="pg-label">{MODEL_COPY.partsTitle}</h4>
      <ul aria-label={MODEL_COPY.partsTitle}>
        {facts.parts.map((part) => (
          <PartLine key={`${part.name} ${part.colours.join(" ")}`} part={part} />
        ))}
      </ul>
      {facts.moreParts > 0 && <p className="pg-muted">{MODEL_COPY.morePartsOf(facts.moreParts)}</p>}
      <p className="pg-panel-note pg-figure-line">
        {MODEL_COPY.facts} <span className="mono">{facts.glbFile}</span>{" "}
        <Quantity value={facts.glbSize.value} unit={facts.glbSize.unit} /> ·{" "}
        {MODEL_COPY.triangles(facts.triangles)} · {MODEL_COPY.within}{" "}
        <Quantity value={facts.linearDeflection.value} unit={facts.linearDeflection.unit} />
      </p>
    </div>
  );
}

/** The moves a key or a button makes. */
type Move =
  | "left"
  | "right"
  | "up"
  | "down"
  | "panLeft"
  | "panRight"
  | "panUp"
  | "panDown"
  | "in"
  | "out"
  | "fit";

function apply(view: ViewerHandle, move: Move): void {
  switch (move) {
    case "left":
      view.orbit(-TURN, 0);
      break;
    case "right":
      view.orbit(TURN, 0);
      break;
    case "up":
      view.orbit(0, -TURN);
      break;
    case "down":
      view.orbit(0, TURN);
      break;
    case "panLeft":
      view.pan(-1, 0);
      break;
    case "panRight":
      view.pan(1, 0);
      break;
    case "panUp":
      view.pan(0, 1);
      break;
    case "panDown":
      view.pan(0, -1);
      break;
    case "in":
      view.zoom(ZOOM);
      break;
    case "out":
      view.zoom(-ZOOM);
      break;
    case "fit":
      view.fit();
      break;
  }
}

/** The keys of the view, and the arrows with Shift held. */
const KEYS: Readonly<Record<string, Move>> = {
  ArrowLeft: "left",
  ArrowRight: "right",
  ArrowUp: "up",
  ArrowDown: "down",
  "+": "in",
  "=": "in",
  "-": "out",
  _: "out",
  f: "fit",
  F: "fit",
  "0": "fit",
  Home: "fit",
};
const SHIFTED: Readonly<Record<string, Move>> = {
  ArrowLeft: "panLeft",
  ArrowRight: "panRight",
  ArrowUp: "panUp",
  ArrowDown: "panDown",
};

/** What a key does to the view, or undefined when the key is not one of the view's. */
export function keyMove(key: string, shift: boolean): Move | undefined {
  return (shift ? SHIFTED[key] : undefined) ?? KEYS[key];
}

/** The buttons beside the view, in order. */
const BUTTONS: readonly (readonly [string, Move])[] = [
  [MODEL_COPY.turnLeft, "left"],
  [MODEL_COPY.turnRight, "right"],
  [MODEL_COPY.tiltUp, "up"],
  [MODEL_COPY.tiltDown, "down"],
  [MODEL_COPY.zoomIn, "in"],
  [MODEL_COPY.zoomOut, "out"],
  [MODEL_COPY.fit, "fit"],
];

export function ModelViewer({
  url,
  label,
  tag,
  caption,
  facts,
  engine = loadEngine,
}: ModelViewerProps) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<ViewerHandle | null>(null);
  const [shown, setShown] = useState<Shown>({ state: "loading" });
  const hint = useId();
  const status = useId();

  useEffect(() => {
    const box = host.current;
    if (box === null) return;
    let gone = false;
    let observer: ResizeObserver | null = null;
    engine()
      .then((loaded) => {
        if (gone) return;
        try {
          view.current = loaded.open(box, url, {
            onLoaded: () => {
              if (!gone) setShown({ state: "ready" });
            },
            onFailed: (why) => {
              if (!gone) setShown({ state: "failed", why });
            },
          });
        } catch (error) {
          setShown({
            state: "failed",
            why: error instanceof Error ? error.message : String(error),
          });
          return;
        }
        if (typeof ResizeObserver !== "undefined") {
          observer = new ResizeObserver(() => view.current?.resize());
          observer.observe(box);
        }
      })
      .catch(() => {
        if (!gone) setShown({ state: "failed", why: "the 3D view's engine could not be loaded" });
      });
    return () => {
      gone = true;
      observer?.disconnect();
      view.current?.destroy();
      view.current = null;
    };
  }, [url, engine]);

  const ready = shown.state === "ready";
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const move = keyMove(event.key, event.shiftKey);
    if (move === undefined || view.current === null || !ready) return;
    event.preventDefault();
    apply(view.current, move);
  };

  return (
    <figure className="pg-model" aria-label={label} data-state={shown.state}>
      <div className="pg-model-frame">
        {tag !== undefined && <span className="pg-model-tag">{tag}</span>}
        <div
          ref={host}
          className="pg-model-stage"
          role="application"
          aria-roledescription="3D view"
          aria-label={label}
          aria-describedby={`${hint} ${status}`}
          tabIndex={0}
          onKeyDown={onKeyDown}
        />
        <p id={status} className="pg-model-status" role="status" aria-live="polite">
          {shown.state === "loading"
            ? MODEL_COPY.loading
            : shown.state === "failed"
              ? `${MODEL_COPY.failed}: ${shown.why}.`
              : ""}
        </p>
      </div>
      <div className="pg-model-controls" role="toolbar" aria-label={MODEL_COPY.controls}>
        {BUTTONS.map(([name, move]) => (
          <button
            key={name}
            type="button"
            className="pg-btn pg-btn-ghost pg-btn-sm"
            disabled={!ready}
            onClick={() => {
              if (view.current !== null) apply(view.current, move);
            }}
          >
            {name}
          </button>
        ))}
      </div>
      <p id={hint} className="pg-panel-note">
        {MODEL_COPY.hint}
      </p>
      <figcaption className="pg-model-caption">{caption}</figcaption>
      <PartList facts={facts} />
    </figure>
  );
}
