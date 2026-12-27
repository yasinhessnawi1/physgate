/**
 * A run's build guide, as the server sends it: none, refused with its reasons, or shown.
 *
 * The layout is the server's closed one (``physgate.build.guide.schema``). This reader holds an
 * answer to it field by field: a number is a value with its unit, an id that a step names is one
 * the guide has, and a picture is one the app can draw. Anything else refuses the whole guide,
 * since half a set of building steps is worse than none.
 */
import { requireQuantity, type Quantity } from "../design/quantity";
import { flag, list, object, oneOf, text } from "./check";
import { ShapeError } from "./client";

export type Vec3 = readonly [number, number, number];

/** The pictures the app can draw of a bought part; a test holds the server's list to this one. */
export const DRAWINGS = [
  "arduino_micro",
  "balboa_board",
  "balboa_kit",
  "camera_module_3",
  "capacitor",
  "cartridge_fuse",
  "foam_pad",
  "foam_tape",
  "fuse_clip",
  "fuse_holder",
  "gearmotor_25d",
  "half_breadboard",
  "header_socket",
  "hex_standoff",
  "lever_switch",
  "lipo_2s_xt60",
  "lock_nut",
  "micro_gearmotor",
  "miter_gear_20",
  "mpu6050_board",
  "nut",
  "o_ring",
  "ph_header_3",
  "pigtail_fuse",
  "pin_strip",
  "plain_block",
  "plain_cylinder",
  "push_on_ring",
  "resistor",
  "round_cell",
  "screw_button",
  "screw_set",
  "screw_socket",
  "screw_socket_m2",
  "shaft_collar",
  "shaft_with_flat",
  "sharp_ir_sensor",
  "slide_switch_board",
  "strap",
  "tb6612_carrier",
  "washer",
  "xt60_holes",
  "xt60_socket",
] as const;
export type Drawing = (typeof DRAWINGS)[number];

/** The sizes each picture is drawn to, all given by the guide; one not here has its one size. */
export const DRAWN_SIZES: Readonly<Partial<Record<Drawing, readonly string[]>>> = {
  capacitor: ["length", "radius"],
  cartridge_fuse: ["length", "radius"],
  foam_pad: ["depth", "tall_inside", "tall_outside", "width"],
  foam_tape: ["height", "length", "width"],
  fuse_clip: ["height", "length", "width"],
  fuse_holder: ["length", "radius"],
  header_socket: ["height", "length"],
  hex_standoff: ["across_flats", "bore", "length"],
  lipo_2s_xt60: ["height", "length", "width"],
  lock_nut: ["across_flats", "height"],
  miter_gear_20: ["bore", "hub_length", "hub_radius", "length", "outer_radius"],
  nut: ["across_flats", "height"],
  o_ring: ["ring_radius", "section_radius"],
  pigtail_fuse: ["length", "radius"],
  pin_strip: ["length"],
  plain_block: ["height", "length", "width"],
  plain_cylinder: ["height", "radius"],
  push_on_ring: ["bore", "height", "outer"],
  round_cell: ["length", "radius"],
  screw_button: ["length"],
  screw_set: ["length"],
  screw_socket: ["length"],
  screw_socket_m2: ["length"],
  shaft_collar: ["bore", "height", "outer"],
  shaft_with_flat: ["across_flat", "length", "radius"],
  strap: ["drop", "span", "thick", "width"],
  washer: ["height", "inner", "outer"],
};

/** The tools and supplies the app can draw: pictures only, never a part of the build. */
export const SUPPLIES = [
  "battery_bag",
  "battery_charger",
  "contact_glue",
  "drill_bit",
  "filament",
  "fuses",
  "hex_keys",
  "laptop",
  "metal_sheet",
  "micro_usb_cable",
  "multimeter",
  "multimeter_beep",
  "multimeter_volts",
  "pliers",
  "printer",
  "sensor_cable",
  "solder",
  "soldering_iron",
  "spanner",
  "strap",
  "tape",
  "wire_spools",
] as const;
export type Supply = (typeof SUPPLIES)[number];

export const WIRE_COLOURS = [
  "black_wire",
  "blue_wire",
  "green_wire",
  "grey_wire",
  "orange_wire",
  "purple_wire",
  "red_wire",
  "white_wire",
  "yellow_wire",
] as const;
export type WireColour = (typeof WIRE_COLOURS)[number];

export type Source =
  | { readonly kind: "run"; readonly file: string }
  | { readonly kind: "maker"; readonly title: string; readonly url: string }
  | { readonly kind: "written_after_the_run_by_an_ai" }
  | { readonly kind: "written_after_the_run_by_code" }
  | { readonly kind: "found_after_the_run_by_a_fit_check" }
  | { readonly kind: "found_after_the_run_by_a_simulation" }
  | { readonly kind: "arranged_after_the_run" }
  | {
      readonly kind: "adjusted_after_the_run";
      readonly file: string;
      readonly axis: "x" | "y" | "z";
      /** Which way and how far it was moved along the axis, in millimetres. */
      readonly by: number;
    }
  | {
      /** A place found from the parts it is joined to, which the run does place. */
      readonly kind: "fitted_after_the_run";
      readonly file: string;
      /** How far at most it is from meeting them, in millimetres. */
      readonly residual: number;
    }
  | { readonly kind: "run_log"; readonly line: number };

