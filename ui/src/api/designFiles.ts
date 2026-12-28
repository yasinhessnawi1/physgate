/**
 * The design files a run's modules made, as the server sends them, with a guard for each answer.
 *
 * **Everything is as the module recorded it.** A part's quantities are the record's own, each a
 * value with its unit; a value that arrives without a unit refuses the answer. A report's, a
 * netlist's and a parts list's texts are shown as written. Beside a parts list the server sends
 * the bill-of-materials check's verdict for each line it could join by the maker's part number,
 * and every line of the check it could join to none: the check's own answers against example
 * prices, read here and never computed. A firmware module's simulation criteria are the
 * record's own, met or not as it words them, and its rebuilt image is offered only where the
 * server serves both its files through their record.
 *
 * **Open words stay open.** A file's standing against its record, an export's state and an
 * image's state are shown as written when the screen has no words for them: never refused, and
 * never drawn as a file that matches its record or as an image that may be shown.
 *
 * **A malformed row is refused alone.** A line of the listing that is not the shape the screen
 * draws becomes a row that says it could not be read; the other modules are still listed.
 */
import { requireQuantity, type Quantity } from "../design/quantity";
import { count, flag, list, object, optionalText, text } from "./check";
import { ShapeError } from "./client";

/** A module's id as a run's plan names it; a test holds it to the server's own rule. */
export const MODULE_PATTERN = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;

/** The run's modules that hold design files. */
export function designFilesRoute(base: string): string {
  return `${base}/design-files`;
}

/** One module's design files. */
export function moduleRoute(base: string, subtask: string): string {
  return `${designFilesRoute(base)}/${encodeURIComponent(subtask)}`;
}

/** The picture of the module's schematic, when one was made. Only ever an image's source. */
export function schematicImageRoute(base: string, subtask: string): string {
  return `${moduleRoute(base, subtask)}/schematic`;
}

function nonEmpty(value: unknown, what: string): string {
  const found = text(value, what);
  if (found.trim() === "") throw new ShapeError(what);
  return found;
}

function moduleId(value: unknown): string {
  const found = text(value, "a module's id");
  if (!MODULE_PATTERN.test(found)) throw new ShapeError("a module's id");
  return found;
}

// -- the listing ---------------------------------------------------------------------------------

/** What every line and every module says of itself. */
export interface ModuleHead {
  readonly subtask: string;
  readonly role: string;
  /** The last name of the module's directory. */
  readonly name: string;
  readonly moduleDir: string;
  /** The module's folder, relative to the run. */
  readonly folder: string;
  /** The merge that put its files in the run; ``null`` when the log records none. */
  readonly merge: { readonly attempt: number; readonly commit: string } | null;
}

export interface ListedModule extends ModuleHead {
  readonly kind: "read";
  readonly parts: readonly string[];
  readonly circuits: readonly string[];
  /** How many of its files are not the bytes a record names. */
  readonly changed: number;
  /** A firmware module's count of files and its image's state; ``null`` for any other. */
  readonly firmware: { readonly files: number; readonly image: string } | null;
}

export interface RefusedModule extends ModuleHead {
  readonly kind: "refused";
  readonly reason: string;
}

/** A line the page could not read: shown as such, in its place. */
export interface UnreadModule {
  readonly kind: "unread";
  readonly error: string;
}

export type ModuleRow = ListedModule | RefusedModule | UnreadModule;

function head(row: Record<string, unknown>): ModuleHead {
  const merge = row.merge === null ? null : object(row.merge, "a module's merge");
  return {
    subtask: moduleId(row.subtask),
    role: nonEmpty(row.role, "a module's role"),
    name: nonEmpty(row.name, "a module's name"),
    moduleDir: nonEmpty(row.module_dir, "a module's directory"),
    folder: nonEmpty(row.folder, "a module's folder"),
    merge:
      merge === null
        ? null
        : {
            attempt: count(merge.attempt, "the attempt that merged"),
            commit: nonEmpty(merge.commit, "the merge's commit"),
          },
  };
}

