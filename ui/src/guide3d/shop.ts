/**
 * One guide's parts, made ready to draw: the model files read once from this server, the drawn
 * parts drawn once, then shared by the stage and by every small picture. A part whose maker's
 * model the server names is shown as that model; any other bought part is drawn.
 */
import {
  AmbientLight,
  BackSide,
  Box3,
  type BufferGeometry,
  CatmullRomCurve3,
  Color,
  DirectionalLight,
  EdgesGeometry,
  Euler,
  Group,
  LineBasicMaterial,
  LineSegments,
  Matrix4,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  NeutralToneMapping,
  PerspectiveCamera,
  PMREMGenerator,
  Quaternion,
  Scene,
  ShaderMaterial,
  type Texture,
  TubeGeometry,
  Vector3,
  WebGLRenderer,
} from "three";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";

import {
  type Guide,
  type GuideCable,
  type GuidePart,
  guideModelRoute,
  hasPicture,
  type Pose,
  type Shown,
  type Supply,
  type Vec3,
} from "../api/buildGuide";
import { NO_WEBGL } from "../models3d/engine";
import { arrowLine, arrowShape } from "./arrows";
import { draw, PART_VIEW, partView } from "./drawn";
import type { GuideEngine, Shop } from "./engine";
import type { Piece } from "./kit";
import {
  css,
  EDGE,
  type Finish,
  FINISHES,
  type FinishName,
  GROUND,
  NEW_PART,
  WIRES,
} from "./materials";
import { GuideStage } from "./stage";
import { drawSupply, SUPPLY_VIEW } from "./supplies";

const RAD = Math.PI / 180;
/** Faces that meet at more than this many degrees get a line, on a printed part. */
const EDGE_DEGREES = 28;
/** An arrow's line, as a share of the build's own size. */
const ARROW_THICK = 0.02;

/** One finish of a part: its joined geometry, and its look in place and while it is new. */
export interface Skin {
  readonly geometry: BufferGeometry;
  readonly settled: MeshStandardMaterial;
  readonly fresh: MeshStandardMaterial;
}

export interface Asset {
  readonly skins: readonly Skin[];
  readonly edges: BufferGeometry | null;
  /** The whole part's surface, for the line round it; none for a fastener, which turns orange. */
  readonly shell: BufferGeometry | null;
  readonly bounds: Box3;
}

/** The matrix of a pose given in millimetres and degrees. */
export function poseMatrix({ position, rotation }: Pose): Matrix4 {
  const [x, y, z] = rotation;
  return new Matrix4().compose(
    new Vector3(...position),
    new Quaternion().setFromEuler(new Euler(x * RAD, y * RAD, z * RAD, "XYZ")),
    new Vector3(1, 1, 1),
  );
}

/** A model file's metres with y up, as millimetres with z up. */
const FROM_FILE = new Matrix4()
  .makeRotationX(Math.PI / 2)
  .multiply(new Matrix4().makeScale(1000, 1000, 1000));

/** A plain part's material while it is new: orange. Any other part keeps its colours, and is
 * drawn with an orange line round it instead (:func:`rim`). */
function freshOf(settled: MeshStandardMaterial, whole: boolean): MeshStandardMaterial {
  if (!whole) return settled;
  const fresh = settled.clone();
  fresh.color.set(NEW_PART);
  fresh.metalness = Math.min(settled.metalness, 0.35);
  return fresh;
}

/**
 * The line round a new part: the part drawn once more behind itself, its back faces alone, each
 * point pushed out along its normal by the same width on the screen however far away it is.
 */
export function rim(): ShaderMaterial {
  return new ShaderMaterial({
    side: BackSide,
    uniforms: { colour: { value: new Color(NEW_PART) }, wide: { value: 0.0075 } },
    vertexShader: `
      uniform float wide;
      void main() {
        // Set a little back, so the line runs round the part and not over its own details.
        vec4 seen = modelViewMatrix * vec4(position, 1.0);
        seen.xyz += normalize(seen.xyz) * 4.0;
        vec4 at = projectionMatrix * seen;
        vec2 way = (projectionMatrix * vec4(normalize(normalMatrix * normal), 0.0)).xy;
        float size = length(way);
        if (size > 0.0001) at.xy += way / size * wide * at.w * vec2(projectionMatrix[0][0] / projectionMatrix[1][1], 1.0);
        gl_Position = at;
      }`,
    fragmentShader: `
      uniform vec3 colour;
      void main() {
        gl_FragColor = vec4(colour, 1.0);
        #include <colorspace_fragment>
      }`,
  });
}