export interface Sourced {
  readonly source: Source;
}

/** A pose in the run's frame: millimetres with z up; angles in degrees, about x, y and z. */
export interface Pose {
  readonly position: Vec3;
  readonly rotation: Vec3;
}

export interface GuidePart extends Sourced {
  readonly id: string;
  readonly name: string;
  /** ``made`` is cut or bent from metal. */
  readonly role: "printed" | "made" | "bought" | "fastener";
  /** Null where the run does not record how many the build takes. */
  readonly count: number | null;
  readonly drawn: {
    readonly name: Drawing;
    readonly sizes: Readonly<Record<string, number>>;
    /** The maker's document its dimensions were read from, where there is one. */
    readonly datasheet: Source | null;
    /** What a resistor's rings say, in ohm. */
    readonly resistance: number | null;
  } | null;
  readonly maker: (Pose & { readonly title: string; readonly url: string }) | null;
}

export interface GuideInstance extends Pose, Sourced {
  readonly id: string;
  readonly part: string;
  /** How far it goes when the picture is pulled apart; none, the way it came in. */
  readonly apart: Vec3 | null;
  /** What the run leaves open of how it sits. */
  readonly unsure: string | null;
  /** That the run gives it another size than it has: about the drawing alone. */
  readonly sized: string | null;
  /** Why it touches nothing, where it does not. */
  readonly hangs: string | null;
}

export interface GuideCable {
  readonly id: string;
  readonly name: string;
  readonly colour: WireColour;
  readonly width: number;
  readonly points: readonly Vec3[];
  readonly step: string;
  readonly source: Source;
}

export interface GuideMove {
  readonly instances: readonly string[];
  readonly start: Vec3;
}

export interface GuideCamera {
  readonly target: Vec3;
  readonly azimuth: number;
  readonly elevation: number;
  readonly distance: number;
}

/** A safety warning that follows from what the parts are, in the server's own fixed words. */
export type RuleWarnings = readonly string[];

/** Parts the run gave no position: how many, why, and the step they belong to. */
export interface Unplaced extends Sourced {
  readonly part: string;
  /** Null where the run does not record how many there are. */
  readonly count: number | null;
  readonly why: string;
  readonly step: string | null;
}

/** How the run ended. A guide of the first version does not say. */
export interface RunEnd {
  readonly state: "finished" | "finished_with_open_points" | "unfinished";
  readonly commit: string;
  readonly modules: readonly {
    readonly module: string;
    readonly merged: boolean;
    readonly shows: string | null;
  }[];
  readonly why: readonly string[];
}

/** Lines of the design's own notes on a step that the guide does not show. */
export interface UnshownNote extends Sourced {
  readonly first: number;
  readonly last: number;
}

export interface AssemblyStep extends Sourced {
  readonly id: string;
  readonly title: string;
  /** What to see to before the first of it. */
  readonly before: readonly string[];
  /** One thing to do in each, in order. */
  readonly text: readonly string[];
  /** What to know beside it, and nothing to do. */
  readonly remarks: readonly string[];
  /** What makes the work easier; null in a guide of an earlier wording and where none fits. */
  readonly tip: (Sourced & { readonly text: string }) | null;
  readonly unshown: readonly UnshownNote[];
  readonly tools: readonly string[];
  readonly rightWhen: string;
  readonly warning: string | null;
  readonly ruleWarnings: RuleWarnings;
  readonly link: "wire" | "program" | "test" | null;
  readonly arrivals: readonly GuideMove[];
  readonly moves: readonly GuideMove[];
  readonly aside: readonly string[];
  /** The placed parts of this step with no straight way in past those that are there. */
  readonly blocked: readonly string[];
  readonly camera: GuideCamera;
  /** The step says stop, not yet or ask: nothing of it is done, so nothing ticks it off. */
  readonly stops: boolean;
}

export interface GuideWire {
  readonly start: string;
  readonly end: string;
  readonly colour: WireColour;
}

export interface WiringStep extends Sourced {
  readonly id: string;
  readonly title: string;
  readonly left: string;
  readonly right: string;
  readonly leftPart: string | null;
  readonly rightPart: string | null;
  readonly wires: readonly GuideWire[];
  readonly text: string | null;
  readonly stops: boolean;
  readonly warning: string | null;
}

/** A file the guide offers, by the sha256 it is asked for. */
export interface GuideFile {
  readonly file: string;
  readonly sha256: string;
  readonly size: Quantity;
  readonly what: string;
}

/** Which way the build goes, and the placed part at its front. Left follows from it, up being z. */
export const FORWARDS = ["+x", "-x", "+y", "-y"] as const;
export interface Front {
  readonly forward: (typeof FORWARDS)[number];
  readonly at: string;
}

/** An arrow says what it means; which way it is drawn follows from the guide's front. */
export const WAYS_TO_GO = [
  "tilt_forward",
  "drive_forward",
  "drive_back",
  "turn_left",
  "turn_right",
] as const;
export type Arrow =
  | { readonly kind: (typeof WAYS_TO_GO)[number] }
  | { readonly kind: "wheel_forward"; readonly wheel: string; readonly side: "left" | "right" }
  | { readonly kind: "points_at"; readonly at: string };

