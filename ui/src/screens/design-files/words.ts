/**
 * The Design files screen's words: its labels and the sentence for each state. A state the
 * screen has no words for is shown as written, never guessed at, and never as a file that
 * matches its record. Every figure shown is a value the server sent.
 */
export const DESIGN_FILES_COPY = {
  title: "Design files",
  lede: "What this run's modules made: a part with its mass properties and its exported files, a schematic with its rules-check report, its netlist and its parts list. Everything is shown as the module recorded it, each figure to three significant figures in the unit an engineer reads it in; hover a figure for the exact recorded value. Nothing here decides or changes anything.",
  noRunTitle: "No run to show yet",
  noRunBody: "A run's design files appear here once a run is recorded on this machine.",
  readingRun: "the run's design files",
  readingModule: "the module's design files",
  listTitle: "Modules with design files",
  noneTitle: "No design files in this run",
  noneBody:
    "A module's part or schematic appears here once the module has merged. No merged module of this run holds one.",
  listError:
    "The run's design files could not be read. Nothing is shown rather than a partial list.",
  moduleError: "This module's design files could not be read. Nothing of them is shown.",
  rowRefused: "could not be read",
  rowUnread: "A module the page could not read",
  moduleOf: (name: string) => `Module ${name}`,
  role: "Role",
  folder: "Folder in the run",
  merged: "Merged",
  notMerged: "The run's log records no merge of this module",
  mergedAt: (attempt: number) => `Attempt ${String(attempt)}`,
  mergeCommit: "Merge commit",
  moduleDetails: "Technical details (the merge commit)",
  asRecorded: "As the module recorded it",
  notCheckedTitle: "Not checked by the harness",
  notCheckedBody:
    "Every value and file below is as the module recorded it, and this page checks none of it. Most values here have no sourced range yet, so the gate leaves them unchecked; Gate checks shows which ones the gate judged. Nothing makes a part's files again to compare them.",
  openGateChecks: "Open Gate checks",
  changedTitle: "Changed since recorded",
  changedBody: (n: number) =>
    n === 1
      ? "One file of this module is not the bytes its record names. It is shown as it lies now, and marked."
      : `${String(n)} files of this module are not the bytes their record names. Each is shown as it lies now, and marked.`,
  partOf: (part: string) => `Part ${part}`,
  partRefused: "The part's record is not shown",
  geometryHash: "Geometry hash",
  record: "Result record",
  valuesTitle: "Mass properties",
  inputsTitle: "What the record took as given",
  quantity: "Quantity",
  value: "Value",
  note: "As the record says",
  libraries: "Made with",
  filesTitle: "Exported files",
  file: "File",
  kind: "What it is",
  size: "Size",
  filesDetails: "Technical details (each file's sha256 and its record)",
  valuesDetails: "Technical details (fingerprints and the exact recorded figures)",
  recordFingerprint: "Result record's sha256 and size",
  recordedAs: "Its record names",
  drawingLink: "Open this part's drawing",
  noDrawing: "No drawing of this part has been made.",
  schematicOf: (name: string) => `Schematic ${name}`,
  noImage: "The schematic is in the module as a KiCad file; no image was exported.",
  imageRefused: "The picture of the schematic is not shown",
  imageChanged: "Changed since recorded: the picture is not shown",
  imageAlt: (name: string) => `The schematic ${name}, as KiCad drew it after the run`,
  pictureMade: (version: string) =>
    `Picture made after the run from the committed schematic, by KiCad ${version}.`,
  pictureNotOfTheRun:
    "The run did not make this picture and nothing in the run was checked against it.",
  pictureCommit: "Made from the schematic at commit",
  pictureFile: "Picture",
  schematicFile: "Schematic file",
  rulesTitle: "Rules check",
  rulesNone: "The module holds no rules-check report for this schematic.",
  errors: "Errors",
  warnings: "Warnings",
  exclusions: "Exclusions",
  findingsTitle: "Findings",
  findingsCut: (shown: number, total: number) =>
    `${String(shown)} of the report's ${String(total)} findings and exclusions are listed here; the counts above are of all of them.`,
  connectionsCut: (shown: number, total: number) =>
    `The first ${String(shown)} of ${String(total)} pin connections are shown.`,
  noPinListed: "no pin listed",
  pinsNotListed: (n: number) =>
    n === 1 ? "its 1 pin is not listed here" : `its ${String(n)} pins are not listed here`,
  noFindings: "The report lists no error and no warning.",
  exclusionsTitle: "Exclusions, each with its reason",
  noExclusions: "The report lists no exclusion.",
  noReason: "No reason is recorded in the report",
  severity: "Severity",
  finding: "Finding",
  where: "Where",
  reason: "Reason",
  reportDate: "Report date",
  fixedDate:
    "a fixed date the export helper writes so the file repeats, not the time the check ran",
  tool: "Tool",
  sheets: "Sheets",
  ignoredTitle: "Checks the report says it left out",
  netlistTitle: "Netlist",
  netlistNone: "The module holds no netlist for this schematic.",
  net: "Net",
  reference: "Reference",
  pin: "Pin",
  pinFunction: "Pin function",
  pinType: "Pin type",
  netlistCounts: (nets: number, components: number) =>
    `${String(nets)} ${nets === 1 ? "net" : "nets"} joining ${String(components)} ${components === 1 ? "component" : "components"}`,
  partsTitle: "Parts list",
  partsNone: "The module holds no parts list for this schematic.",
  noPartNumber: "The parts list records no part number.",
  partNumberIn: (column: string) => `Part numbers are recorded in the column ${column}.`,
  bomTitle: "No purchasing verdict on a line of this list:",
  bomJoinedTitle: "Purchasing verdicts, example prices:",
  bomVerdict: "Verdict (example prices)",
  bomImportVat: "Import VAT",
  bomCustoms: "Customs",
  bomShipsFrom: "Ships from",
  bomLine: "Line of the plan",
  bomPartNumber: "Part number",
  bomNotChosen: "part number not chosen",
  bomNotCompared:
    "not compared: the sheet's entry states no part number, so the verdict is of the sheet's " +
    "figures for the line's node",
  bomMoreLines: (shown: number, total: number) =>
    `The first ${String(shown)} of ${String(total)} lines of the check joined to no line of ` +
    "this list are listed.",
  bomFailed: "What failed",
  bomNothingFailed: "nothing",
  bomUnmatchedTitle:
    "Lines of the bill-of-materials check that no line of this list is joined to (example prices)",
  moreRows: (shown: number, total: number) =>
    `The first ${String(shown)} of ${String(total)} lines are shown.`,
  exportRefused: "This file is not shown",
  otherFilesTitle: "Every file of this module's design",
  firmwareOf: (n: number) => `Firmware, ${String(n)} ${n === 1 ? "file" : "files"}`,
  firmwareTitle: "Firmware",
  firmwareFilesTitle: "The module's committed files",
  simulationTitle: (file: string) => `Simulation record ${file}`,
  simulationRefused: "This simulation record is not read",
  simulator: "Simulated by",
  simulatedProgram: "Program simulated (ELF sha256)",
  criterion: "Criterion",
  noName: "(no name)",
  met: "Met",
  result: "Result, as recorded",
  metYes: "Met",
  metNo: "Not met",
  metWorded: (worded: string) => `As worded: ${worded}`,
  resultCut: "The record's text is longer; this is its start.",
  noCriteria: "The record words no criterion.",
  moreCriteria: (shown: number, total: number) =>
    `The first ${String(shown)} of ${String(total)} criteria are shown.`,
  noSimulation:
    "No file here was read as a simulation record. One is read from a JSON file at the top of the module's folder, of 1 MiB at most, that names the simulated program's sha256 in its own field elf_sha256.",
  imageTitle: "Firmware image",
  imageNone: "No image was built",
  imageSame: "Rebuilt, the same bytes as the simulated image",
  imageDiffers: "Rebuilt, differs from the simulated image",
  imageNoSimulation:
    "Rebuilt; no simulation record of the module names one image to compare it with",
  imageNotServed: "The firmware image is not served",
  imageChangedTitle: "Changed since recorded: the firmware image is not served",
  imageNoneBody:
    "A person builds it after the run with python -m physgate.build.firmware; the run committed no built program.",
  imageMade: "Built after the run from the module's committed files; the run did not make it.",
  elfFile: "ELF",
  hexFile: "HEX",
  builtFrom: "Built from the module at commit",
  environment: "PlatformIO environment",
  toolchain: "Toolchain",
} as const;

