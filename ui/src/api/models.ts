/**
 * 3D views, as the server sends them: a run's parts' models and the kit's own model.
 *
 * A run's model is a GLB file the converter made beside a STEP file of the run's drawings, with a
 * record that names its bytes; the server serves it only as those bytes, made from the STEP file
 * that lies beside it now. The listing says, model by model, whether it is served or why not.
 * The kit's model is the one GLB file the server was started with, or none (a 404).
 *
 * **The guard checks only what the screen draws**: the part, the file, its size, its triangles,
 * the deflection it was tessellated within, and its parts with their colours. A malformed line of
 * the listing is refused alone; the other models are still listed.
 */
import { requireQuantity, type Quantity } from "../design/quantity";
import { count, list, object, optionalText, text } from "./check";
import { ShapeError } from "./client";

/** A part's name as the drawings name it; the server's own rule. */
const PART_PATTERN = /^[a-z0-9][a-z0-9_-]{0,63}$/;
/** A GLB file's name, as a record names it: a plain name ending ``.glb``. */
const GLB_PATTERN = /^[A-Za-z0-9_][A-Za-z0-9._-]{0,251}\.glb$/;
/** A colour as the record writes it. */
const COLOUR_PATTERN = /^#[0-9a-f]{6}$/;

/** The run's models, one line per record. */
export function modelsRoute(base: string): string {
  return `${base}/models`;
}

/** One model's bytes: only ever handed to the 3D view. */
export function modelFileRoute(base: string, part: string, file: string): string {
  return `${modelsRoute(base)}/${encodeURIComponent(part)}/${encodeURIComponent(file)}`;
}

/** The kit's model's record, and its bytes. */
export const KIT_ROUTE = "/api/kit-model";

/** One part a model holds, by the name its STEP file gives it. */
export interface ModelPart {
  readonly name: string;
  /** Its faces' colours, as ``#rrggbb``, most painted first; none when the file gives none. */
  readonly colours: readonly string[];
  readonly instances: number;
}

/** What the screen draws of a model's record. */
export interface ModelFacts {
  readonly glbFile: string;
  readonly glbSize: Quantity;
  readonly stepFile: string;
  readonly triangles: number;
  readonly linearDeflection: Quantity;
  readonly parts: readonly ModelPart[];
  readonly moreParts: number;
  /** Where a model that is no run's was published, when the record says. */
  readonly source: { readonly title: string; readonly url: string } | null;
}

export interface ServedModel {
  readonly kind: "served";
  readonly part: string;
  readonly facts: ModelFacts;
}

export interface RefusedModel {
  readonly kind: "refused";
  readonly part: string;
  readonly reason: string;
  readonly facts: ModelFacts | null;
}

export interface UnreadModel {
  readonly kind: "unread";
  readonly error: string;
}

export type ModelRow = ServedModel | RefusedModel | UnreadModel;

function nonEmpty(value: unknown, what: string): string {
  const found = text(value, what);
  if (found.trim() === "") throw new ShapeError(what);
  return found;
}

function quantityIn(value: unknown, unit: string, what: string): Quantity {
  let found: Quantity;
  try {
    found = requireQuantity(value);
  } catch {
    throw new ShapeError(what);
  }
  if (found.unit !== unit || typeof found.value !== "number") throw new ShapeError(what);
  return found;
}

function part(raw: unknown): ModelPart {
  const line = object(raw, "a part of a model");
  const colours = list(line.colours, "a part's colours").map((c) => {
    const colour = text(c, "a part's colour");
    if (!COLOUR_PATTERN.test(colour)) throw new ShapeError("a part's colour");
    return colour;
  });
  return {
    name: nonEmpty(line.name, "a part's name"),
    colours,
    instances: count(line.instances, "how often a part is placed"),
  };
}

/** The record of one model, as the converter writes it. */
export function modelFacts(raw: unknown): ModelFacts {
  const record = object(raw, "a model's record");
  const glb = object(record.glb, "a model's file");
  const step = object(record.step, "the STEP file a model was made from");
  const tessellation = object(record.tessellation, "a model's tessellation");
  const triangles = object(record.triangles, "a model's triangles");
  const glbFile = text(glb.file, "a model's file name");
  if (!GLB_PATTERN.test(glbFile)) throw new ShapeError("a model's file name");
  const source =
    record.source === undefined || record.source === null
      ? null
      : object(record.source, "where a model was published");
  return {
    glbFile,
    glbSize: quantityIn(glb.size, "byte", "a model's size in bytes"),
    stepFile: nonEmpty(step.file, "a STEP file's name"),
    triangles: count(triangles.value, "a model's triangles"),
    linearDeflection: quantityIn(
      tessellation.linear_deflection,
      "mm",
      "a model's deflection in millimetres",
    ),
    parts: list(record.parts, "a model's parts").map(part),
    moreParts: count(record.more_parts, "how many more parts a model holds"),
    source:
      source === null
        ? null
        : {
            title: nonEmpty(source.title, "a published model's title"),
            url: nonEmpty(source.url, "a published model's address"),
          },
  };
}

function row(raw: unknown): ServedModel | RefusedModel {
  const line = object(raw, "a line of the models");
  const name = text(line.part, "a part's name");
  if (!PART_PATTERN.test(name)) throw new ShapeError("a part's name");
  const facts = line.record === null ? null : modelFacts(line.record);
  if (line.state === "served") {
    if (facts === null) throw new ShapeError("a served model's record");
    return { kind: "served", part: name, facts };
  }
  if (line.state === "refused")
    return {
      kind: "refused",
      part: name,
      reason: optionalText(line.reason, "why a model is not served") ?? "not served",
      facts,
    };
  throw new ShapeError("a line of the models, served or refused");
}

/** The listing's lines; only an answer with no list at all is refused whole. */
export function modelsListing(value: unknown): readonly ModelRow[] {
  const answer = object(value, "a run's models");
  return list(answer.models, "a list of models").map((raw): ModelRow => {
    try {
      return row(raw);
    } catch (error) {
      if (error instanceof Error) return { kind: "unread", error: error.message };
      throw error;
    }
  });
}

/** The kit's model, as the server read it at start. */
export interface KitModel {
  /** Where its bytes are served. */
  readonly route: string;
  readonly facts: ModelFacts;
}

export function kitModel(value: unknown): KitModel {
  const answer = object(value, "the kit's model");
  const file = text(answer.file, "the kit model's file");
  if (!GLB_PATTERN.test(file)) throw new ShapeError("the kit model's file");
  return { route: `${KIT_ROUTE}/${file}`, facts: modelFacts(answer.record) };
}