/** One small picture: a part, a tool or supply, or the finished build with arrows over it. */
export type Shown =
  | { readonly kind: "part"; readonly part: string }
  | { readonly kind: "supply"; readonly supply: Supply }
  | {
      readonly kind: "build";
      readonly azimuth: number;
      readonly elevation: number;
      readonly arrows: readonly Arrow[];
    };

export interface DoStep extends Sourced {
  readonly id: string;
  readonly title: string;
  readonly text: string;
  /** What the text ends in, one on each line; a guide of the older wording has none. */
  readonly items: readonly string[];
  readonly rightWhen: string | null;
  readonly warning: string | null;
  readonly key: string | null;
  readonly stops: boolean;
  readonly file: GuideFile | null;
  readonly shows: readonly Shown[];
}

export interface DoList {
  readonly id: string;
  readonly title: string;
  readonly intro: string | null;
  readonly warning: string | null;
  readonly ruleWarnings: RuleWarnings;
  readonly steps: readonly DoStep[];
}

export interface ShoppingItem extends Sourced {
  readonly id: string;
  readonly group: string;
  readonly name: string;
  readonly why: string;
  readonly note: string | null;
  readonly price: Quantity | null;
  readonly priceEach: boolean;
  readonly shops: readonly { readonly name: string; readonly url: string | null }[];
  readonly lab: boolean;
  readonly gives: readonly string[];
  /** How many the build takes of each of those, in their order; null where nobody counted it. */
  readonly counts: readonly (number | null)[];
  /** The tools and supplies in it, which are no parts of the build. */
  readonly supplies: readonly Supply[];
  readonly ruleWarnings: RuleWarnings;
}

export interface PrintItem extends Sourced {
  readonly part: string;
  readonly count: number;
  readonly text: string;
  readonly file: GuideFile;
}

/** One part cut or bent from metal, and the file it is made to. */
export interface MakeItem extends PrintItem {
  readonly material: string | null;
  readonly ruleWarnings: RuleWarnings;
}

export interface GuideNote extends Sourced {
  readonly title: string;
  readonly text: string;
}

export interface Trouble extends Sourced {
  readonly see: string;
  readonly reason: string;
  readonly fix: string;
}

/** The sections an AI words. */
export const GUIDE_SECTIONS = ["assembly", "wiring", "texts"] as const;
export type GuideSection = (typeof GUIDE_SECTIONS)[number];

export interface Guide {
  readonly sha256: string;
  readonly title: string;
  readonly summary: string;
  readonly run: RunEnd | null;
  /** The sections nothing the AI wrote passed the checks for, and why. */
  readonly missing: ReadonlyMap<GuideSection, readonly string[]>;
  /** What the run's own records leave open in the design. */
  readonly openPoints: readonly GuideNote[];
  /** What a separate check or a simulation found after the run, each with the step it is about where known. */
  readonly foundAfter: readonly (GuideNote & { readonly step: string | null })[];
  readonly ruleWarnings: RuleWarnings;
  readonly facts: readonly (Sourced & { readonly label: string; readonly value: Quantity })[];
  readonly notes: readonly GuideNote[];
  readonly changes: readonly GuideNote[];
  readonly parts: ReadonlyMap<string, GuidePart>;
  readonly instances: readonly GuideInstance[];
  readonly unplaced: readonly Unplaced[];
  /** None where the build has no front, and then no arrow that needs one. */
  readonly front: Front | null;
  readonly cables: readonly GuideCable[];
  readonly assembly: readonly AssemblyStep[];
  readonly shoppingNote: string | null;
  readonly shopping: readonly ShoppingItem[];
  readonly printSettings: readonly (Sourced & {
    readonly name: string;
    readonly value: Quantity | string;
  })[];
  readonly printNote: string | null;
  readonly prints: readonly PrintItem[];
  readonly makingNote: string | null;
  readonly making: readonly MakeItem[];
  /** The parts that take power and that the design's own wiring list leaves out. */
  readonly unwired: readonly string[];
  readonly wiringNote: string | null;
  readonly wiringWarning: string | null;
  readonly wiringRuleWarnings: RuleWarnings;
  readonly rails: readonly { readonly name: string; readonly colour: WireColour }[];
  readonly wiring: readonly WiringStep[];
  /** The look at every part before the first joint; none in a guide that was written without. */
  readonly wiringFirst: DoList | null;
  readonly wiringChecks: DoList | null;
  readonly program: readonly DoList[];
  readonly tests: readonly DoList[];
  readonly troubles: readonly Trouble[];
  /** The model file of each part that has one, by its sha256. */
  readonly models: ReadonlyMap<string, string>;
}

/** Whether a part is shown as a plain shape of its size, because nobody drew it. */
export function isPlain({ models }: Pick<Guide, "models">, part: GuidePart): boolean {
  return (
    !models.has(part.id) &&
    (part.drawn?.name === "plain_block" || part.drawn?.name === "plain_cylinder")
  );
}