function names(value: unknown, what: string): readonly string[] {
  return list(value, what).map((name) => nonEmpty(name, what));
}

function listedRow(raw: unknown): ListedModule | RefusedModule {
  const row = object(raw, "a line of the modules");
  if (row.state === "refused")
    return {
      kind: "refused",
      ...head(row),
      reason: nonEmpty(row.reason, "why a module was refused"),
    };
  if (row.state !== "read") throw new ShapeError("a line of the modules, read or refused");
  return {
    kind: "read",
    ...head(row),
    parts: names(row.parts, "a module's parts"),
    circuits: names(row.circuits, "a module's schematics"),
    changed: count(row.changed, "how many files changed"),
    firmware: listedFirmware(row.firmware),
  };
}

function listedFirmware(raw: unknown): ListedModule["firmware"] {
  if (raw === null || raw === undefined) return null;
  const found = object(raw, "a firmware module's line");
  return {
    files: count(found.files, "how many files a firmware module lists"),
    image: nonEmpty(found.image, "a firmware image's state"),
  };
}

/** The listing's lines; only an answer with no list at all is refused whole. */
export function modulesListing(value: unknown): readonly ModuleRow[] {
  const answer = object(value, "a run's design files");
  return list(answer.modules, "a list of modules").map((raw): ModuleRow => {
    try {
      return listedRow(raw);
    } catch (error) {
      if (error instanceof Error) return { kind: "unread", error: error.message };
      throw error;
    }
  });
}

// -- one module ----------------------------------------------------------------------------------

/** One file of a module: what was found, what a record names, and how the two stand. */
export interface FileRow {
  readonly file: string;
  /** ``null``: the file is not there, or was not read. */
  readonly size: Quantity | null;
  readonly sha256: string | null;
  /** What a record of the module names for this file; ``null`` when none names it. */
  readonly recorded: {
    readonly sha256: string;
    readonly size: Quantity;
    readonly by: string;
  } | null;
  /**
   * As written: ``matches``, ``changed``, ``conflict`` (two records name other bytes for it),
   * ``not_recorded``, ``missing`` or ``refused`` today.
   */
  readonly state: string;
  readonly reason: string | null;
}

/** A recorded value: one number, a list of them, or rows of them, always with its unit. */
export type RecordedValue = number | readonly number[] | readonly (readonly number[])[];

export interface RecordedQuantity {
  /** The quantity's place in the record: ``mass``, ``bounding_box.low_corner``. */
  readonly name: string;
  readonly value: RecordedValue;
  readonly unit: string;
  /** What else the record says of it, by name. */
  readonly notes: readonly (readonly [string, string])[];
}

export interface ReadPart {
  readonly kind: "read";
  readonly part: string;
  readonly recordFile: string;
  readonly recordSha256: string;
  readonly recordSize: Quantity;
  readonly geometryHash: string;
  readonly values: readonly RecordedQuantity[];
  readonly inputs: readonly RecordedQuantity[];
  readonly libraries: readonly { readonly name: string; readonly version: string }[];
  /** The files the record names as this part's exports. */
  readonly exports: readonly string[];
  /** The run's drawings folder holds a drawing record of this part. */
  readonly drawn: boolean;
}

export interface RefusedPart {
  readonly kind: "refused";
  readonly part: string;
  readonly recordFile: string;
  readonly reason: string;
}

export type Part = ReadPart | RefusedPart;

/** What every export of a schematic says first. */
export interface ExportState {
  readonly file: string;
  /** As written: ``read``, ``none`` or ``refused`` today; an image's ``served`` too. */
  readonly state: string;
  readonly reason: string | null;
}

/**
 * The picture of a schematic: made after the run by KiCad from the committed schematic, and
 * read only through the record beside it. ``none`` when no picture was made; ``served`` when
 * the server sends it; ``changed`` when its bytes, or the schematic's, are not the ones its
 * record names; ``refused`` otherwise. Anything but ``served`` is never drawn.
 */