/** The looks shared by every drawn part, one material a finish. */
class Looks {
  private readonly held = new Map<string, readonly [MeshStandardMaterial, MeshStandardMaterial]>();

  of(finish: FinishName, whole: boolean): readonly [MeshStandardMaterial, MeshStandardMaterial] {
    const key = `${finish} ${String(whole)}`;
    const known = this.held.get(key);
    if (known !== undefined) return known;
    const { colour, metal, rough, clear }: Finish = FINISHES[finish];
    const settled = new MeshStandardMaterial({
      color: colour,
      metalness: metal,
      roughness: rough,
      ...(clear === undefined ? {} : { transparent: true, opacity: clear, depthWrite: false }),
    });
    const made = [settled, freshOf(settled, whole)] as const;
    this.held.set(key, made);
    return made;
  }

  /** Words on a face: their picture over a clear ground, drawn just above it. */
  print(
    finish: FinishName,
    picture: Texture,
  ): readonly [MeshStandardMaterial, MeshStandardMaterial] {
    const made = new MeshStandardMaterial({
      map: picture,
      transparent: true,
      roughness: FINISHES[finish].rough,
      polygonOffset: true,
      polygonOffsetFactor: -2,
      polygonOffsetUnits: -2,
    });
    return [made, made];
  }

  /** A maker's own colour. A plain grey is metal in the hand, whatever the file says of it. */
  paint(colour: Color): readonly [MeshStandardMaterial, MeshStandardMaterial] {
    const key = `paint ${colour.getHexString()}`;
    const known = this.held.get(key);
    if (known !== undefined) return known;
    const hsl = { h: 0, s: 0, l: 0 };
    colour.getHSL(hsl);
    const metal = hsl.s < 0.18 && hsl.l > 0.12 && hsl.l < 0.92;
    const settled = new MeshStandardMaterial({
      color: colour,
      metalness: metal ? 0.7 : 0.05,
      roughness: metal ? 0.36 : 0.5,
    });
    const made = [settled, freshOf(settled, false)] as const;
    this.held.set(key, made);
    return made;
  }
}

function boundsOf(all: readonly Skin[]): Box3 {
  const box = new Box3();
  for (const { geometry } of all) {
    geometry.computeBoundingBox();
    if (geometry.boundingBox !== null) box.union(geometry.boundingBox);
  }
  return box;
}

/** A model file's triangles, joined by colour, in the part's own frame. */
async function fromFile(data: ArrayBuffer, part: GuidePart, looks: Looks): Promise<Asset> {
  const { scene } = await new GLTFLoader().parseAsync(data, "");
  scene.updateMatrixWorld(true);
  const into = new Matrix4();
  if (part.maker !== null) into.copy(poseMatrix(part.maker));
  into.multiply(FROM_FILE);
  const byColour = new Map<string, { colour: Color; all: BufferGeometry[] }>();
  scene.traverse((node) => {
    if (!(node instanceof Mesh)) return;
    // The loader's meshes are its own class of a geometry and one standard material each.
    const { geometry, material } = node as Mesh<BufferGeometry, MeshStandardMaterial>;
    const flat = geometry.index === null ? geometry.clone() : geometry.toNonIndexed();
    for (const name of Object.keys(flat.attributes))
      if (name !== "position" && name !== "normal") flat.deleteAttribute(name);
    if (!flat.hasAttribute("normal")) flat.computeVertexNormals();
    flat.applyMatrix4(new Matrix4().multiplyMatrices(into, node.matrixWorld));
    const key = material.color.getHexString();
    const held = byColour.get(key) ?? { colour: material.color.clone(), all: [] };
    held.all.push(flat);
    byColour.set(key, held);
    geometry.dispose();
    material.dispose();
  });
  if (part.role === "printed" || part.role === "made") {
    const all = [...byColour.values()].flatMap((one) => one.all);
    const geometry = mergeGeometries(all);
    const [settled, fresh] = looks.of(part.role === "made" ? "aluminium" : "pla", true);
    const skins = [{ geometry, settled, fresh }];
    return {
      skins,
      edges: new EdgesGeometry(geometry, EDGE_DEGREES),
      shell: null,
      bounds: boundsOf(skins),
    };
  }
  const skins = [...byColour.values()].map(({ colour, all }) => {
    const [settled, fresh] = looks.paint(colour);
    return { geometry: mergeGeometries(all), settled, fresh };
  });
  return { skins, edges: null, shell: shellOf(skins), bounds: boundsOf(skins) };
}

