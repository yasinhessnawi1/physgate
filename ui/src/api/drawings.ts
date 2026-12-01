/**
 * A run's drawings, as the server sends them, with a guard for each answer.
 *
 * **The guard checks only what the screen draws.** The drawing's record is sent whole; of it the
 * guard reads the sentences the record carries about itself, its sheet, its scale and its overall
 * dimensions, each a value with its unit. Every other top-level field of the record is kept as it
 * came (``later``), so a field a later layout of the record adds is drawn without this module
 * knowing its name.
 *
 * **Open words stay open.** A check's verdict, whether the drawing is stale, the sheet's state
 * and the release's state are shown as written when the screen has no words for them: never
 * refused, and never drawn as a pass, as current or as released.
 *
 * **"Not for manufacture" is the server's judgement, read strictly.** It is a boolean or the
 * answer is refused: nothing here turns an answer it cannot read into a drawing that may be made.
 *
 * **A malformed row is refused alone.** A line of the listing that is not the shape the screen
 * draws becomes a row that says it could not be read; the other drawings are still listed.
 */
import { requireQuantity, type Quantity } from "../design/quantity";
import { count, flag, list, object, optionalText, text } from "./check";
import { ShapeError } from "./client";

/** A part's name as a drawing's record names it; a test holds it to the server's own rule. */
export const PART_PATTERN = /^[a-z0-9][a-z0-9_-]{0,63}$/;

/** The run's drawings, one line per part. */
export function drawingsRoute(base: string): string {
  return `${base}/drawings`;
}

/** One part's drawing: its record, the checker's lines, stale or not, its sheet, its release. */
export function drawingRoute(base: string, part: string): string {
  return `${drawingsRoute(base)}/${encodeURIComponent(part)}`;
}

/** The part's drawing file, as the bytes its record names. Only ever an image's source. */
export function sheetRoute(base: string, part: string): string {
  return `${drawingRoute(base, part)}/svg`;
}

function nonEmpty(value: unknown, what: string): string {
  const found = text(value, what);
  if (found.trim() === "") throw new ShapeError(what);
  return found;
}

function partName(value: unknown): string {
  const found = text(value, "a part's name");
  if (!PART_PATTERN.test(found)) throw new ShapeError("a part's name");
  return found;
}

// -- the listing ---------------------------------------------------------------------------------

/** How many of the checker's lines gave each verdict. */
export interface CheckCounts {
  readonly passes: number;
  readonly fails: number;
  readonly stale: number;
}

/** A drawing the server read. */
export interface ListedDrawing {
  readonly kind: "read";
  readonly part: string;
  readonly geometryHash: string;
  /** As written: ``current``, ``stale`` or ``unknown`` today. */
  readonly stale: string;
  /** ``null``: the checks were not run. */
  readonly checks: CheckCounts | null;
  /** As written: ``served`` or ``refused`` today. */
  readonly sheet: string;
  /** As written: the queue's standing (see ``ReleaseState``). Only ``released`` is a release. */
  readonly release: string;
  readonly notForManufacture: boolean;
}

/** A drawing whose record the server refused, with its reason. */
export interface RefusedDrawing {
  readonly kind: "refused";
  readonly part: string;
  readonly reason: string;
}

/** A line the page could not read: shown as such, in its place. */
export interface UnreadDrawing {
  readonly kind: "unread";
  readonly error: string;
}

export type DrawingRow = ListedDrawing | RefusedDrawing | UnreadDrawing;

function listedRow(raw: unknown): ListedDrawing | RefusedDrawing {
  const row = object(raw, "a line of the drawings");
  const part = partName(row.part);
  if (row.state === "refused")
    return { kind: "refused", part, reason: nonEmpty(row.reason, "why a drawing was refused") };
  if (row.state !== "read") throw new ShapeError("a line of the drawings, read or refused");
  const counted = row.checks === null ? null : object(row.checks, "a drawing's check counts");
  return {
    kind: "read",
    part,
    geometryHash: nonEmpty(row.geometry_hash, "a drawing's geometry hash"),
    stale: nonEmpty(row.stale, "whether a drawing is stale"),
    checks:
      counted === null
        ? null
        : {
            passes: count(counted.passes, "how many checks pass"),
            fails: count(counted.fails, "how many checks fail"),
            stale: count(counted.stale, "how many checks read stale"),
          },
    sheet: nonEmpty(row.sheet, "a drawing file's state"),
    release: nonEmpty(row.release, "a drawing's release state"),
    notForManufacture: flag(row.not_for_manufacture, "whether a drawing is not for manufacture"),
  };
}

/** The listing's lines; only an answer with no list at all is refused whole. */
export function drawingsListing(value: unknown): readonly DrawingRow[] {
  const answer = object(value, "a run's drawings");
  return list(answer.drawings, "a list of drawings").map((raw): DrawingRow => {
    try {
      return listedRow(raw);
    } catch (error) {
      if (error instanceof Error) return { kind: "unread", error: error.message };
      throw error;
    }
  });
}

// -- one drawing ---------------------------------------------------------------------------------

/** One line of the checker: which check, its verdict as written, and what it found. */
export interface CheckLine {
  readonly check: string;
  /** As written: ``passes``, ``fails`` or ``stale`` today. */
  readonly verdict: string;
  readonly message: string;
}

export interface StaleState {
  /** As written: ``current``, ``stale`` or ``unknown`` today. */
  readonly state: string;
  /** The hash the drawing was made from. */
  readonly madeFrom: string;
  /** The hash the part's record in the run's merged module holds now, when it was read. */
  readonly partNow: string | null;
  readonly reason: string | null;
}

export interface SheetState {
  /** As written: ``served`` or ``refused`` today. */
  readonly state: string;
  readonly file: string;
  readonly sha256: string;
  readonly size: Quantity;
  readonly reason: string | null;
}