export interface Picture extends ExportState {
  /** The picture's record, relative to the run. */
  readonly record: string;
  /** The version KiCad answered with, as the record holds it; ``null`` until it is read. */
  readonly kicadVersion: string | null;
  /** The commit whose bytes of the schematic the picture was made from. */
  readonly commit: string | null;
  /** The sha256 of the picture as it lies now; ``null`` when it was not read. */
  readonly sha256: string | null;
}

export interface Finding {
  readonly sheet: string;
  readonly type: string;
  readonly severity: string;
  readonly description: string;
  readonly items: readonly string[];
}

export interface Exclusion extends Finding {
  /** The reason the report holds for it; ``null`` when it holds none. */
  readonly reason: string | null;
}

export interface RulesCheck extends ExportState {
  /** ``null`` unless the report was read. */
  readonly read: {
    readonly toolVersion: string;
    readonly source: string;
    readonly date: string | null;
    /** The date is the fixed time the export helper stamps, not when the check ran. */
    readonly dateIsFixed: boolean;
    readonly sheets: number;
    readonly total: number;
    readonly errors: number;
    readonly warnings: number;
    readonly bySeverity: readonly { readonly severity: string; readonly count: number }[];
    readonly findings: readonly Finding[];
    readonly exclusions: readonly Exclusion[];
    readonly ignoredChecks: readonly { readonly key: string; readonly description: string }[];
  } | null;
}

export interface Connection {
  readonly reference: string;
  readonly pin: string;
  readonly function: string;
  readonly type: string;
}

export interface Netlist extends ExportState {
  readonly read: {
    readonly source: string;
    readonly tool: string;
    readonly date: string | null;
    readonly dateIsFixed: boolean;
    readonly components: number;
    readonly netsTotal: number;
    /** How many pins the whole netlist joins; ``null`` from a server that did not count them. */
    readonly connectionsTotal: number | null;
    readonly nets: readonly {
      readonly name: string;
      readonly code: string;
      readonly connections: readonly Connection[];
      /** How many pins the net joins, sent or not; ``null`` where the server did not say. */
      readonly connectionsTotal: number | null;
    }[];
  } | null;
}

/** One line of the bill-of-materials check, as the server says it. Its words stay open. */
export interface BomLine {
  /** The plan's node id of the part. */
  readonly node: string;
  readonly label: string;
  /** The plan's maker's part number; ``null`` where the plan chose none. */
  readonly partNumber: string | null;
  /** ``passes``, ``incomplete`` or ``fails``; another word is shown as written. */
  readonly verdict: string;
  /** The region the part ships from: ``norway``, ``eea``, ``non_eea`` or ``unknown``. */
  readonly shipsFrom: string;
  /** ``flagged``, ``not flagged`` or ``unknown``: never cleared where the region is unknown. */
  readonly importVat: string;
  readonly customs: string;
  /** What each failing rule found, in the check's words. */
  readonly failed: readonly string[];
  /**
   * How the plan's part number stood against the sheet's entry, in the check's words: ``same``,
   * ``sheet names none`` (nothing compared: the verdict is of the sheet's figures for the node),
   * ``not chosen``, ``another part`` or ``not in sheet``; ``null`` for a run whose plan gives
   * neither a count nor a part number. Another word is shown as written.
   */
  readonly comparedWithSheet: string | null;
}

/** What one line of a parts list is joined to: a line of the check, or why none. */
export interface BomRow {
  /** ``matched``, ``no_part_number``, ``no_line`` or ``ambiguous``. */
  readonly state: string;
  readonly line: BomLine | null;
}