/** What is said of a served firmware image, by whether it is the simulated one. */
export function imageWords(simulated: string | null): string {
  if (simulated === "same") return DESIGN_FILES_COPY.imageSame;
  if (simulated === "differs") return DESIGN_FILES_COPY.imageDiffers;
  if (simulated === "none") return DESIGN_FILES_COPY.imageNoSimulation;
  return simulated === null ? DESIGN_FILES_COPY.imageNoSimulation : spaced(simulated);
}

/** A criterion's met as the record words it: met, not met, or the record's own value. */
export function metWords(met: boolean | null, worded: string): string {
  if (met === true) return DESIGN_FILES_COPY.metYes;
  if (met === false) return DESIGN_FILES_COPY.metNo;
  return DESIGN_FILES_COPY.metWorded(worded);
}

/** A verdict of the bill-of-materials check in words; another word is shown as written. */
const BOM_VERDICTS: Readonly<Record<string, string>> = {
  passes: "Passes",
  incomplete: "Incomplete",
  fails: "Fails",
};

/** An import VAT or customs flag in words; another word is shown as written. */
const BOM_FLAGS: Readonly<Record<string, string>> = {
  flagged: "Flagged",
  "not flagged": "Not flagged",
  unknown: "Unknown",
};

/** The region a part ships from in words; another word is shown as written. */
const BOM_REGIONS: Readonly<Record<string, string>> = {
  norway: "Norway",
  eea: "EEA",
  non_eea: "Outside the EEA",
  unknown: "Unknown",
};

