/**
 * The 3D view's engine, behind one small interface.
 *
 * The engine is Online 3D Viewer's (MIT), which draws with three.js. It is loaded only when a 3D
 * view is first shown, as a chunk of its own, so no other screen carries it. A screen and its
 * tests speak only this interface: the tests hand in a stand-in engine, since a test's document
 * draws no WebGL.
 */

/** What a screen can do with a model once it is opened. */
export interface ViewerHandle {
  /** Turn the view about the model, in degrees across and up. */
  orbit(degreesAcross: number, degreesUp: number): void;
  /** Move the view across and up, in twentieths of the distance to the model. */
  pan(across: number, up: number): void;
  /** Come closer (a positive ratio) or move away (a negative one). */
  zoom(ratio: number): void;
  /** Frame the whole model again. */
  fit(): void;
  /** Size the drawing to its box again, after the box changed size. */
  resize(): void;
  /** Let go of the drawing surface, and everything drawn on it. */
  destroy(): void;
}

export interface ViewerEvents {
  readonly onLoaded: () => void;
  readonly onFailed: (why: string) => void;
}

export interface ViewerEngine {
  /**
   * Draw the model at ``url`` (a GLB file this server serves) inside ``host``.
   *
   * Throws when this browser cannot draw in 3D at all (no WebGL); the screen then says so.
   */
  open(host: HTMLElement, url: string, events: ViewerEvents): ViewerHandle;
}

/** How a screen gets the engine: the real one is loaded on first use. */
export type EngineLoader = () => Promise<ViewerEngine>;

export const loadEngine: EngineLoader = () => import("./o3dv").then((m) => m.engine);

/** Said when a browser has no WebGL: the model's parts are still listed beside it. */
export const NO_WEBGL = "this browser cannot draw in 3D here (it offers no WebGL)";