/** The bill-of-materials check beside a parts list. */
export interface BillOfMaterials {
  /** ``joined`` or ``not_joined``. */
  readonly state: string;
  /** Why no line is joined, or how the lines are joined, as the server says it. */
  readonly reason: string;
  /** What every verdict is labelled: example prices. */
  readonly label: string;
  readonly labelMeans: string;
  /** How a line of the list is joined to a line of the check. */
  readonly key: string;
  readonly linesTotal: number;
  /** One for each line of the list shown, in its order; none where nothing is joined. */
  readonly rows: readonly BomRow[];
  /** The lines of the check no line of the list is joined to: the first of them, past a bound. */
  readonly unmatched: readonly BomLine[];
  /** How many lines of the check no line of the list is joined to, listed or not. */
  readonly unmatchedTotal: number;
}

export interface PartsList extends ExportState {
  readonly read: {
    readonly columns: readonly string[];
    readonly rows: readonly (readonly string[])[];
    readonly rowsTotal: number;
    /** The column that holds a part number; ``null`` when the list records none. */
    readonly partNumberColumn: string | null;
    /** The bill-of-materials check's verdicts for this list, or why none is shown. */
    readonly billOfMaterials: BillOfMaterials;
  } | null;
}

export interface Circuit {
  readonly name: string;
  /** The schematic's file: a KiCad source, named and never drawn. */
  readonly schematic: string;
  readonly image: Picture;
  readonly rulesCheck: RulesCheck;
  readonly netlist: Netlist;
  readonly partsList: PartsList;
}

/** One criterion of a simulation record, as the record words it: read, never judged. */
export interface Criterion {
  readonly name: string;
  /** The record's yes or no; ``null`` where it holds neither, and ``worded`` says what it holds. */
  readonly met: boolean | null;
  /** The record's value for ``met``, exactly as written (JSON). */
  readonly worded: string;
  /** The record's result text, cut to the server's bound; ``null`` where it gives none. */
  readonly result: string | null;
  /** The result text was longer than the server sends. */
  readonly resultCut: boolean;
}

/** A simulation record of a firmware module: what simulated, which program, its criteria. */
export interface Simulation {
  readonly file: string;
  /** ``read`` or ``refused`` today; another word is shown as written. */
  readonly state: string;
  readonly reason: string | null;
  readonly simulator: string | null;
  readonly elfSha256: string | null;
  readonly criteria: readonly Criterion[];
  readonly criteriaTotal: number;
  /** What the criteria are, as the server says it. */
  readonly criteriaMean: string | null;
}

/** One file of the rebuilt image, where it is served: its place in the run and its sha256. */
export interface ImageFile {
  readonly file: string;
  readonly sha256: string;
  readonly size: Quantity;
}

/**
 * A firmware module's rebuilt image, read only through its record. ``none`` when no image was
 * built; ``served`` when its ELF and HEX are the bytes the record names; ``changed`` when they
 * are not; ``refused`` otherwise. ``simulated`` says, when served, whether the ELF is the image
 * the run simulated: ``same``, ``differs`` or ``none`` (nothing to compare it with).
 */
export interface FirmwareImage {
  readonly state: string;
  readonly reason: string | null;
  /** The server's own sentence for the image. */
  readonly said: string;
  readonly record: string;
  readonly commit: string | null;
  readonly environment: string | null;
  readonly toolchain: {
    readonly pio: string;
    readonly avrGcc: string;
    readonly platformio: readonly string[];
  } | null;
  readonly elf: ImageFile | null;
  readonly hex: ImageFile | null;
  readonly simulated: string | null;
  readonly simulatedElfSha256: string | null;
}

/** What a firmware module's answer says beside its files. */
export interface Firmware {
  /** That no harness check is made on the files, as the server says it. */
  readonly note: string;
  /** Which of the module's files are listed, and that the build's input is every one. */
  readonly scope: string | null;
  readonly files: readonly string[];
  readonly simulations: readonly Simulation[];
  readonly image: FirmwareImage;
}

export interface ModuleDetail extends ModuleHead {
  readonly files: readonly FileRow[];
  readonly parts: readonly Part[];
  readonly circuits: readonly Circuit[];
  /** ``null`` for a module of any other role. */
  readonly firmware: Firmware | null;
}