/** Why a line of a parts list carries no verdict; another word is shown as written. */
const BOM_ROW_STATES: Readonly<Record<string, string>> = {
  no_part_number: "No part number on this line",
  no_line: "No line of the check has this part number",
  ambiguous: "Two lines of the check have this part number",
};

function worded(words: Readonly<Record<string, string>>, word: string): string {
  return Object.hasOwn(words, word) ? (words[word] ?? word) : word;
}

export function bomVerdict(word: string): string {
  return worded(BOM_VERDICTS, word);
}

export function bomFlag(word: string): string {
  return worded(BOM_FLAGS, word);
}

export function bomRegion(word: string): string {
  return worded(BOM_REGIONS, word);
}

export function bomRowState(word: string): string {
  return worded(BOM_ROW_STATES, word);
}

/** What a file is, by the end of its name; another file reads "Other file". */
export function fileKind(file: string): string {
  const kinds: readonly (readonly [string, string])[] = [
    [".step", "STEP model"],
    [".stl", "STL mesh"],
    [".kicad_sch", "Schematic, a KiCad file"],
    [".erc.json", "Rules-check report"],
    [".net", "Netlist"],
    [".csv", "Parts list"],
    [".svg", "Image of the schematic"],
    [".pdf", "PDF"],
    [".elf", "Firmware image, ELF"],
    [".hex", "Firmware image, Intel HEX"],
    [".cpp", "C++ source"],
    [".c", "C source"],
    [".h", "C/C++ header"],
    ["platformio.ini", "PlatformIO project"],
  ];
  return kinds.find(([end]) => file.endsWith(end))?.[1] ?? "Other file";
}

/**
 * How a file stands against its record. Only ``matches`` reads as the recorded file; where two
 * records name other bytes for it, neither is believed.
 */
export function standingWords(state: string): string {
  const known: Readonly<Record<string, string>> = {
    matches: "Matches its record",
    changed: "Changed since recorded",
    conflict: "Its records disagree",
    not_recorded: "No record names its bytes",
    missing: "Missing: its record names it",
    not_in_merge_commit: "Not in the merge commit",
    refused: "Not read",
  };
  return known[state] ?? spaced(state);
}

/** A quantity's name as a person reads it; another reads as written, spaced. */
export const QUANTITY_NAMES: Readonly<Record<string, string>> = {
  mass: "Mass",
  volume: "Volume",
  centre_of_mass: "Centre of mass",
  inertia: "Inertia",
  "bounding_box.low_corner": "Bounding box, low corner",
  "bounding_box.high_corner": "Bounding box, high corner",
  density: "Density",
};

/** A name the screen has no words for, with its underscores and dots as spaces. */
export function spaced(name: string): string {
  const words = name.replaceAll("_", " ").replaceAll(".", ", ").trim();
  return words === "" ? name : words.charAt(0).toUpperCase() + words.slice(1);
}