function shellOf(skins: readonly Skin[]): BufferGeometry {
  return mergeGeometries(
    skins
      .filter((one) => one.settled.map === null)
      .map(({ geometry }) => {
        const bare = geometry.clone();
        bare.deleteAttribute("uv");
        return bare;
      }),
  );
}

function fromDrawing(part: GuidePart, looks: Looks): Asset {
  if (part.drawn === null) throw new Error(`the 3D model of ${part.name} is not there`);
  const { name, sizes, resistance } = part.drawn;
  const fastener = part.role === "fastener";
  const skins = skinsOf(draw(name, sizes, resistance), looks, fastener);
  return { skins, edges: null, shell: fastener ? null : shellOf(skins), bounds: boundsOf(skins) };
}

function skinsOf(pieces: readonly Piece[], looks: Looks, whole: boolean): readonly Skin[] {
  return pieces.map(({ geometry, finish, print }) => {
    const [settled, fresh] = print === null ? looks.of(finish, whole) : looks.print(finish, print);
    return { geometry, settled, fresh };
  });
}

function dispose({ skins, edges, shell }: Asset): void {
  edges?.dispose();
  shell?.dispose();
  for (const skin of skins) {
    skin.geometry.dispose();
    skin.settled.map?.dispose();
    skin.settled.dispose();
    skin.fresh.dispose();
  }
}

/** One of the guide's cables, as a soft tube. */
export function strung(cable: GuideCable): Mesh<TubeGeometry, MeshStandardMaterial> {
  const { colour, rough } = FINISHES[WIRES[cable.colour]];
  const path = new CatmullRomCurve3(
    cable.points.map((point) => new Vector3(...point)),
    false,
    "centripetal",
  );
  const mesh = new Mesh(
    new TubeGeometry(path, cable.points.length * 12, cable.width / 2, 8),
    new MeshStandardMaterial({ color: colour, roughness: rough }),
  );
  mesh.castShadow = true;
  return mesh;
}

/** A part ready to place: its meshes in one group, and how to make it stand out. */
export function build(
  asset: Asset,
  edge: LineBasicMaterial,
  round: ShaderMaterial,
): { group: Group; mark: Mark } {
  const group = new Group();
  const meshes = asset.skins.map((skin) => {
    const mesh = new Mesh(skin.geometry, skin.settled);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    group.add(mesh);
    return [mesh, skin] as const;
  });
  if (asset.edges !== null) group.add(new LineSegments(asset.edges, edge));
  const shell = asset.shell === null ? null : new Mesh(asset.shell, round);
  if (shell !== null) {
    shell.visible = false;
    group.add(shell);
  }
  return {
    group,
    mark: (as) => {
      const fresh = as === "new";
      if (shell !== null) shell.visible = as === "moved" || (fresh && asset.edges === null);
      for (const [mesh, skin] of meshes) mesh.material = fresh ? skin.fresh : skin.settled;
    },
  };
}
/** How a part stands out: new in its step, moved into place in it, or not at all. */
export type Mark = (as: "new" | "moved" | "settled") => void;

/** The light every view of a part stands in: a soft room, a key light and a little fill. */
export function lit(renderer: WebGLRenderer, scene: Scene): DirectionalLight {
  renderer.toneMapping = NeutralToneMapping;
  renderer.toneMappingExposure = 1;
  const maker = new PMREMGenerator(renderer);
  scene.environment = maker.fromScene(new RoomEnvironment(), 0.03).texture;
  scene.environmentIntensity = 0.55;
  maker.dispose();
  scene.add(new AmbientLight(0xffffff, 0.35));
  const key = new DirectionalLight(0xffffff, 1.9);
  key.position.set(260, 180, 420);
  scene.add(key, key.target);
  return key;
}

function canDraw(): boolean {
  return document.createElement("canvas").getContext("webgl2") !== null;
}

/** How much of a small picture its subject fills. */
const FILLS = 0.88;