/** Whether there is anything to show of a part: its model, or the app's drawing of it. */
export function hasPicture({ models }: Pick<Guide, "models">, part: GuidePart): boolean {
  return part.drawn !== null || models.has(part.id);
}

/** How the writing of the guide stands, by the writer's own record. */
export interface GuideProgress {
  readonly state: "writing" | "ready" | "failed" | "waiting";
  readonly stage: (typeof GUIDE_STAGES)[number] | null;
  /** When it was started, in UTC. */
  readonly started: string;
  /** How long the writer has, in seconds. */
  readonly limit: number;
  readonly commit: string | null;
  readonly failed: readonly {
    readonly section: GuideSection | "guide";
    readonly why: readonly string[];
  }[];
  /** Whether the guide that is there is the one from before, and not of this writing. */
  readonly kept: boolean;
  /** When the usage limit ends, as the limit's own message says it. */
  readonly resets: string | null;
}
export const GUIDE_STAGES = [
  "reading",
  "places",
  "assembly",
  "wiring",
  "texts",
  "checking",
] as const;

export type GuideAnswer = { readonly progress: GuideProgress | null } & (
  | { readonly state: "none" }
  | { readonly state: "refused"; readonly reasons: readonly string[] }
  | { readonly state: "shown"; readonly guide: Guide }
);

export function buildGuideRoute(base: string): string {
  return `${base}/build-guide`;
}

export function guideModelRoute(base: string, sha256: string): string {
  return `${buildGuideRoute(base)}/shapes/${sha256}`;
}

export function guideFileRoute(base: string, sha256: string): string {
  return `${buildGuideRoute(base)}/files/${sha256}`;
}

const SHA256 = /^[0-9a-f]{64}$/;
/** The versions of the layout this page reads: the server sends both in one form. */
const SCHEMAS: readonly unknown[] = [1, 2];

type Json = Record<string, unknown>;

function quantity(value: unknown, what: string, unit?: string): Quantity {
  let found: Quantity;
  try {
    found = requireQuantity(value);
  } catch {
    throw new ShapeError(what);
  }
  if (unit !== undefined && found.unit !== unit) throw new ShapeError(`${what} in ${unit}`);
  return found;
}

function measure(value: unknown, unit: string, what: string): number {
  const found = quantity(value, what, unit).value;
  if (typeof found !== "number") throw new ShapeError(what);
  return found;
}

function triple(value: unknown, unit: string, what: string): Vec3 {
  const held = object(value, what);
  const [x, y, z, ...rest] = list(held.value, what);
  if (held.unit !== unit || rest.length > 0) throw new ShapeError(`${what} in ${unit}`);
  if (![x, y, z].every((v) => typeof v === "number" && Number.isFinite(v)))
    throw new ShapeError(what);
  return [Number(x), Number(y), Number(z)];
}

const maybe = (value: unknown, what: string): string | null =>
  value === null || value === undefined ? null : text(value, what);

function address(value: unknown, what: string): string {
  const found = text(value, what);
  if (!found.startsWith("https://")) throw new ShapeError(`${what} (https)`);
  return found;
}

function source(value: unknown): Source {
  const held = object(value, "where an entry comes from");
  const kind = oneOf(
    held.kind,
    [
      "run",
      "maker",
      "written_after_the_run_by_an_ai",
      "written_after_the_run_by_code",
      "found_after_the_run_by_a_fit_check",
      "found_after_the_run_by_a_simulation",
      "arranged_after_the_run",
      "adjusted_after_the_run",
      "fitted_after_the_run",
      "run_log",
    ] as const,
    "where an entry comes from",
  );
  if (kind === "run") return { kind, file: text(held.file, "a file of the run") };
  if (kind === "maker")
    return {
      kind,
      title: text(held.title, "a page's title"),
      url: address(held.url, "a page's address"),
    };
  if (kind === "adjusted_after_the_run")
    return {
      kind,
      file: text(held.file, "a file of the run"),
      axis: oneOf(held.axis, ["x", "y", "z"] as const, "the axis a part was moved along"),
      by: measure(held.by, "mm", "how far a part was moved"),
    };
  if (kind === "fitted_after_the_run")
    return {
      kind,
      file: text(held.file, "a file of the run"),
      residual: measure(held.residual, "mm", "how far a part is from what it is fitted to"),
    };
  if (kind === "run_log") return { kind, line: measure(held.line, "line", "a line of the log") };
  return { kind };
}

function ruled(raw: unknown): RuleWarnings {
  return list(raw, "the safety warnings").map((one) =>
    text(object(one, "a safety warning").text, "a safety warning"),
  );
}

function runEnd(raw: unknown): RunEnd {
  const held = object(raw, "how the run ended");
  return {
    state: oneOf(
      held.state,
      ["finished", "finished_with_open_points", "unfinished"] as const,
      "how the run ended",
    ),
    commit: text(held.commit, "the run's commit"),
    modules: list(held.modules, "the run's modules").map((rawModule) => {
      const one = object(rawModule, "a module of the run");
      return {
        module: text(one.module, "a module's name"),
        merged: flag(one.merged, "whether a module was merged"),
        shows: maybe(one.shows, "what the log shows of a module"),
      };
    }),
    why: list(held.why, "why the run did not finish").map((v) => text(v, "why it did not finish")),
  };
}

