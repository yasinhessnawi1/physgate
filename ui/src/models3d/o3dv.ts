/**
 * The 3D view's engine: Online 3D Viewer's ``EmbeddedViewer`` (MIT, Viktor Kovacs), over three.js
 * (MIT). Only a GLB file this server serves is ever opened: a self-contained file, with no image
 * and no extension that would make the engine fetch a decoder from elsewhere, which the server
 * checks before it serves one and the page's content security policy would refuse anyway.
 *
 * The engine's types name much of its viewer as ``any``; the few members used here are typed
 * once, below, where they cross into this module.
 */
import {
  CoordDistance3D,
  EdgeSettings,
  EmbeddedViewer,
  RGBAColor,
  RGBColor,
  ShadingType,
  type Camera,
} from "online-3d-viewer";

import { NO_WEBGL, type ViewerEngine } from "./engine";

/** The part of the engine's navigation this module moves the camera with. */
interface Navigation {
  GetCamera(): Camera;
  Orbit(angleX: number, angleY: number): void;
  Pan(moveX: number, moveY: number): void;
  Zoom(ratio: number): void;
  Update(): void;
}

/** The part of the engine's viewer this module uses. */
interface Drawn {
  readonly navigation: Navigation;
  readonly renderer: { forceContextLoss(): void };
  readonly camera: { near: number; far: number };
  readonly cameraValidator: { ForceUpdate(): void };
  readonly shadingModel: { readonly ambientLight: { readonly color: { set(hex: number): void } } };
  GetBoundingSphere(keep: () => boolean): { readonly radius: number } | null;
  FitSphereToWindow(sphere: unknown, animate: boolean): void;
  GetShadingType(): number;
  Render(): void;
}

/**
 * The near and far planes, as parts of the model's radius. The engine sets them by steps of
 * size (a model under 10 units across gets a near plane at 0.01), and a GLB file is in metres, so
 * a 46 mm bracket would clip 10 mm in front of the eye: zooming into a hole would cut it away.
 */
const NEAR = 1 / 200;
const FAR = 200;
/**
 * The ambient light of a model whose file paints its faces (the kit's): the engine lights such a
 * model with no ambient light at all, for a scene that has an environment map, which this view
 * has not; without one, a face turned from the light would be black.
 */
const AMBIENT = 0x404040;

function canDraw(): boolean {
  const probe = document.createElement("canvas");
  return probe.getContext("webgl2") !== null || probe.getContext("webgl") !== null;
}

export const engine: ViewerEngine = {
  open(host, url, events) {
    if (!canDraw()) throw new Error(NO_WEBGL);
    const embedded = new EmbeddedViewer(host, {
      // Opaque and light in either theme: the engine's drawing surface has no alpha, and the
      // kit's dark plastics and the edges need a light ground to be seen against.
      backgroundColor: new RGBAColor(238, 241, 245, 255),
      // A part whose STEP file paints nothing (a run's part) is drawn in a neutral grey.
      defaultColor: new RGBColor(176, 184, 196),
      // Edges where faces meet at more than 20 degrees: a hole's rim and a plate's corners.
      edgeSettings: new EdgeSettings(true, new RGBColor(40, 46, 56), 20),
      onModelLoaded: () => {
        const viewer = drawn();
        const sphere = viewer.GetBoundingSphere(() => true);
        if (sphere !== null && sphere.radius > 0) {
          viewer.camera.near = sphere.radius * NEAR;
          viewer.camera.far = sphere.radius * FAR;
          viewer.cameraValidator.ForceUpdate();
        }
        if (viewer.GetShadingType() === ShadingType.Physical)
          viewer.shadingModel.ambientLight.color.set(AMBIENT);
        viewer.Render();
        events.onLoaded();
      },
      onModelLoadFailed: () => {
        events.onFailed("the 3D view could not read the model file");
      },
    });
    embedded.LoadModelFromUrlList([url]);
    // The crossing: the engine's own declaration types its viewer's members as any.
    const drawn = (): Drawn => {
      const viewer: Drawn = embedded.GetViewer();
      return viewer;
    };
    const moved = (move: (navigation: Navigation) => void) => {
      const { navigation } = drawn();
      move(navigation);
      navigation.Update();
    };
    return {
      orbit(across, up) {
        moved((n) => {
          n.Orbit(across, up);
        });
      },
      pan(across, up) {
        moved((n) => {
          const camera = n.GetCamera();
          const step = CoordDistance3D(camera.eye, camera.center) / 20;
          n.Pan(across * step, up * step);
        });
      },
      zoom(ratio) {
        moved((n) => {
          n.Zoom(ratio);
        });
      },
      fit() {
        const viewer = drawn();
        viewer.FitSphereToWindow(
          viewer.GetBoundingSphere(() => true),
          true,
        );
      },
      resize() {
        embedded.Resize();
      },
      destroy() {
        const viewer = drawn();
        embedded.Destroy();
        // A page holds only so many drawing surfaces; this one is given back at once.
        viewer.renderer.forceContextLoss();
        host.replaceChildren();
      },
    };
  },
};
