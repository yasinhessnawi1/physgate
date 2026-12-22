/**
 * The build guide's 3D stage behind one small interface, so a screen and its tests speak only
 * this: the tests hand in a stand-in, since a test's document draws no WebGL. The real one draws
 * with three.js and is a chunk of its own, loaded the first time a guide is shown.
 */
import type { Guide } from "../api/buildGuide";
import type { Theme } from "../design/tokens";

/** What the stage shows. */
export type Show =
  /** The finished build; ``apart`` from 0 (together) to 1 (every part pulled out). */
  | { readonly kind: "whole"; readonly apart: number; readonly turning: boolean }
  /** One assembly step: its parts come in, those of earlier steps are in place. */
  | { readonly kind: "step"; readonly index: number };

export interface Stage {
  show(what: Show): void;
  /** Bring the step's parts in again. */
  replay(): void;
  /** Turn the view about the model, in degrees across and up. */
  turn(across: number, up: number): void;
  /** Come closer (above 1) or move away (below 1). */
  zoom(ratio: number): void;
  /** The view the step asks for again. */
  reset(): void;
  destroy(): void;
}

export interface Shop {
  /** A stage inside ``host``. ``still`` moves nothing by itself: parts are shown in place. */
  open(host: HTMLElement, options: { readonly theme: Theme; readonly still: boolean }): Stage;
  /** A small picture of one part, drawn into ``canvas``. */
  picture(canvas: HTMLCanvasElement, part: string, theme: Theme): void;
  destroy(): void;
}

/** Everything drawn of one guide: its model files are read once, then shared. */
export type GuideEngine = (guide: Guide, base: string) => Promise<Shop>;
export type EngineLoader = () => Promise<GuideEngine>;

export const loadGuideEngine: EngineLoader = () => import("./shop").then((m) => m.openShop);
