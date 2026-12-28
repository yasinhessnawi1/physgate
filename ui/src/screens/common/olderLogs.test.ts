/**
 * Every run log recorded in the harness's own tests is read, none refused, and a run in which no
 * fixed rule decided says nothing of a rule and holds no unapproved module.
 */
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { runEvent } from "../../api/events";
import { ledgerLine } from "../../api/records";
import { foldLedger, stateWords } from "../run-records/ledgerRows";
import { runEnd } from "../home/runEnd";
import { rowsOf } from "./rows";

const TESTS = resolve(process.cwd(), "../tests");
const MODELS = { roleModels: {}, decompositionModel: null, reviewerModels: {} };

/** The log's lines, or ``null`` for a file of another kind (a queue, a journal, a transcript). */
function runLog(path: string): readonly Record<string, unknown>[] | null {
  const [first = "", ...rest] = readFileSync(path, "utf8").split("\n").filter(Boolean);
  if (!first.includes('"run_started"')) return null;
  return [first, ...rest].map((line) => JSON.parse(line) as Record<string, unknown>);
}

const LOGS = readdirSync(TESTS, { recursive: true, encoding: "utf8" })
  .filter((name) => name.endsWith(".jsonl"))
  .flatMap((name) => {
    const lines = runLog(resolve(TESTS, name));
    return lines === null ? [] : [{ name, lines }];
  });

describe("the run logs recorded before", () => {
  it("are found", () => {
    expect(LOGS.length).toBeGreaterThan(10);
  });

  it.each(LOGS.map((l) => [l.name, l.lines] as const))("%s", (_name, lines) => {
    const events = lines.map(runEvent);
    const rows = rowsOf(events, MODELS);
    expect(rows.length).toBeGreaterThan(0);
    if (lines.some((l) => l.kind === "rule_applied")) return;
    for (const row of rows) expect(`${row.sentence} ${row.meta}`).not.toContain("fixed rule");
    expect(runEnd(events, 0, { owner: false, modules: [] }).unapproved).toBeUndefined();
  });
});

/** Each recorded run that kept its task ledger beside its log. */
const LEDGERS = LOGS.flatMap(({ name, lines }) => {
  const path = resolve(TESTS, name.replace(/events\.jsonl$/, "ledger.jsonl"));
  if (!name.endsWith("events.jsonl") || !existsSync(path)) return [];
  const ledger = readFileSync(path, "utf8")
    .split("\n")
    .filter(Boolean)
    .map((line) => ledgerLine(JSON.parse(line)));
  return [{ name, events: lines.map(runEvent), ledger }];
});

describe("the task ledgers recorded before", () => {
  it("are found", () => {
    expect(LEDGERS.length).toBeGreaterThan(3);
  });

  it.each(LEDGERS.map((l) => [l.name, l] as const))("%s", (_name, { events, ledger }) => {
    const rows = foldLedger(ledger, { events, status: null, queue: null, budget: null });
    // Every line is in one row's history, and a line without the newer fields claims none of them.
    expect(rows.flatMap((r) => r.history).length).toBe(ledger.length);
    for (const row of rows) {
      expect(row.history.every((h) => h.line.reopenedBy === null)).toBe(true);
      expect(row.refused).toBeNull();
      expect(row.restarts).toBe(0);
      expect(stateWords(row.state)).not.toMatch(/done again|which stands|usage limit/);
    }
  });
});