function pose(held: Json, what: string): Pose {
  return {
    position: triple(held.position, "mm", `${what}'s position`),
    rotation: triple(held.rotation, "deg", `${what}'s rotation`),
  };
}

/** The sizes of a picture: every one it is drawn to, no other, and each more than none. */
function sizesOf(name: Drawing, raw: unknown): Readonly<Record<string, number>> {
  const held = object(raw, "a picture's sizes");
  const wanted = DRAWN_SIZES[name] ?? [];
  if (Object.keys(held).length !== wanted.length || !wanted.every((one) => one in held))
    throw new ShapeError(`the sizes the picture ${name} is drawn to`);
  return Object.fromEntries(
    wanted.map((one) => {
      const size = measure(held[one], "mm", "a picture's size");
      if (size <= 0) throw new ShapeError("a picture's size, more than none");
      return [one, size];
    }),
  );
}

function pictureOf(raw: unknown): GuidePart["drawn"] {
  if (raw === null) return null;
  const held = object(raw, "a part's picture");
  const name = oneOf(held.name, DRAWINGS, "a picture the app can draw");
  const datasheet = held.datasheet === null ? null : source(held.datasheet);
  if (datasheet !== null && datasheet.kind !== "maker") throw new ShapeError("a maker's datasheet");
  const resistance =
    held.resistance === null ? null : measure(held.resistance, "ohm", "a resistor's value");
  if ((resistance !== null) !== (name === "resistor") || (resistance ?? 1) < 1)
    throw new ShapeError("a resistor's value, for a resistor alone");
  return { name, sizes: sizesOf(name, held.sizes), datasheet, resistance };
}

function once(names: readonly string[]): readonly string[] {
  if (new Set(names).size !== names.length) throw new ShapeError("a part once in a line");
  return names;
}

function frontOf(raw: unknown): Front {
  const held = object(raw, "the build's front");
  return {
    forward: oneOf(held.forward, FORWARDS, "which way is forward"),
    at: text(held.at, "what lies at the front"),
  };
}

function arrow(raw: unknown): Arrow {
  const held = object(raw, "an arrow");
  const kind = oneOf(held.kind, [...WAYS_TO_GO, "wheel_forward", "points_at"] as const, "an arrow");
  if (kind === "points_at") return { kind, at: text(held.at, "what an arrow points at") };
  if (kind !== "wheel_forward") return { kind };
  const side = oneOf(held.side, ["left", "right"] as const, "a wheel's side");
  return { kind, wheel: text(held.wheel, "an arrow's wheel"), side };
}

function shownIn(raw: unknown): Shown {
  const held = object(raw, "a step's picture");
  switch (oneOf(held.kind, ["part", "supply", "build"] as const, "a kind of picture")) {
    case "part":
      return { kind: "part", part: text(held.part, "a picture's part") };
    case "supply":
      return { kind: "supply", supply: oneOf(held.supply, SUPPLIES, "a tool or a supply") };
    case "build": {
      const elevation = measure(held.elevation, "deg", "a picture's elevation");
      if (elevation <= 0 || elevation >= 90)
        throw new ShapeError("a picture's elevation, above the ground and not straight down");
      return {
        kind: "build",
        azimuth: measure(held.azimuth, "deg", "a picture's azimuth"),
        elevation,
        arrows: list(held.arrows, "a picture's arrows").map(arrow),
      };
    }
  }
}

function part(raw: unknown): GuidePart {
  const held = object(raw, "a part");
  const maker = held.maker === null ? null : object(held.maker, "a maker's model");
  const page = maker === null ? null : source(maker.source);
  if (page !== null && page.kind !== "maker") throw new ShapeError("a maker's page");
  return {
    id: text(held.id, "a part's id"),
    name: text(held.name, "a part's name"),
    role: oneOf(held.role, ["printed", "made", "bought", "fastener"] as const, "a part's role"),
    count: held.count === null ? null : measure(held.count, "piece", "a part's count"),
    drawn: pictureOf(held.drawn),
    maker:
      maker === null || page === null
        ? null
        : { ...pose(maker, "a maker's model"), title: page.title, url: page.url },
    source: source(held.source),
  };
}

function move(raw: unknown): GuideMove {
  const held = object(raw, "a move");
  return {
    instances: list(held.instances, "a move's parts").map((v) => text(v, "a placed part")),
    start: triple(held.start, "mm", "where a move starts"),
  };
}

function tipOf(raw: unknown): AssemblyStep["tip"] {
  if (raw === null || raw === undefined) return null;
  const held = object(raw, "a step's tip");
  return { text: text(held.text, "a step's tip"), source: source(held.source) };
}

