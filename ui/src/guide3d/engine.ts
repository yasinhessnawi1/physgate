/**
 * The build guide's 3D stage behind one small interface, so a screen and its tests speak only
 * this: the tests hand in a stand-in, since a test's document draws no WebGL. The real one draws
 * with three.js and is a chunk of its own, loaded the first time a guide is shown.
 */
import type { Guide, Shown } from "../api/buildGuide";
import type { Theme } from "../design/tokens";

/** What the stage shows. */
export type Show =
  /** The finished build; ``apart`` from 0 (together) to 1 (every part pulled out). */
  | { readonly kind: "whole"; readonly apart: number; readonly turning: boolean }
  /** One assembly step: its parts come in, over and over; those of earlier steps are in place. */
  | { readonly kind: "step"; readonly index: number };

export interface Stage {
  show(what: Show): void;
  /** Play the step over and over, or stop it at the frame it is at. */
  play(on: boolean): void;
  /** The page's theme or the wish for less motion changed. What is shown, its frame and its view
   * stay; only a step that plays stands finished once nothing may move by itself. */
  set(now: Pick<StageOptions, "theme" | "still">): void;
  /** Turn the view about the model, in degrees across and up. */
  turn(across: number, up: number): void;
  /** Come closer (above 1) or move away (below 1). */
  zoom(ratio: number): void;
  /** The view the step asks for again. */
  reset(): void;
  destroy(): void;
}

export interface StageOptions {
  readonly theme: Theme;
  /** Nothing moves by itself: parts are shown in place, and a view is there at once. */
  readonly still: boolean;
  /** Said when a person turns or zooms the view: the stage has stopped turning by itself. */
  readonly taken?: () => void;
}

export interface Shop {
  /** A stage inside ``host``. */
  open(host: HTMLElement, options: StageOptions): Stage;
  /** A small picture, drawn into ``canvas``. */
  picture(canvas: HTMLCanvasElement, what: Shown, theme: Theme): void;
  destroy(): void;
}

/** Everything drawn of one guide: its model files are read once, then shared. */
export type GuideEngine = (guide: Guide, base: string) => Promise<Shop>;
export type EngineLoader = () => Promise<GuideEngine>;

export const loadGuideEngine: EngineLoader = () => import("./shop").then((m) => m.openShop);
