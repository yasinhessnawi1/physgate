/**
 * The guide's 3D stage: the build in the run's own frame, seen by a camera that glides from one
 * step's view to the next. In a step, its new parts wait where they come from, then come in one
 * group after another and take their colour of being new with them; the parts of earlier steps
 * stand in place. A step plays over and over until it is stopped. The whole build can be turned and pulled apart.
 *
 * Nothing is drawn while nothing moves: a frame is asked for only by a change, and a finished step
 * waits for its next time round without one.
 */
import {
  Box3,
  Color,
  type DirectionalLight,
  type Group,
  LineBasicMaterial,
  Mesh,
  type MeshStandardMaterial,
  PCFSoftShadowMap,
  PerspectiveCamera,
  PlaneGeometry,
  Quaternion,
  Scene,
  ShadowMaterial,
  type TubeGeometry,
  Vector3,
  WebGLRenderer,
} from "three";

import type { Guide, GuideMove, Vec3 } from "../api/buildGuide";
import type { Theme } from "../design/tokens";
import type { Show, Stage, StageOptions } from "./engine";
import { EDGE, GROUND } from "./materials";
import { type Asset, build, lit, type Mark, poseMatrix, rim, strung } from "./shop";

/** The camera's opening from top to bottom, in degrees; the server's rules judge a step by it. */
export const VIEW_DEGREES = 32;
/** How far a pointer moves before it is a drag, in pixels: less is a click or an unsteady hand. */
const DRAG_PX = 6;
const RAD = Math.PI / 180;
/** Seconds: the wait before the first part moves, one group's way in, and between two groups. */
const WAIT = 0.55;
const TRAVEL = 1.05;
const BETWEEN = 0.42;
const GLIDE = 0.9;
const WIRES_IN = 1.3;
/** How long a finished step is shown before it plays again. */
const REST = 2;
/** Whole turns a screw or a nut makes on its way in. */
const TWISTS = 3;

interface Placed {
  readonly group: Group;
  readonly mark: Mark;
  readonly at: Vector3;
  readonly turn: Quaternion;
  readonly twists: boolean;
  /** The step it arrives in. */
  readonly step: number;
  /** How far it goes when the build is pulled apart. */
  readonly apart: Vector3;
}

interface Cable {
  readonly mesh: Mesh<TubeGeometry, MeshStandardMaterial>;
  readonly step: number;
  readonly length: number;
}

interface View {
  azimuth: number;
  elevation: number;
  distance: number;
  readonly target: Vector3;
}

/** One group on its way: from ``start`` to its place, beginning at ``from`` seconds. */
interface Way {
  readonly parts: readonly Placed[];
  readonly start: Vector3;
  readonly from: number;
}

const clamp = (x: number, low = 0, high = 1): number => Math.max(low, Math.min(high, x));
/** Quick to leave, long to land. */
const landing = (x: number): number => 1 - (1 - x) ** 3;
const gliding = (x: number): number => (x < 0.5 ? 4 * x ** 3 : 1 - (-2 * x + 2) ** 3 / 2);
const vec = (v: Vec3): Vector3 => new Vector3(...v);
/** The nearest way round to ``to`` from ``from``, in radians. */
const nearest = (from: number, to: number): number =>
  from + Math.atan2(Math.sin(to - from), Math.cos(to - from));

export class GuideStage implements Stage {
  private readonly renderer: WebGLRenderer;
  private readonly scene = new Scene();
  private readonly camera = new PerspectiveCamera(VIEW_DEGREES, 1, 5, 6000);
  private readonly key: DirectionalLight;
  private readonly floor: Mesh<PlaneGeometry, ShadowMaterial>;
  private readonly edge = new LineBasicMaterial({ color: EDGE, transparent: true, opacity: 0.55 });
  private readonly round = rim();
  private readonly placed = new Map<string, Placed>();
  private readonly cables: Cable[] = [];
  private readonly middle = new Vector3();
  private readonly reach: number;