function assembly(raw: unknown): AssemblyStep {
  const held = object(raw, "an assembly step");
  const camera = object(held.camera, "a step's camera");
  return {
    id: text(held.id, "a step's id"),
    title: text(held.title, "a step's title"),
    before: list(held.before, "what comes before a step").map((v) =>
      text(v, "what comes before a step"),
    ),
    text: list(held.text, "a step's text").map((v) => text(v, "a step's text")),
    remarks: list(held.remarks, "a step's remarks").map((v) => text(v, "a step's remark")),
    tip: tipOf(held.tip),
    unshown: list(held.unshown, "a step's notes that are not shown").map((raw_) => {
      const note = object(raw_, "a note that is not shown");
      return {
        source: source(note.source),
        first: measure(note.first, "line", "a note's first line"),
        last: measure(note.last, "line", "a note's last line"),
      };
    }),
    tools: list(held.tools, "a step's tools").map((v) => text(v, "a tool")),
    rightWhen: text(held.right_when, "when a step is right"),
    warning: maybe(held.warning, "a step's warning"),
    ruleWarnings: ruled(held.rule_warnings),
    link:
      held.link === null
        ? null
        : oneOf(held.link, ["wire", "program", "test"] as const, "a step's link"),
    arrivals: list(held.arrivals, "a step's arrivals").map(move),
    moves: list(held.moves, "a step's moves").map(move),
    aside: list(held.aside, "the parts laid aside").map((v) => text(v, "a placed part")),
    stops: flag(held.stops, "whether a step stops"),
    blocked: list(held.blocked, "the parts with no way in").map((v) => text(v, "a placed part")),
    camera: {
      target: triple(camera.target, "mm", "a camera's target"),
      azimuth: measure(camera.azimuth, "deg", "a camera's azimuth"),
      elevation: measure(camera.elevation, "deg", "a camera's elevation"),
      distance: measure(camera.distance, "mm", "a camera's distance"),
    },
    source: source(held.source),
  };
}

function wiring(raw: unknown): WiringStep {
  const held = object(raw, "a wiring step");
  return {
    id: text(held.id, "a wiring step's id"),
    title: text(held.title, "a wiring step's title"),
    left: text(held.left, "a wiring step's left side"),
    right: text(held.right, "a wiring step's right side"),
    leftPart: maybe(held.left_part, "a wiring step's part"),
    rightPart: maybe(held.right_part, "a wiring step's part"),
    wires: list(held.wires, "a wiring step's wires").map((one) => {
      const wire = object(one, "a wire");
      return {
        start: text(wire.start, "a wire's start"),
        end: text(wire.end, "a wire's end"),
        colour: oneOf(wire.colour, WIRE_COLOURS, "a wire's colour"),
      };
    }),
    text: maybe(held.text, "a wiring step's text"),
    stops: flag(held.stops, "whether a wiring step stops"),
    warning: maybe(held.warning, "a wiring step's warning"),
    source: source(held.source),
  };
}

function note(raw: unknown): GuideNote {
  const held = object(raw, "a note");
  return {
    title: text(held.title, "a note's title"),
    text: text(held.text, "a note's text"),
    source: source(held.source),
  };
}

