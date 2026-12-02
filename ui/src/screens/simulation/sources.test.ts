/**
 * What the Simulation screen's sources may not hold, read from the sources themselves: no
 * what-if outside the what-if section's own files, nothing that acts, no number the record lacks
 * and no value rounded. Each rule has a planted example it must find, built at run time so this
 * file does not hold one itself.
 */
import { describe, expect, it } from "vitest";

import { files, isTest, type SourceFile } from "../../rules/scan";

const j = (...parts: string[]) => parts.join("");

/** The what-if section's folder and its words: the one place of the screen a what-if is drawn. */
const WHAT_IF_FOLDER = "screens/simulation/whatif/";
const WHAT_IF_WORDS = "words/whatif.ts";

/** The screen's own files and its words, not their tests. */
const SCREEN: readonly SourceFile[] = files().filter(
  (f) =>
    !isTest(f.path) &&
    (f.path.startsWith("screens/simulation/") ||
      f.path === "words/series.ts" ||
      f.path === WHAT_IF_WORDS),
);

/** The what-if section's own files. */
const SECTION: readonly SourceFile[] = SCREEN.filter(
  (f) => f.path.startsWith(WHAT_IF_FOLDER) || f.path === WHAT_IF_WORDS,
);

/** Everything else: the picker, the records, the table, their model and their words. */
const RECORDS: readonly SourceFile[] = SCREEN.filter((f) => !SECTION.includes(f));

/** A what-if element or a dashed series: held out of every file but the what-if section's. */
const NO_WHAT_IF: readonly RegExp[] = [
  new RegExp(j("WhatIf", "Marker")),
  new RegExp(j("what", "If")),
  new RegExp(j('kind="what', 'if"')),
  new RegExp(j("pg-what", "if")),
  new RegExp(j("flask", "-conical")),
  /\bdash\s*:/,
  new RegExp(j("State", "Banner")),
];

/** A control that runs or writes: held out of every file of the screen, the section's too. */
const NOTHING_ACTS: readonly RegExp[] = [
  new RegExp(j('variant="', 'act"')),
  new RegExp(j('variant="', 'reject"')),
  new RegExp(j("Run ", "as")),
  new RegExp(j("post", "Action")),
];

/** A value rounded, or a number worked out over the samples. */
const NO_NUMBER_BORN_HERE: readonly RegExp[] = [
  new RegExp(j("to", "Fixed")),
  new RegExp(j("to", "Precision")),
  new RegExp(j("Math", "\\.(round|floor|ceil|min|max|trunc)")),
  new RegExp(j("Intl", "\\.NumberFormat")),
  new RegExp(j("rounded", "Label")),
  new RegExp(j("decimals", "=")),
  new RegExp(j("interpol", "at"), "i"),
];

/** Words that say more than the record does. */
const NO_CLAIM: readonly RegExp[] = [
  new RegExp(j("over", "shoot"), "i"),
  new RegExp(j("set", "tl"), "i"),
  new RegExp(j("rise", " time"), "i"),
  new RegExp(j("within ", "rating"), "i"),
  new RegExp(j("veri", "fied"), "i"),
  new RegExp(j("re", "-run"), "i"),
];

/** The one sentence that may say "re-run": that the harness did not. */
const PROVENANCE = j("The harness did not ", "re", "-run that code to confirm the curve.");

function found(
  rules: readonly RegExp[],
  text: (f: SourceFile) => string = (f) => f.text,
  among: readonly SourceFile[] = SCREEN,
) {
  return among.flatMap((f) =>
    rules.filter((rule) => rule.test(text(f))).map((rule) => `${f.path}: ${String(rule)}`),
  );
}

describe("the Simulation screen's sources", () => {
  it("are found", () => {
    expect(SCREEN.map((f) => f.path)).toEqual(
      expect.arrayContaining([
        "screens/simulation/Simulation.tsx",
        "screens/simulation/model.ts",
        "screens/simulation/toolViews.ts",
        "words/series.ts",
      ]),
    );
    expect(SECTION.map((f) => f.path)).toEqual(
      expect.arrayContaining([`${WHAT_IF_FOLDER}WhatIfSection.tsx`, WHAT_IF_WORDS]),
    );
    expect(RECORDS.length + SECTION.length).toBe(SCREEN.length);
  });

  it("hold no what-if element and no dashed series outside the what-if section's own files", () => {
    expect(found(NO_WHAT_IF, undefined, RECORDS)).toEqual([]);
    // The picker and the record views are among the files held to it, and the section is where
    // the what-if is: the rule finds it there, so it would find it anywhere else.
    expect(RECORDS.map((f) => f.path)).toEqual(
      expect.arrayContaining([
        "screens/simulation/Simulation.tsx",
        "screens/simulation/ScenarioPicker.tsx",
        "screens/simulation/RecordView.tsx",
        "screens/simulation/BoundTable.tsx",
        "screens/simulation/model.ts",
        "screens/simulation/simulation.css",
        "words/series.ts",
      ]),
    );
    expect(found(NO_WHAT_IF, undefined, SECTION)).not.toEqual([]);
  });

  it("hold no control that runs or writes, the what-if section's files included", () => {
    expect(found(NOTHING_ACTS)).toEqual([]);
  });

  it("round no value and work out no number over the samples", () => {
    expect(found(NO_NUMBER_BORN_HERE)).toEqual([]);
  });

  it("claim nothing the record does not say, but that the harness did not re-run its code", () => {
    expect(found(NO_CLAIM, (f) => f.text.replace(PROVENANCE, ""))).toEqual([]);
    expect(SCREEN.find((f) => f.path === "words/series.ts")?.text).toContain(PROVENANCE);
  });

  it("would find each kind", () => {
    const planted = [
      j("<", "WhatIf", "Marker />"),
      j("what", "If: true"),
      j('<StateBanner kind="what', 'if" />'),
      j('<Button variant="', 'act" label="Run as a new run…" />'),
      j('<Button variant="', 'reject" label="Set aside…" />'),
      j("post", "Action(path, body, guard)"),
      j('icon="flask', '-conical"'),
      j("dash", ": [6, 4]"),
      j("value.to", "Fixed(2)"),
      j("Math", ".max(...values)"),
      j("new Intl", ".NumberFormat()"),
      j("rounded", "Label(v, 2)"),
      j("linear interpol", "ation"),
      j("settles in 38 ms with 4 % over", "shoot"),
      j("rise", " time"),
      j("within ", "rating"),
      j("veri", "fied by a re", "-run"),
    ];
    const all = [...NO_WHAT_IF, ...NOTHING_ACTS, ...NO_NUMBER_BORN_HERE, ...NO_CLAIM];
    for (const text of planted)
      expect(
        all.some((rule) => rule.test(text)),
        text,
      ).toBe(true);
  });
});