  private what: Show = { kind: "whole", apart: 0, turning: false };
  private ways: readonly Way[] = [];
  /** Whether anything was asked for yet: until then the view is the one it was made with. */
  private begun = false;
  private time = 0;
  private ends = 0;
  /** Whether the step's time runs; stopped, it stands at the frame it was at. */
  private playing = false;
  /** The wait of a finished step before it begins again, or 0. */
  private rest = 0;
  private still: boolean;
  private view: View;
  private from: View;
  private wanted: View;
  private glide = 1;
  private frame = 0;
  private last = 0;
  /** The finger or button that is down; it turns nothing until it has moved enough to mean it. */
  private pointer: { id: number; x: number; y: number; turns: boolean } | null = null;
  private seen = true;
  private readonly sizes: ResizeObserver | null;
  private readonly sight: IntersectionObserver | null;

  constructor(
    private readonly host: HTMLElement,
    private readonly guide: Guide,
    assets: ReadonlyMap<string, Asset>,
    private readonly options: StageOptions,
  ) {
    this.renderer = new WebGLRenderer({ antialias: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = PCFSoftShadowMap;
    this.still = options.still;
    this.key = lit(this.renderer, this.scene);
    this.camera.up.set(0, 0, 1);

    const box = this.place(assets);
    box.getCenter(this.middle);
    this.reach = box.getSize(new Vector3()).length() / 2;
    this.strings();
    this.floor = new Mesh(
      new PlaneGeometry(this.reach * 12, this.reach * 12),
      new ShadowMaterial(),
    );
    this.paint(options.theme);
    this.floor.position.set(this.middle.x, this.middle.y, box.min.z);
    this.floor.receiveShadow = true;
    this.scene.add(this.floor);
    this.shade();

    this.view = this.home();
    this.from = this.view;
    this.wanted = this.view;

    const canvas = this.renderer.domElement;
    canvas.className = "pg-guide-canvas";
    host.replaceChildren(canvas);
    canvas.addEventListener("pointerdown", this.press);
    canvas.addEventListener("pointermove", this.drag);
    canvas.addEventListener("pointerup", this.release);
    canvas.addEventListener("pointercancel", this.release);
    canvas.addEventListener("wheel", this.wheel, { passive: false });
    this.sizes =
      typeof ResizeObserver === "undefined"
        ? null
        : new ResizeObserver(() => {
            this.resize();
          });
    this.sizes?.observe(host);
    this.sight =
      typeof IntersectionObserver === "undefined"
        ? null
        : new IntersectionObserver((entries) => {
            this.seen = entries.at(-1)?.isIntersecting ?? true;
            if (this.seen) this.ask();
            else this.wake();
          });
    this.sight?.observe(host);
    this.resize();
  }

  /** Every part in its place; the box round the finished build. */
  private place(assets: ReadonlyMap<string, Asset>): Box3 {
    const arrives = new Map<string, number>();
    const came = new Map<string, Vector3>();
    this.guide.assembly.forEach((step, at) => {
      for (const move of step.arrivals) for (const id of move.instances) arrives.set(id, at);
      for (const move of [...step.arrivals, ...step.moves])
        for (const id of move.instances)
          came.set(id, (came.get(id) ?? new Vector3()).add(vec(move.start)));
    });
    const all = new Box3();
    for (const one of this.guide.instances) {
      const asset = assets.get(one.part);
      const part = this.guide.parts.get(one.part);
      if (asset === undefined || part === undefined) continue;
      const { group, mark } = build(asset, this.edge, this.round);
      const at = new Vector3();
      const turn = new Quaternion();
      poseMatrix(one).decompose(at, turn, new Vector3());
      group.position.copy(at);
      group.quaternion.copy(turn);
      this.scene.add(group);
      group.updateMatrixWorld(true);
      all.union(asset.bounds.clone().applyMatrix4(group.matrixWorld));
      this.placed.set(one.id, {
        group,
        mark,
        at,
        turn,
        twists: part.role === "fastener" && part.drawn?.name !== "washer",
        // One that no step brings, such as a battery, is only in the finished build.
        step: arrives.get(one.id) ?? this.guide.assembly.length,
        apart: one.apart === null ? (came.get(one.id) ?? new Vector3()) : vec(one.apart),
      });
    }
    return all;
  }

  /** The guide's cables, as soft tubes that grow along their length when their step comes. */
  private strings(): void {
    for (const one of this.guide.cables) {
      const mesh = strung(one);
      this.scene.add(mesh);
      this.cables.push({
        mesh,
        step: this.guide.assembly.findIndex((step) => step.id === one.step),
        length: mesh.geometry.index?.count ?? 0,
      });
    }
  }

  /** The key light's shadow covers the build and little more, so its edge stays sharp. */
  private shade(): void {
    const { shadow } = this.key;
    const wide = this.reach * 2.2;
    this.key.castShadow = true;
    this.key.target.position.copy(this.middle);
    this.key.position.copy(this.middle).add(new Vector3(0.5, 0.42, 1).setLength(this.reach * 5));
    shadow.camera.left = shadow.camera.bottom = -wide;
    shadow.camera.right = shadow.camera.top = wide;
    shadow.camera.near = this.reach;
    shadow.camera.far = this.reach * 12;
    shadow.mapSize.set(2048, 2048);
    shadow.bias = -0.0006;
    shadow.normalBias = 0.35;
    shadow.radius = 4;
    shadow.camera.updateProjectionMatrix();
  }

  /** The view of the whole build, further away the more it is pulled apart. */
  private home(apart = 0): View {
    const far = (this.reach * 1.02) / Math.sin((VIEW_DEGREES / 2) * RAD);
    return {
      azimuth: 38 * RAD,
      elevation: 17 * RAD,
      distance: far * (1 + apart * 0.95),
      target: this.middle.clone(),
    };
  }

  private paint(theme: Theme): void {
    this.scene.background = new Color(GROUND[theme]);
    this.floor.material.opacity = theme === "dark" ? 0.4 : 0.2;
  }

  set({ theme, still }: Pick<StageOptions, "theme" | "still">): void {
    this.paint(theme);
    if (still && !this.still) {
      if (this.glide < 1) this.view = this.wanted;
      this.glide = 1;
      if (this.playing) {
        this.wake();
        this.playing = false;
        this.time = this.done;
      }
    }
    this.still = still;
    this.ask();
  }

  show(what: Show): void {
    const was = this.begun ? this.what : null;
    this.begun = true;
    this.what = what;
    this.wake();
    if (what.kind === "step") {
      this.lay(what.index);
      this.playing = !this.still;
      const { target, azimuth, elevation, distance } = this.guide.assembly[what.index]?.camera ?? {
        target: [0, 0, 0] as const,
        azimuth: 40,
        elevation: 20,
        distance: 500,
      };
      this.look({
        azimuth: azimuth * RAD,
        elevation: elevation * RAD,
        distance,
        target: vec(target),
      });
    } else {
      this.ways = [];
      this.ends = 0;
      for (const one of this.placed.values()) {
        one.group.visible = true;
        one.mark("settled");
      }
      const home = this.home(what.apart);
      if (was?.kind !== "whole") this.look(home);
      // Pulling apart keeps the side a person turned to, and only steps back from it.
      else if (was.apart !== what.apart)
        this.view = { ...this.view, distance: home.distance, target: home.target };
    }
    this.ask();
  }

  play(on: boolean): void {
    if (this.what.kind !== "step" || this.playing === on) return;
    this.wake();
    this.playing = on;
    // Played when finished, it begins again.
    if (on && this.time >= this.done) this.time = 0;
    this.ask();
  }

  /** When everything of the step is in, its wires too. */
  private get done(): number {
    return this.ends + WIRES_IN;
  }

  /** End the wait before the next time round, if there is one. */
  private wake(): void {
    window.clearTimeout(this.rest);
    this.rest = 0;
  }

  /** The rest is over. Its first frame is drawn at once, so that is what a stop then holds. */
  private readonly again = (): void => {
    this.rest = 0;
    this.time = 0;
    this.move(0);
    this.draw();
    this.ask();
  };

  /** Who is there in step ``index``, who is new, and each group's way in. */
  private lay(index: number): void {
    const step = this.guide.assembly[index];
    if (step === undefined) return;
    const aside = new Set(step.aside);
    const moved = new Set(step.moves.flatMap((move) => move.instances));
    for (const [id, one] of this.placed) {
      one.group.visible = one.step <= index && !aside.has(id);
      // A step left before its parts were in leaves none of them hanging.
      one.group.position.copy(one.at);
      one.group.quaternion.copy(one.turn);
      one.mark(one.step === index ? "new" : moved.has(id) ? "moved" : "settled");
    }
    const way = (move: GuideMove, from: number): Way => ({
      parts: move.instances.flatMap((id) => this.placed.get(id) ?? []),
      start: vec(move.start),
      from,
    });
    const ways = step.moves.map((move) => way(move, WAIT));
    const after = step.moves.length > 0 ? WAIT + TRAVEL * 0.7 : WAIT;
    this.ways = [...ways, ...step.arrivals.map((move, i) => way(move, after + i * BETWEEN))];
    this.ends = Math.max(...this.ways.map((one) => one.from)) + TRAVEL;
    this.time = this.still ? this.done : 0;
  }

  /** Glide to ``to``, or stand there at once when nothing may move by itself. */
  private look(to: View): void {
    this.from = { ...this.view, target: this.view.target.clone() };
    this.wanted = { ...to, azimuth: nearest(this.view.azimuth, to.azimuth) };
    this.glide = 0;
    if (this.still) {
      this.glide = 1;
      this.view = this.wanted;
    }
  }

  turn(across: number, up: number): void {
    this.hold();
    this.view.azimuth += across * RAD;
    this.view.elevation = clamp(this.view.elevation + up * RAD, -80 * RAD, 85 * RAD);
    this.ask();
  }

  zoom(ratio: number): void {
    this.hold();
    this.view.distance = clamp(this.view.distance / ratio, this.reach * 0.5, this.reach * 14);
    this.ask();
  }

  reset(): void {
    const step = this.what.kind === "step" ? this.guide.assembly[this.what.index] : undefined;
    if (step === undefined) this.look(this.home(this.what.kind === "whole" ? this.what.apart : 0));
    else
      this.look({
        azimuth: step.camera.azimuth * RAD,
        elevation: step.camera.elevation * RAD,
        distance: step.camera.distance,
        target: vec(step.camera.target),
      });
    this.ask();
  }

  /** The person has the view: it stays where they turn it, and turns by itself no more until it
   * is asked to again. */
  private hold(): void {
    if (this.what.kind === "whole" && this.what.turning) {
      this.what = { ...this.what, turning: false };
      this.options.taken?.();
    }
    this.glide = 1;
    this.view = { ...this.view, target: this.view.target.clone() };
  }

  private readonly press = (event: PointerEvent): void => {
    this.pointer = { id: event.pointerId, x: event.clientX, y: event.clientY, turns: false };
    this.renderer.domElement.setPointerCapture(event.pointerId);
  };

  private readonly drag = (event: PointerEvent): void => {
    const was = this.pointer;
    if (was?.id !== event.pointerId) return;
    const [across, down] = [event.clientX - was.x, event.clientY - was.y];
    // A finger moving up or down scrolls the page; across, it turns the model.
    const touch = event.pointerType === "touch";
    const moved = touch ? Math.abs(across) : Math.hypot(across, down);
    if (!was.turns && (moved < DRAG_PX || (touch && moved <= Math.abs(down)))) return;
    this.pointer = { id: event.pointerId, x: event.clientX, y: event.clientY, turns: true };
    this.turn(-across * 0.5, touch ? 0 : down * 0.4);
  };

  private readonly release = (): void => {
    this.pointer = null;
  };

  /** The wheel scrolls the page; with Ctrl held, or a pinch on a trackpad, it zooms. */
  private readonly wheel = (event: WheelEvent): void => {
    if (!event.ctrlKey && !event.metaKey) return;
    event.preventDefault();
    this.zoom(Math.exp(-event.deltaY * 0.01));
  };

  private resize(): void {
    const { clientWidth: w, clientHeight: h } = this.host;
    if (w === 0 || h === 0) return;
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    // A tall narrow picture opens wider, so what fits across still fits.
    const half = Math.tan((VIEW_DEGREES / 2) * RAD) / Math.min(1, this.camera.aspect);
    this.camera.fov = (2 * Math.atan(half)) / RAD;
    this.camera.updateProjectionMatrix();
    this.draw();
  }

  /** Ask for frames for as long as something moves. */
  private ask(): void {
    if (this.frame !== 0) return;
    this.last = performance.now();
    this.frame = requestAnimationFrame(this.tick);
  }

  private readonly tick = (now: number): void => {
    this.frame = 0;
    const passed = clamp((now - this.last) / 1000, 0, 0.06);
    this.last = now;
    const more = this.move(passed);
    this.draw();
    if (more && this.seen) this.frame = requestAnimationFrame(this.tick);
  };

  /** Take everything ``passed`` seconds on; whether anything still moves. */
  private move(passed: number): boolean {
    let more = false;
    if (this.glide < 1) {
      this.glide = clamp(this.glide + passed / GLIDE);
      const t = gliding(this.glide);
      const mix = (a: number, b: number): number => a + (b - a) * t;
      this.view = {
        azimuth: mix(this.from.azimuth, this.wanted.azimuth),
        elevation: mix(this.from.elevation, this.wanted.elevation),
        distance: mix(this.from.distance, this.wanted.distance),
        target: this.from.target.clone().lerp(this.wanted.target, t),
      };
      more = true;
    } else if (this.what.kind === "whole" && this.what.turning) {
      this.view.azimuth += passed * 0.32;
      more = true;
    }
    if (this.what.kind === "step") {
      if (this.playing && this.rest === 0) {
        this.time = Math.min(this.time + passed, this.done);
        if (this.time < this.done) more = true;
        // Out of sight it waits to be seen again, and rests then.
        else if (this.seen) this.rest = window.setTimeout(this.again, REST * 1000);
      }
      for (const way of this.ways) {
        const left = 1 - landing(clamp((this.time - way.from) / TRAVEL));
        for (const part of way.parts) {
          part.group.position.copy(part.at).addScaledVector(way.start, left);
          part.group.quaternion.copy(part.turn);
          if (part.twists) part.group.rotateZ(left * TWISTS * 2 * Math.PI);
        }
      }
    } else {
      const { apart } = this.what;
      for (const part of this.placed.values()) {
        part.group.position.copy(part.at).addScaledVector(part.apart, apart);
        part.group.quaternion.copy(part.turn);
      }
    }
    this.pull();
    return more;
  }

  /** The cables of the steps so far, this step's growing in once its parts are in place. */
  private pull(): void {
    for (const cable of this.cables) {
      let part = 0;
      if (this.what.kind === "whole") part = this.what.apart < 0.02 ? 1 : 0;
      else if (cable.step < this.what.index) part = 1;
      else if (cable.step === this.what.index)
        part = clamp((this.time - this.ends + 0.3) / WIRES_IN);
      cable.mesh.visible = part > 0;
      cable.mesh.geometry.setDrawRange(0, Math.floor((cable.length * part) / 48) * 48);
    }
  }

  private draw(): void {
    const { azimuth, elevation, distance, target } = this.view;
    this.camera.position.set(
      target.x + distance * Math.cos(elevation) * Math.cos(azimuth),
      target.y + distance * Math.cos(elevation) * Math.sin(azimuth),
      target.z + distance * Math.sin(elevation),
    );
    this.camera.lookAt(target);
    // From below, and while the build hangs apart, there is no ground to stand on.
    this.floor.visible =
      elevation > 0.02 && !(this.what.kind === "whole" && this.what.apart > 0.02);
    this.renderer.render(this.scene, this.camera);
  }

  destroy(): void {
    cancelAnimationFrame(this.frame);
    this.wake();
    this.sizes?.disconnect();
    this.sight?.disconnect();
    for (const { mesh } of this.cables) {
      mesh.geometry.dispose();
      mesh.material.dispose();
    }
    this.floor.geometry.dispose();
    this.floor.material.dispose();
    this.edge.dispose();
    this.round.dispose();
    this.scene.environment?.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
    this.host.replaceChildren();
  }
}