/** Where a camera seeing ``points`` from ``from`` looks, and how far away it just holds them. */
export function framed(
  points: readonly Vector3[],
  from: Vector3,
  degrees: number,
  aspect: number,
): { readonly target: Vector3; readonly far: number } {
  const out = from.clone().normalize();
  const side = new Vector3(0, 0, 1).cross(out).normalize();
  const up = out.clone().cross(side);
  const ends = [side, up, out].map((way) => {
    let [low, high] = [Infinity, -Infinity];
    for (const point of points) {
      const at = point.dot(way);
      low = Math.min(low, at);
      high = Math.max(high, at);
    }
    return (low + high) / 2;
  });
  const [across = 0, tall = 0, deep = 0] = ends;
  const target = new Vector3()
    .addScaledVector(side, across)
    .addScaledVector(up, tall)
    .addScaledVector(out, deep);
  const half = Math.tan((degrees / 2) * RAD) * FILLS;
  let far = 1;
  for (const point of points) {
    const near = point.dot(out) - deep;
    far = Math.max(
      far,
      near + Math.abs(point.dot(side) - across) / (half * aspect),
      near + Math.abs(point.dot(up) - tall) / half,
    );
  }
  return { target, far };
}

/** The finished build with everything in its place, and the corners of the room it takes. */
function whole(
  guide: Guide,
  assets: ReadonlyMap<string, Asset>,
  edge: LineBasicMaterial,
  round: ShaderMaterial,
): {
  readonly group: Group;
  readonly points: readonly Vector3[];
  readonly size: number;
  /** The room each placed part takes, by its id. */
  readonly boxes: ReadonlyMap<string, Box3>;
} {
  const group = new Group();
  const all = new Box3();
  const points: Vector3[] = [];
  const boxes = new Map<string, Box3>();
  for (const one of guide.instances) {
    const asset = assets.get(one.part);
    if (asset === undefined) continue;
    const made = build(asset, edge, round).group;
    const matrix = poseMatrix(one);
    matrix.decompose(made.position, made.quaternion, made.scale);
    group.add(made);
    const box = asset.bounds.clone().applyMatrix4(matrix);
    boxes.set(one.id, box);
    all.union(box);
    const { min, max } = asset.bounds;
    for (const x of [min.x, max.x])
      for (const y of [min.y, max.y])
        for (const z of [min.z, max.z]) points.push(new Vector3(x, y, z).applyMatrix4(matrix));
  }
  for (const cable of guide.cables) group.add(strung(cable));
  return { group, points, size: all.getSize(new Vector3()).length(), boxes };
}

/** The small pictures' own renderer, made when the first one is asked for. */
class Pictures {
  private readonly renderer = new WebGLRenderer({ antialias: true, alpha: true });
  private readonly scene = new Scene();
  private readonly camera = new PerspectiveCamera(24, 1, 1, 5000);
  private readonly edge = new LineBasicMaterial({ color: EDGE, transparent: true, opacity: 0.5 });
  private readonly round = rim();
  private readonly over = new MeshBasicMaterial({
    color: NEW_PART,
    depthTest: false,
    transparent: true,
    toneMapped: false,
  });
  private made: ReturnType<typeof whole> | null = null;

  constructor(
    private readonly guide: Guide,
    private readonly assets: ReadonlyMap<string, Asset>,
  ) {
    lit(this.renderer, this.scene);
    this.camera.up.set(0, 0, 1);
  }

  /** The finished build with its arrows, which lie over it so that none is hidden. */
  build(
    canvas: HTMLCanvasElement,
    { azimuth, elevation, arrows }: Extract<Shown, { kind: "build" }>,
    ground: number,
  ): void {
    this.made ??= whole(this.guide, this.assets, this.edge, this.round);
    const { group, points, size, boxes } = this.made;
    const lines = arrows.map((arrow) => arrowLine(arrow, this.guide.front, boxes));
    const shapes = lines.map((line) => {
      const mesh = new Mesh(arrowShape(line, size * ARROW_THICK), this.over);
      mesh.renderOrder = 1;
      return mesh;
    });
    const flat = Math.cos(elevation * RAD);
    const from = new Vector3(
      flat * Math.cos(azimuth * RAD),
      flat * Math.sin(azimuth * RAD),
      Math.sin(elevation * RAD),
    );
    if (shapes.length > 0) group.add(...shapes);
    this.shoot(canvas, group, [...points, ...lines.flat()], from, ground);
    if (shapes.length > 0) group.remove(...shapes);
    for (const { geometry } of shapes) geometry.dispose();
  }