function guideOf(answer: Json): Guide {
  const held = object(answer.guide, "a build guide");
  if (held.kind !== "build_guide" || !SCHEMAS.includes(held.schema))
    throw new ShapeError("a build guide of the version this page reads");
  const files = new Map(
    list(held.files, "the guide's files").map((raw): [string, GuideFile] => {
      const one = object(raw, "a file of the guide");
      const file = text(one.file, "a file's name");
      const sha256 = text(one.sha256, "a file's sha256");
      if (!SHA256.test(sha256)) throw new ShapeError("a file's sha256");
      return [
        file,
        {
          file,
          sha256,
          size: quantity(one.size, "a file's size", "byte"),
          what: text(one.what, "what a file is"),
        },
      ];
    }),
  );
  const fileOf = (value: unknown): GuideFile => {
    const found = files.get(text(value, "a file's name"));
    if (found === undefined) throw new ShapeError("a file the guide lists");
    return found;
  };
  const doList = (raw: unknown): DoList => {
    const one = object(raw, "a list of things to do");
    return {
      id: text(one.id, "a list's id"),
      title: text(one.title, "a list's title"),
      intro: maybe(one.intro, "a list's intro"),
      warning: maybe(one.warning, "a list's warning"),
      ruleWarnings: ruled(one.rule_warnings),
      steps: list(one.steps, "a list's steps").map((rawStep) => {
        const step = object(rawStep, "a thing to do");
        return {
          id: text(step.id, "a step's id"),
          title: text(step.title, "a step's title"),
          text: text(step.text, "a step's text"),
          items:
            step.items === undefined
              ? []
              : list(step.items, "a step's list").map((one) =>
                  text(one, "a line of a step's list"),
                ),
          rightWhen: maybe(step.right_when, "when a step is right"),
          warning: maybe(step.warning, "a step's warning"),
          key: maybe(step.key, "what is typed"),
          stops: flag(step.stops, "whether a step stops"),
          file: step.file === null ? null : fileOf(step.file),
          shows: list(step.shows, "a step's pictures").map((rawShown) => {
            const shown = shownIn(rawShown);
            if (shown.kind === "part" && !parts.has(shown.part))
              throw new ShapeError("a picture of a part the guide has");
            if (shown.kind === "build") shown.arrows.forEach(meant);
            return shown;
          }),
          source: source(step.source),
        };
      }),
    };
  };
  const parts = new Map(
    list(held.parts, "the guide's parts").map((raw): [string, GuidePart] => {
      const one = part(raw);
      return [one.id, one];
    }),
  );
  const instances = list(held.instances, "the placed parts").map((raw): GuideInstance => {
    const one = object(raw, "a placed part");
    const of = text(one.part, "a placed part's kind");
    if (!parts.has(of)) throw new ShapeError("a placed part of a kind the guide has");
    return {
      id: text(one.id, "a placed part's id"),
      part: of,
      ...pose(one, "a placed part"),
      apart: one.apart === null ? null : triple(one.apart, "mm", "a pulled-apart part"),
      unsure: maybe(one.unsure, "what is open of how a part sits"),
      sized: maybe(one.sized, "the size the run gives a part"),
      hangs: maybe(one.hangs, "why a part touches nothing"),
      source: source(one.source),
    };
  });
  const placed = new Set(instances.map((one) => one.id));
  const front = held.front === null ? null : frontOf(held.front);
  if (front !== null && !placed.has(front.at)) throw new ShapeError("a front the guide has");
  const meant = (one: Arrow): void => {
    if (one.kind !== "points_at" && front === null)
      throw new ShapeError("an arrow with a direction, on a build with a front");
    const at = one.kind === "points_at" ? one.at : one.kind === "wheel_forward" ? one.wheel : null;
    if (at !== null && !placed.has(at)) throw new ShapeError("an arrow at a part the guide has");
  };
  const steps = list(held.assembly, "the assembly steps").map(assembly);
  for (const step of steps)
    for (const one of [...step.arrivals, ...step.moves])
      if (!one.instances.every((id) => placed.has(id)))
        throw new ShapeError("a step whose parts the guide has");
  if (!steps.every((step) => step.blocked.every((id) => placed.has(id))))
    throw new ShapeError("a part with no way in the guide has");
  const stepIds = new Set(steps.map((step) => step.id));
  const models = object(answer.models, "the guide's models");
  return {
    sha256: text(answer.sha256, "the guide's sha256"),
    title: text(held.title, "the guide's title"),
    summary: text(held.summary, "the guide's summary"),
    run: held.run === null ? null : runEnd(held.run),
    missing: new Map(
      list(held.missing, "the sections that are missing").map((raw) => {
        const one = object(raw, "a section that is missing");
        return [
          oneOf(one.section, GUIDE_SECTIONS, "a section that is missing"),
          list(one.why, "why a section is missing").map((v) => text(v, "why it is missing")),
        ];
      }),
    ),
    openPoints: list(held.open_points, "the design's open points").map(note),
    foundAfter: list(held.found_after, "what was found after the run").map((raw) => {
      const step = maybe(object(raw, "what was found after the run").step, "the step it is about");
      if (step !== null && !stepIds.has(step))
        throw new ShapeError("the step of what was found after the run in the guide's steps");
      return { ...note(raw), step };
    }),
    ruleWarnings: ruled(held.rule_warnings),
    facts: list(held.facts, "the guide's facts").map((raw) => {
      const one = object(raw, "a fact");
      return {
        label: text(one.label, "a fact's label"),
        value: quantity(one.value, "a fact"),
        source: source(one.source),
      };
    }),
    notes: list(held.notes, "the guide's notes").map(note),
    changes: list(held.changes, "the guide's changes").map(note),
    parts,
    instances,
    unplaced: list(held.unplaced, "the parts with no position").map((raw) => {
      const one = object(raw, "a part with no position");
      const of = text(one.part, "a part with no position");
      const step = maybe(one.step, "a part's step");
      if (!parts.has(of) || (step !== null && !stepIds.has(step)))
        throw new ShapeError("a part with no position, and a step, the guide has");
      return {
        part: of,
        count: one.count === null ? null : measure(one.count, "piece", "how many have no position"),
        why: text(one.why, "why a part has no position"),
        step,
        source: source(one.source),
      };
    }),
    front,
    cables: list(held.cables, "the guide's cables").map((raw) => {
      const one = object(raw, "a cable");
      return {
        id: text(one.id, "a cable's id"),
        name: text(one.name, "a cable's name"),
        colour: oneOf(one.colour, WIRE_COLOURS, "a cable's colour"),
        width: measure(one.width, "mm", "a cable's width"),
        points: list(one.points, "a cable's points").map((p) => triple(p, "mm", "a point")),
        step: text(one.step, "a cable's step"),
        source: source(one.source),
      };
    }),
    assembly: steps,
    shoppingNote: maybe(held.shopping_note, "the shopping note"),
    shopping: list(held.shopping, "the shopping list").map((raw) => {
      const one = object(raw, "a shopping line");
      return {
        id: text(one.id, "a shopping line's id"),
        group: text(one.group, "a shopping line's group"),
        name: text(one.name, "a shopping line's name"),
        why: text(one.why, "why a thing is bought"),
        note: maybe(one.note, "a shopping line's note"),
        price: one.price === null ? null : quantity(one.price, "a price"),
        priceEach: flag(one.price_each, "whether a price is for each"),
        shops: list(one.shops, "the shops").map((rawShop) => {
          const shop = object(rawShop, "a shop");
          return {
            name: text(shop.name, "a shop's name"),
            url: shop.url === null ? null : address(shop.url, "a shop's address"),
          };
        }),
        lab: flag(one.lab, "whether a lab may have it"),
        gives: once(
          list(one.gives, "what a line gives").map((given) =>
            text(object(given, "what a line gives").part, "a part"),
          ),
        ),
        counts: list(one.gives, "what a line gives").map((given) => {
          const { count } = object(given, "what a line gives");
          return count === null ? null : measure(count, "piece", "how many a line gives");
        }),
        supplies: list(one.supplies, "a line's tools and supplies").map((v) =>
          oneOf(v, SUPPLIES, "a tool or a supply"),
        ),
        ruleWarnings: ruled(one.rule_warnings),
        source: source(one.source),
      };
    }),
    printSettings: list(held.print_settings, "the print settings").map((raw) => {
      const one = object(raw, "a print setting");
      return {
        name: text(one.name, "a setting's name"),
        value: typeof one.value === "string" ? one.value : quantity(one.value, "a setting"),
        source: source(one.source),
      };
    }),
    printNote: maybe(held.print_note, "the print note"),
    prints: list(held.prints, "the print list").map((raw) => {
      const one = object(raw, "a printed part's line");
      const of = text(one.part, "a printed part");
      if (!parts.has(of)) throw new ShapeError("a printed part the guide has");
      return {
        part: of,
        count: measure(one.count, "piece", "how many are printed"),
        text: text(one.text, "how a part is printed"),
        file: fileOf(one.file),
        source: source(one.source),
      };
    }),
    makingNote: maybe(held.making_note, "the making note"),
    making: list(held.making, "the making list").map((raw) => {
      const one = object(raw, "a made part's line");
      const of = text(one.part, "a made part");
      if (!parts.has(of)) throw new ShapeError("a made part the guide has");
      return {
        part: of,
        count: measure(one.count, "piece", "how many are made"),
        material: maybe(one.material, "a made part's material"),
        text: text(one.text, "how a part is made"),
        file: fileOf(one.file),
        ruleWarnings: ruled(one.rule_warnings),
        source: source(one.source),
      };
    }),
    unwired: list(held.unwired, "the parts without wiring").map((v) => {
      const of = text(v, "a part without wiring");
      if (!parts.has(of)) throw new ShapeError("a part without wiring the guide has");
      return of;
    }),
    wiringNote: maybe(held.wiring_note, "the wiring note"),
    wiringWarning: maybe(held.wiring_warning, "the wiring warning"),
    wiringRuleWarnings: ruled(held.wiring_rule_warnings),
    rails: list(held.rails, "the shared lines").map((raw) => {
      const one = object(raw, "a shared line");
      return {
        name: text(one.name, "a shared line's name"),
        colour: oneOf(one.colour, WIRE_COLOURS, "a shared line's colour"),
      };
    }),
    wiring: list(held.wiring, "the wiring steps").map(wiring),
    wiringFirst: held.wiring_first === null ? null : doList(held.wiring_first),
    wiringChecks: held.wiring_checks === null ? null : doList(held.wiring_checks),
    program: list(held.program, "the program steps").map(doList),
    tests: list(held.tests, "the tests").map(doList),
    troubles: list(held.troubles, "the troubles").map((raw) => {
      const one = object(raw, "a trouble");
      return {
        see: text(one.see, "what is seen"),
        reason: text(one.reason, "a likely reason"),
        fix: text(one.fix, "what to do"),
        source: source(one.source),
      };
    }),
    models: new Map(
      Object.entries(models).map(([id, raw]) => {
        const sha256 = text(object(raw, "a part's model").sha256, "a model's sha256");
        if (!SHA256.test(sha256)) throw new ShapeError("a model's sha256");
        return [id, sha256];
      }),
    ),
  };
}