function finite(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function recordedValue(value: unknown): RecordedValue {
  if (finite(value)) return value;
  if (Array.isArray(value) && value.length > 0) {
    if (value.every(finite)) return value;
    if (value.every((row) => Array.isArray(row) && row.length > 0 && row.every(finite)))
      return value as readonly (readonly number[])[];
  }
  throw new ShapeError("a recorded value: a number, a list of them, or rows of them");
}

function quantities(value: unknown, what: string): readonly RecordedQuantity[] {
  return list(value, what).map((raw) => {
    const found = object(raw, "a recorded quantity");
    const unit = text(found.unit, "a quantity's unit");
    // A value with no unit is never shown: the same rule as every other figure of the app.
    requireQuantity({ value: 0, unit });
    return {
      name: nonEmpty(found.name, "a quantity's name"),
      value: recordedValue(found.value),
      unit,
      notes: Object.entries(object(found.notes, "a quantity's notes")).map(
        ([name, note]) => [name, text(note, "a quantity's note")] as const,
      ),
    };
  });
}

function fileRow(raw: unknown): FileRow {
  const row = object(raw, "a module's file");
  const recorded = row.recorded === null ? null : object(row.recorded, "what a record names");
  return {
    file: text(row.file, "a file's name"),
    size: row.size === null ? null : requireQuantity(row.size),
    sha256: optionalText(row.sha256, "a file's sha256"),
    recorded:
      recorded === null
        ? null
        : {
            sha256: nonEmpty(recorded.sha256, "the sha256 a record names"),
            size: requireQuantity(recorded.size),
            by: nonEmpty(recorded.by, "the record that names a file"),
          },
    state: nonEmpty(row.state, "how a file stands against its record"),
    reason: optionalText(row.reason, "why a file is not read"),
  };
}

function part(raw: unknown): Part {
  const found = object(raw, "a part");
  const name = nonEmpty(found.part, "a part's name");
  const recordFile = nonEmpty(found.record_file, "a part's record");
  if (found.state !== "read")
    return {
      kind: "refused",
      part: name,
      recordFile,
      reason: nonEmpty(found.reason, "why a part's record is not shown"),
    };
  return {
    kind: "read",
    part: name,
    recordFile,
    recordSha256: nonEmpty(found.record_sha256, "the record's sha256"),
    recordSize: requireQuantity(found.record_size),
    geometryHash: nonEmpty(found.geometry_hash, "a part's geometry hash"),
    values: quantities(found.values, "a part's values"),
    inputs: quantities(found.inputs, "a part's inputs"),
    libraries: list(found.libraries, "the libraries a part was made with").map((one) => {
      const library = object(one, "a library");
      return {
        name: nonEmpty(library.name, "a library's name"),
        version: text(library.version, "a library's version"),
      };
    }),
    exports: names(found.exports, "a part's exports"),
    drawn: flag(object(found.drawing, "a part's drawing").exists, "whether a part is drawn"),
  };
}

function exportState(raw: unknown, what: string): [ExportState, Record<string, unknown>] {
  const found = object(raw, what);
  return [
    {
      file: nonEmpty(found.file, `${what}: its file`),
      state: nonEmpty(found.state, `${what}: its state`),
      reason: optionalText(found.reason, `${what}: why it is not shown`),
    },
    found,
  ];
}

function picture(raw: unknown): Picture {
  const what = "the schematic's picture";
  const [state, found] = exportState(raw, what);
  return {
    ...state,
    record: nonEmpty(found.record, `${what}: its record`),
    kicadVersion: optionalText(found.kicad_version, `${what}: the version that made it`),
    commit: optionalText(found.commit, `${what}: the commit it was made from`),
    sha256: optionalText(found.sha256, `${what}: its sha256`),
  };
}

/** A count an older server does not send: ``null`` where it is not there, never a zero. */
function optionalCount(value: unknown, what: string): number | null {
  return value === undefined || value === null ? null : count(value, what);
}

function finding(raw: unknown): Finding {
  const found = object(raw, "a finding of the rules check");
  return {
    sheet: text(found.sheet, "a finding's sheet"),
    type: text(found.type, "a finding's type"),
    severity: text(found.severity, "a finding's severity"),
    description: text(found.description, "a finding's description"),
    items: list(found.items, "a finding's items").map((item) => text(item, "a finding's item")),
  };
}

function rulesCheck(raw: unknown): RulesCheck {
  const [state, found] = exportState(raw, "the rules check");
  if (state.state !== "read") return { ...state, read: null };
  return {
    ...state,
    read: {
      toolVersion: text(found.tool_version, "the report's tool version"),
      source: text(found.source, "the report's source"),
      date: optionalText(found.date, "the report's date"),
      dateIsFixed: flag(found.date_is_fixed, "whether the report's date is the fixed one"),
      sheets: count(found.sheets, "how many sheets the report covers"),
      total: count(found.total, "how many findings the report holds"),
      errors: count(found.errors, "how many errors the report holds"),
      warnings: count(found.warnings, "how many warnings the report holds"),
      bySeverity: list(found.by_severity, "the findings by severity").map((one) => {
        const line = object(one, "a severity's count");
        return {
          severity: text(line.severity, "a severity"),
          count: count(line.count, "a severity's count"),
        };
      }),
      findings: list(found.findings, "the report's findings").map(finding),
      exclusions: list(found.exclusions, "the report's exclusions").map((one) => ({
        ...finding(one),
        reason: optionalText(object(one, "an exclusion").reason, "an exclusion's reason"),
      })),
      ignoredChecks: list(found.ignored_checks, "the checks the report left out").map((one) => {
        const check = object(one, "a check the report left out");
        return {
          key: text(check.key, "a left-out check's key"),
          description: text(check.description, "a left-out check's description"),
        };
      }),
    },
  };
}

function netlist(raw: unknown): Netlist {
  const [state, found] = exportState(raw, "the netlist");
  if (state.state !== "read") return { ...state, read: null };
  return {
    ...state,
    read: {
      source: text(found.source, "the netlist's source"),
      tool: text(found.tool, "the netlist's tool"),
      date: optionalText(found.date, "the netlist's date"),
      dateIsFixed: flag(found.date_is_fixed, "whether the netlist's date is the fixed one"),
      components: count(found.components, "how many components the netlist holds"),
      netsTotal: count(found.nets_total, "how many nets the netlist holds"),
      connectionsTotal: optionalCount(found.connections_total, "how many pins it joins"),
      nets: list(found.nets, "the netlist's nets").map((one) => {
        const net = object(one, "a net");
        return {
          name: text(net.name, "a net's name"),
          code: text(net.code, "a net's code"),
          connectionsTotal: optionalCount(net.connections_total, "how many pins a net joins"),
          connections: list(net.connections, "a net's connections").map((joined) => {
            const pin = object(joined, "a connection");
            return {
              reference: text(pin.reference, "a connection's reference"),
              pin: text(pin.pin, "a connection's pin"),
              function: text(pin.function, "a connection's pin function"),
              type: text(pin.type, "a connection's pin type"),
            };
          }),
        };
      }),
    },
  };
}

function bomLine(raw: unknown): BomLine {
  const found = object(raw, "a line of the bill-of-materials check");
  return {
    node: nonEmpty(found.node, "a bill-of-materials line's node"),
    label: text(found.label, "a bill-of-materials line's label"),
    partNumber: optionalText(found.part_number, "a bill-of-materials line's part number"),
    verdict: nonEmpty(found.verdict, "a bill-of-materials line's verdict"),
    shipsFrom: nonEmpty(found.ships_from, "where a bill-of-materials line ships from"),
    importVat: nonEmpty(found.import_vat, "a bill-of-materials line's import VAT flag"),
    customs: nonEmpty(found.customs, "a bill-of-materials line's customs flag"),
    failed: list(found.failed, "what a bill-of-materials line failed").map((one) =>
      text(one, "what a bill-of-materials line failed"),
    ),
    comparedWithSheet: optionalText(
      found.compared_with_sheet,
      "how a bill-of-materials line's part number stood against the sheet",
    ),
  };
}

function bomRow(raw: unknown): BomRow {
  const found = object(raw, "a parts list line's bill-of-materials answer");
  const state = nonEmpty(found.state, "a parts list line's bill-of-materials state");
  const line = found.line === null ? null : bomLine(found.line);
  // A line said to be matched carries its line, and no other state carries one: a verdict is
  // never drawn on a line the server did not join.
  if ((state === "matched") !== (line !== null))
    throw new ShapeError("a parts list line's bill-of-materials answer");
  return { state, line };
}

function billOfMaterials(raw: unknown, lines: number): BillOfMaterials {
  const bom = object(raw, "the bill-of-materials note");
  const state = nonEmpty(bom.state, "the bill-of-materials note's state");
  const rows = list(bom.rows, "the bill-of-materials answers of the lines").map((row) =>
    bomRow(row),
  );
  // Joined, there is one answer for each line shown, so no verdict can sit on another line.
  if (state === "joined" ? rows.length !== lines : rows.length !== 0)
    throw new ShapeError("the bill-of-materials answers, one for each line");
  const unmatched = list(bom.unmatched, "the bill-of-materials lines joined to no line").map(
    (line) => bomLine(line),
  );
  const unmatchedTotal = count(bom.unmatched_total, "how many lines are joined to no line");
  // The lines listed are some of those counted, never more.
  if (unmatchedTotal < unmatched.length)
    throw new ShapeError("the bill-of-materials lines joined to no line, as counted");
  return {
    state,
    reason: nonEmpty(bom.reason, "why no bill-of-materials verdict is shown"),
    label: nonEmpty(bom.label, "what the bill-of-materials verdicts are labelled"),
    labelMeans: nonEmpty(bom.label_means, "what the bill-of-materials label means"),
    key: nonEmpty(bom.key, "how a parts list line is joined to the bill of materials"),
    linesTotal: count(bom.lines_total, "how many lines the bill-of-materials check has"),
    rows,
    unmatched,
    unmatchedTotal,
  };
}

function partsList(raw: unknown): PartsList {
  const [state, found] = exportState(raw, "the parts list");
  if (state.state !== "read") return { ...state, read: null };
  const columns = list(found.columns, "the parts list's columns").map((c) =>
    text(c, "a parts list column"),
  );
  const rows = list(found.rows, "the parts list's lines").map((row) => {
    const cells = list(row, "a parts list line").map((c) => text(c, "a parts list cell"));
    if (cells.length !== columns.length) throw new ShapeError("a parts list line, as wide");
    return cells;
  });
  return {
    ...state,
    read: {
      columns,
      rows,
      rowsTotal: count(found.rows_total, "how many lines the parts list holds"),
      partNumberColumn: optionalText(found.part_number_column, "the part number's column"),
      billOfMaterials: billOfMaterials(found.bill_of_materials, rows.length),
    },
  };
}

function circuit(raw: unknown): Circuit {
  const found = object(raw, "a schematic");
  return {
    name: nonEmpty(found.name, "a schematic's name"),
    schematic: nonEmpty(found.schematic, "a schematic's file"),
    image: picture(found.image),
    rulesCheck: rulesCheck(found.rules_check),
    netlist: netlist(found.netlist),
    partsList: partsList(found.parts_list),
  };
}

function criterion(raw: unknown): Criterion {
  const found = object(raw, "a criterion of a simulation record");
  const met = found.met === null ? null : flag(found.met, "whether a criterion is met");
  return {
    // Any text: a name the record left empty is shown as such, never refusing the module.
    name: text(found.name, "a criterion's name"),
    met,
    worded: text(found.worded, "a criterion's met, as written"),
    result: optionalText(found.result, "a criterion's result"),
    resultCut: flag(found.result_cut, "whether a criterion's result is cut"),
  };
}

function simulation(raw: unknown): Simulation {
  const found = object(raw, "a simulation record");
  const state = nonEmpty(found.state, "a simulation record's state");
  const read = state === "read";
  const criteria = read
    ? list(found.criteria, "a simulation record's criteria").map(criterion)
    : [];
  const total = read ? count(found.criteria_total, "how many criteria a record holds") : 0;
  // The criteria listed are some of those counted, never more.
  if (total < criteria.length) throw new ShapeError("a simulation record's criteria, as counted");
  return {
    file: nonEmpty(found.file, "a simulation record's file"),
    state,
    reason: optionalText(found.reason, "why a simulation record is not read"),
    simulator: read ? optionalText(found.simulator, "what simulated") : null,
    elfSha256: read ? optionalText(found.elf_sha256, "the program a record simulated") : null,
    criteria,
    criteriaTotal: total,
    criteriaMean: read ? optionalText(found.criteria_mean, "what the criteria are") : null,
  };
}

function imageFile(raw: unknown, what: string): ImageFile | null {
  if (raw === null) return null;
  const found = object(raw, what);
  return {
    file: nonEmpty(found.file, `${what}: its file`),
    sha256: nonEmpty(found.sha256, `${what}: its sha256`),
    size: requireQuantity(found.size),
  };
}

function firmwareImage(raw: unknown): FirmwareImage {
  const what = "the firmware image";
  const found = object(raw, what);
  const tools = found.toolchain === null ? null : object(found.toolchain, `${what}: toolchain`);
  const state = nonEmpty(found.state, `${what}: its state`);
  const elf = imageFile(found.elf, `${what}: its ELF`);
  const hex = imageFile(found.hex, `${what}: its HEX`);
  // Served carries both files, and nothing else carries either: no file is offered unheld.
  const held = state === "served" ? elf !== null && hex !== null : elf === null && hex === null;
  if (!held) throw new ShapeError(`${what}: its files, as its state says`);
  return {
    state,
    reason: optionalText(found.reason, `${what}: why it is not served`),
    said: nonEmpty(found.said, `${what}: what is said of it`),
    record: nonEmpty(found.record, `${what}: its record`),
    commit: optionalText(found.commit, `${what}: the commit it was built from`),
    environment: optionalText(found.environment, `${what}: the environment built`),
    toolchain:
      tools === null
        ? null
        : {
            pio: text(tools.pio, `${what}: PlatformIO`),
            avrGcc: text(tools.avr_gcc, `${what}: the compiler`),
            platformio: names(tools.platformio, `${what}: the pinned packages`),
          },
    elf,
    hex,
    simulated: optionalText(found.simulated, `${what}: whether it is the simulated one`),
    simulatedElfSha256: optionalText(found.simulated_elf_sha256, `${what}: the simulated ELF`),
  };
}

function firmware(raw: unknown): Firmware | null {
  if (raw === null || raw === undefined) return null;
  const found = object(raw, "a firmware module");
  return {
    note: nonEmpty(found.note, "what a firmware module's files are"),
    scope: optionalText(found.scope, "which of a firmware module's files are listed"),
    files: names(found.files, "a firmware module's files"),
    simulations: list(found.simulations, "a firmware module's simulation records").map(simulation),
    image: firmwareImage(found.image),
  };
}

/** One module's answer, or a refusal of the whole: nothing of a module is shown in part. */
export function moduleDetail(value: unknown): ModuleDetail {
  const answer = object(value, "a module's design files");
  return {
    ...head(answer),
    files: list(answer.files, "a module's files").map(fileRow),
    parts: list(answer.parts, "a module's parts").map(part),
    circuits: list(answer.circuits, "a module's schematics").map(circuit),
    firmware: firmware(answer.firmware),
  };
}