  /** A part or a supply alone, seen from ``from``. */
  one(canvas: HTMLCanvasElement, asset: Asset, printed: boolean, from: Vec3, ground: number): void {
    const { group } = build(asset, this.edge, this.round);
    const size = asset.bounds.getSize(new Vector3());
    // A flat printed part lies down, as it does on the printer.
    if (printed && size.y < 0.5 * Math.min(size.x, size.z)) group.rotation.x = Math.PI / 2;
    group.updateMatrixWorld(true);
    const points: Vector3[] = [];
    for (const { geometry } of asset.skins) {
      const at = geometry.getAttribute("position");
      for (let i = 0; i < at.count; i++)
        points.push(new Vector3().fromBufferAttribute(at, i).applyMatrix4(group.matrixWorld));
    }
    this.shoot(canvas, group, points, new Vector3(...from), ground);
  }

  /** ``what`` in the light, as large as the picture holds ``points``, seen from ``from``. */
  shoot(
    canvas: HTMLCanvasElement,
    what: Group,
    points: readonly Vector3[],
    from: Vector3,
    ground: number,
  ): void {
    const surface = canvas.getContext("2d");
    if (surface === null || points.length === 0) return;
    const { target, far } = framed(points, from, this.camera.fov, canvas.width / canvas.height);
    this.renderer.setSize(canvas.width, canvas.height, false);
    this.camera.aspect = canvas.width / canvas.height;
    this.camera.position.copy(target).add(from.clone().setLength(far));
    this.camera.near = far / 50;
    this.camera.far = far * 4;
    this.camera.lookAt(target);
    this.camera.updateProjectionMatrix();
    this.scene.add(what);
    this.renderer.render(this.scene, this.camera);
    surface.fillStyle = css(ground);
    surface.fillRect(0, 0, canvas.width, canvas.height);
    surface.drawImage(this.renderer.domElement, 0, 0);
    this.scene.remove(what);
  }

  destroy(): void {
    this.made?.group.traverse((node) => {
      if (!(node instanceof Mesh) || !(node.geometry instanceof TubeGeometry)) return;
      // The cables are this picture's own; every other shape is the shop's.
      const { geometry, material } = node as Mesh<TubeGeometry, MeshStandardMaterial>;
      geometry.dispose();
      material.dispose();
    });
    this.scene.environment?.dispose();
    this.over.dispose();
    this.edge.dispose();
    this.round.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
  }
}

export const openShop: GuideEngine = async (guide: Guide, base: string): Promise<Shop> => {
  if (!canDraw()) throw new Error(NO_WEBGL);
  const looks = new Looks();
  // A part of no recorded size has neither a model nor a drawing, and no place to be shown in.
  const pictured = [...guide.parts.values()].filter((one) => hasPicture(guide, one));
  const assets = new Map(
    await Promise.all(
      pictured.map(async (part): Promise<[string, Asset]> => {
        const sha256 = guide.models.get(part.id);
        if (sha256 === undefined) return [part.id, fromDrawing(part, looks)];
        const answer = await fetch(guideModelRoute(base, sha256), { credentials: "omit" });
        if (!answer.ok) throw new Error(`the 3D model of ${part.name} could not be read`);
        return [part.id, await fromFile(await answer.arrayBuffer(), part, looks)];
      }),
    ),
  );
  const supplies = new Map<Supply, Asset>();
  let pictures: Pictures | null = null;
  const paint = (canvas: HTMLCanvasElement, what: Shown, ground: number): void => {
    pictures ??= new Pictures(guide, assets);
    if (what.kind === "build") {
      pictures.build(canvas, what, ground);
      return;
    }
    if (what.kind === "supply") {
      let asset = supplies.get(what.supply);
      if (asset === undefined) {
        const skins = skinsOf(drawSupply(what.supply), looks, false);
        asset = { skins, edges: null, shell: null, bounds: boundsOf(skins) };
        supplies.set(what.supply, asset);
      }
      pictures.one(canvas, asset, false, SUPPLY_VIEW[what.supply] ?? PART_VIEW, ground);
      return;
    }
    const asset = assets.get(what.part);
    if (asset === undefined) return;
    const part = guide.parts.get(what.part);
    // A maker's model stands as its maker drew it, so a drawing's own view is not for it.
    const drawn = guide.models.has(what.part) ? null : (part?.drawn?.name ?? null);
    pictures.one(canvas, asset, part?.role === "printed", partView(drawn), ground);
  };
  return {
    open: (host, options) => new GuideStage(host, guide, assets, options),
    picture(canvas, what, theme) {
      paint(canvas, what, GROUND[theme]);
    },
    destroy() {
      pictures?.destroy();
      pictures = null;
      for (const asset of [...assets.values(), ...supplies.values()]) dispose(asset);
      supplies.clear();
    },
  };
};