function progressOf(raw: unknown): GuideProgress | null {
  if (raw === null) return null;
  const held = object(raw, "how the writing stands");
  return {
    state: oneOf(
      held.state,
      ["writing", "ready", "failed", "waiting"] as const,
      "how the writing stands",
    ),
    stage: held.stage === null ? null : oneOf(held.stage, GUIDE_STAGES, "a stage of the writing"),
    started: text(held.started, "when the writing started"),
    limit: measure(held.limit, "s", "how long the writing may take"),
    commit: maybe(held.commit, "the commit a guide is written from"),
    failed: list(held.failed, "what failed").map((rawFailed) => {
      const one = object(rawFailed, "a section that failed");
      return {
        section: oneOf(one.section, [...GUIDE_SECTIONS, "guide"] as const, "a section"),
        why: list(one.why, "why it failed").map((v) => text(v, "why it failed")),
      };
    }),
    kept: flag(held.kept, "whether the guide from before was kept"),
    resets: maybe(held.resets, "when the usage limit ends"),
  };
}

export function guideAnswer(value: unknown): GuideAnswer {
  const answer = object(value, "a build guide's answer");
  const progress = progressOf(answer.progress);
  const state = oneOf(answer.state, ["none", "refused", "shown"] as const, "a build guide's state");
  if (state === "none") return { state, progress };
  if (state === "refused")
    return {
      state,
      progress,
      reasons: list(answer.reasons, "why a guide is refused").map((v) => text(v, "a reason")),
    };
  return { state, progress, guide: guideOf(answer) };
}