export interface ReleaseState {
  /**
   * As written, the approval queue's own standing for the record as it lies now: ``no_item``,
   * ``open``, ``rejected``, ``not_bound``, ``stale_item`` (the queue's items are of an older
   * record), ``mismatch`` (a release file beside the drawing that the queue does not bear out)
   * or ``released``; ``queue_unread`` where the queue itself could not be read.
   */
  readonly state: string;
  /** The queue's item for this record, where it holds one. */
  readonly item: string | null;
  /** The verb a person decided on that item, where one did. */
  readonly decision: string | null;
  /** The item a release file beside the drawing names: a claim, shown apart. */
  readonly claimedItem: string | null;
  /** The queue's own sentence for the standing. */
  readonly reason: string | null;
}

/** What of the record the screen draws by name; every other field is in ``later``. */
export interface DrawnRecord {
  readonly shown: string | null;
  readonly leftOut: string | null;
  readonly sheetSize: string | null;
  readonly scale: string | null;
  readonly units: string | null;
  readonly projectionMethod: string | null;
  /** The overall dimensions, each with its unit, in the record's order of names. */
  readonly overall: readonly (readonly [string, Quantity])[];
}

export interface DrawingDetail {
  readonly part: string;
  readonly recordFile: string;
  readonly recordSha256: string;
  readonly titleBlock: readonly { readonly field: string; readonly value: string }[];
  /** ``null``: the checks were not run. */
  readonly checks: readonly CheckLine[] | null;
  readonly stale: StaleState;
  readonly sheet: SheetState;
  readonly release: ReleaseState;
  readonly notForManufacture: boolean;
  readonly why: readonly string[];
  readonly record: DrawnRecord;
  /** The record's fields this module has no name for, as they came, by name. */
  readonly later: readonly (readonly [string, unknown])[];
}

/** The record's top-level fields the first layout holds: everything else is a later layout's. */
const FIRST_LAYOUT: ReadonlySet<string> = new Set([
  "schema",
  "kind",
  "shown",
  "left_out",
  "part",
  "geometry_hash",
  "drawn_from",
  "files",
  "sheet",
  "scale",
  "units",
  "projection_method",
  "views",
  "overall",
  "shown_to",
  "rounding",
  "agreement_within",
  "title_block",
  "generator",
  "libraries",
]);

function optionalObject(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function wordOrNull(value: unknown): string | null {
  return typeof value === "string" && value.trim() !== "" ? value : null;
}

function drawnRecord(raw: Record<string, unknown>): DrawnRecord {
  const overall = Object.entries(optionalObject(raw.overall)).map(
    ([name, value]) => [name, requireQuantity(value)] as const,
  );
  return {
    shown: wordOrNull(raw.shown),
    leftOut: wordOrNull(raw.left_out),
    sheetSize: wordOrNull(optionalObject(raw.sheet).size),
    scale: wordOrNull(optionalObject(raw.scale).shown_as),
    units: wordOrNull(raw.units),
    projectionMethod: wordOrNull(raw.projection_method),
    overall,
  };
}

function checkLine(raw: unknown): CheckLine {
  const line = object(raw, "a check's line");
  return {
    check: nonEmpty(line.check, "a check's name"),
    verdict: nonEmpty(line.verdict, "a check's verdict"),
    message: text(line.message, "what a check found"),
  };
}

/** One drawing's answer, or a refusal of the whole: nothing of a drawing is shown in part. */
export function drawingDetail(value: unknown): DrawingDetail {
  const answer = object(value, "a drawing");
  const record = object(answer.record, "a drawing's record");
  const stale = object(answer.stale, "whether the drawing is stale");
  const sheet = object(answer.sheet, "the drawing file's state");
  const release = object(answer.release, "the drawing's release");
  return {
    part: partName(answer.part),
    recordFile: nonEmpty(answer.record_file, "the record's file"),
    recordSha256: nonEmpty(answer.record_sha256, "the record's sha256"),
    titleBlock: list(answer.title_block, "the title block's fields").map((raw) => {
      const field = object(raw, "a title block field");
      return {
        field: nonEmpty(field.field, "a title block field's name"),
        value: text(field.value, "a title block field's value"),
      };
    }),
    checks: answer.checks === null ? null : list(answer.checks, "the checks").map(checkLine),
    stale: {
      state: nonEmpty(stale.state, "whether the drawing is stale"),
      madeFrom: nonEmpty(stale.made_from, "the hash the drawing was made from"),
      partNow: optionalText(stale.part_now, "the part's hash now"),
      reason: optionalText(stale.reason, "why the drawing's state is not known"),
    },
    sheet: {
      state: nonEmpty(sheet.state, "the drawing file's state"),
      file: nonEmpty(sheet.file, "the drawing file's name"),
      sha256: nonEmpty(sheet.sha256, "the drawing file's sha256"),
      size: requireQuantity(sheet.size),
      reason: optionalText(sheet.reason, "why the drawing file is not served"),
    },
    release: {
      state: nonEmpty(release.state, "the release's state"),
      item: optionalText(release.item, "the release's item"),
      decision: optionalText(release.decision, "the release's decision"),
      claimedItem: optionalText(release.claimed_item, "the item a release file names"),
      reason: optionalText(release.reason, "why it is not a release"),
    },
    notForManufacture: flag(
      answer.not_for_manufacture,
      "whether the drawing is not for manufacture",
    ),
    why: list(answer.why_not_for_manufacture, "why the drawing is not for manufacture").map((w) =>
      text(w, "a reason"),
    ),
    record: drawnRecord(record),
    later: Object.entries(record).filter(([name]) => !FIRST_LAYOUT.has(name)),
  };
}
