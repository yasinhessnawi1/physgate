/**
 * A run in which fixed rules decide and no person does. The log is one the harness's own loop
 * wrote: a module its review refused on every try is started again twice, then accepted by a rule
 * with its review not passed. The run never reads as plainly complete, each act of a rule has a
 * row that names the rule, and none is told as a person's. A Python test reads the same file with
 * the harness's own counts.
 */
import { describe, expect, it } from "vitest";

import {
  type RunEvent,
  runEvent,
  ruleTookEffect,
  RULES_SIGN_AS,
  unapprovedModules,
} from "../../api/events";
import type { ModuleCompletion, RunStatus } from "../../api/run";
import served from "../../api/served/events-level5.json";
import { endSentence, standingOf } from "../../words/standing";
import { runEnd, runEndWords } from "../home/runEnd";
import { rowsOf, subtaskNames, subtaskRoles, taskNames } from "./rows";

const LOG = served.map(runEvent);
const MODELS = { roleModels: {}, decompositionModel: null, reviewerModels: {} };
const HELD = "s2-b812bb";

const NO_OWNER: RunStatus["completion"] = { owner: false, modules: [] };
const complete = (subtask: string): ModuleCompletion => ({
  subtask,
  sizing: false,
  state: "complete",
  open: [],
});
const ALL_COMPLETE: RunStatus["completion"] = {
  owner: true,
  modules: ["s1", HELD, "s3"].map(complete),
};
const DONE = { kind: "done", halted: null, owedHalt: null } as unknown as RunStatus;

/** The log with each line passed through ``change``; ``null`` leaves a line out. */
const changed = (change: (e: RunEvent) => RunEvent | null) =>
  LOG.flatMap((e) => {
    const now = change(e);
    return now === null ? [] : [now];
  });
const sentences = (events: readonly RunEvent[]) =>
  rowsOf(events, MODELS).map((r) => `${r.sentence} ${r.meta}`);

describe("the modules a rule accepted with no review that passed", () => {
  it("are counted as the harness counts them", () => {
    expect(unapprovedModules(LOG)).toEqual([HELD]);
  });

  it("are not counted where the rule's module never came into the design", () => {
    const log = changed((e) => (e.kind === "merged" && e.subtask === HELD ? null : e));
    expect(unapprovedModules(log)).toEqual([]);
  });

  it("are not counted where the decision taken is another's: a person's, or another rule's", () => {
    const signed = changed((e) =>
      e.kind === "decision_taken" ? { ...e, resolvedBy: "A Person" } : e,
    );
    expect(unapprovedModules(signed)).toEqual([]);
    const other = changed((e) => (e.kind === "decision_taken" ? { ...e, verb: "reject" } : e));
    expect(unapprovedModules(other)).toEqual([]);
    const none = changed((e) => (e.kind === "decision_taken" ? null : e));
    expect(unapprovedModules(none)).toEqual([]);
  });
});

describe("whether a rule's line took effect", () => {
  it("is held to the decision's own verb, not to who signed it alone", () => {
    const chose = changed((e) => (e.kind === "decision_taken" ? { ...e, verb: "choose" } : e));
    expect(unapprovedModules(chose)).toEqual([]);
  });

  it("is held to the position chosen: a choice of another one was not this rule's", () => {
    const at = { seq: 900, ts: "2026-12-01T12:00:00.000000Z" };
    const item = { item_id: "c1", subtask_id: null, verb: "choose" };
    const rule = runEvent({
      ...at,
      ...item,
      kind: "rule_applied",
      rule: "contract_producer",
      position: "producer",
      detail: "kept",
    });
    if (rule.kind !== "rule_applied") throw new Error("a rule's line");
    const chose = (position: string) =>
      runEvent({
        ...at,
        ...item,
        kind: "decision_taken",
        position,
        note: null,
        resolved_by: RULES_SIGN_AS,
        acts: true,
        why_not: null,
      });
    expect(ruleTookEffect([rule, chose("producer")], rule)).toBe(true);
    expect(ruleTookEffect([rule, chose("consumer")], rule)).toBe(false);
  });

  it("a rejection must name the rule: one that names another rule was not this one's", () => {
    const first = LOG.find((e) => e.kind === "rule_applied" && e.rule === "ended_to_restart");
    if (first?.kind !== "rule_applied") throw new Error("the log holds a rule's rejection");
    expect(ruleTookEffect(LOG, first)).toBe(true);
    const other = changed((e) =>
      e.kind === "decision_taken" && e.itemId === first.itemId
        ? { ...e, note: "level 5 rule: ended_unmerged" }
        : e,
    );
    expect(ruleTookEffect(other, first)).toBe(false);
  });
});

describe("the end of a run that holds an unapproved module", () => {
  it("is never plainly complete: the sentence, the badge and the list say how many and which", () => {
    const end = runEnd(LOG, 0, ALL_COMPLETE);
    expect(end.kind).toBe("complete");
    expect(endSentence(end)).toBe(
      "Complete with 1 unapproved module: s2. A fixed rule of the run accepted it although its " +
        "review did not pass; no person decided that.",
    );
    expect(standingOf(DONE, end).word).toBe("Complete, 1 unapproved");
    expect(runEndWords(end)).toBe("Complete · 1 unapproved module: s2");
  });

  it("a drawing or a parts line that waits beside it keeps the run from Complete, as before", () => {
    for (const waits of [
      { drawings: 1, partsLines: 0 },
      { drawings: 0, partsLines: 1 },
    ]) {
      const end = runEnd(LOG, 1, ALL_COMPLETE, null, null, waits);
      expect(standingOf(DONE, end).word).toBe("Ended");
      expect(endSentence(end)).toMatch(
        /^Ended with 1 decision still waiting for a person\. It holds 1 unapproved module: s2\./,
      );
    }
  });

  it("names it where every task merged and no module declares completion", () => {
    const end = runEnd(LOG, 0, NO_OWNER);
    expect(end.kind).toBe("all-merged");
    expect(endSentence(end)).toContain("It holds 1 unapproved module: s2.");
    expect(runEndWords(end)).toContain("1 unapproved module");
  });

  it("names it on every other end too, one that ended with a task never started among them", () => {
    const end = runEnd(LOG, 2, NO_OWNER);
    expect(end.kind).toBe("ended");
    expect(endSentence(end)).toContain("It holds 1 unapproved module: s2.");
    const unrun = {
      ...DONE,
      kind: "unrun",
      neverRan: [{ subtask: "s9", why: "held", ranWithout: [] }],
    } as unknown as RunStatus;
    expect(standingOf(unrun, end).sentence).toContain("1 unapproved module: s2");
  });

  it("a run that holds none reads as it did", () => {
    const log = changed((e) => (e.kind === "rule_applied" ? null : e));
    const end = runEnd(log, 0, ALL_COMPLETE);
    expect(endSentence(end)).toBe("Complete: every module is declared complete.");
    expect(standingOf(DONE, end).word).toBe("Complete");
    expect(runEndWords(end)).toBe("Complete");
  });
});

describe("the timeline of a run in which rules decide", () => {
  it("has a row for each rule, which names the rule as the one that acted", () => {
    const rules = rowsOf(LOG, MODELS).filter((r) => r.meta === "fixed rule");
    const task = LOG.find((e) => e.kind === "subtask_planned" && e.subtask === "s2");
    const role = task?.kind === "subtask_planned" ? task.role : "";
    expect(role).not.toBe("");
    expect(rules.map((r) => r.sentence)).toEqual([
      `A fixed rule ended the ${role} task 2 with nothing accepted, so that it can be started again`,
      `A fixed rule ended the ${role} task 2 (restart 1) with nothing accepted, so that it can be started again`,
      `A fixed rule accepted the last try of the ${role} task 2 (restart 2) into the design ` +
        "although its review did not pass: this module is unapproved",
    ]);
  });

  it("tells no rule's act as a person's: set aside, ended, or decided", () => {
    const log = changed((e) => (e.kind === "subtask_restarted" ? { ...e, by: RULES_SIGN_AS } : e));
    for (const said of sentences(log)) expect(said).not.toMatch(/\bperson\b/i);
    expect(
      sentences(log).filter((s) => s.includes("fixed rule of the run's decision")),
    ).toHaveLength(2);
    expect(sentences(log).join("\n")).toContain("by a fixed rule of the run: restart 1");
  });

  it("a rule's decision has one row, the rule's own", () => {
    expect(sentences(LOG).filter((s) => s.startsWith("The run took"))).toEqual([]);
  });

  it("an item no one has decided yet is not said to be a person's to decide", () => {
    const first = LOG.findIndex((e) => e.kind === "escalated");
    const said = sentences(LOG.slice(0, first + 1)).at(-1);
    expect(said).toContain("Set aside for a decision.");
    expect(said).not.toContain("person");
  });

  it("before the decision is taken, a rule's line does not say that it acted", () => {
    const first = LOG.findIndex((e) => e.kind === "rule_applied");
    const cut = LOG.slice(0, first + 1);
    const last = rowsOf(cut, MODELS).at(-1)?.sentence;
    expect(last).toBe(
      "A fixed rule of the run was due to decide here, and its decision was not taken",
    );
  });

  it("before the decision is taken, no row says that a rule decided the item", () => {
    const first = LOG.findIndex((e) => e.kind === "rule_applied");
    const said = sentences(LOG.slice(0, first + 1));
    expect(said.filter((s) => s.startsWith("Set aside"))).toEqual([
      expect.stringMatching(/^Set aside for a decision\. /),
    ]);
    expect(said.filter((s) => s.includes("fixed rule of the run made"))).toEqual([]);
  });

  it("an item sent to be decided names the queue until someone has decided it", () => {
    const raised = runEvent({
      seq: 900,
      ts: "2026-12-01T12:00:00.000000Z",
      kind: "contract_item_raised",
      item_id: "c1",
    });
    expect(rowsOf([...LOG, raised], MODELS).at(-1)?.sentence).toBe(
      "A failed contract between design areas was sent to the decision queue",
    );
  });

  it("a person's own decision in it is still told as a person's", () => {
    const signed = changed((e) =>
      e.kind === "rule_applied"
        ? null
        : e.kind === "decision_taken"
          ? { ...e, resolvedBy: "A Person" }
          : e,
    );
    const said = sentences(signed).join("\n");
    expect(said).toContain("as a person's decision ordered");
    expect(said).toContain("Set aside for a person to decide.");
    expect(said).toContain("decided by A Person");
  });
});

describe("a module started again", () => {
  it("keeps its name and its role, beside the one it took the place of", () => {
    expect([...taskNames(LOG).keys()]).toEqual(["s1", "s2", "s2-eaab70", HELD, "s3"]);
    expect(subtaskNames(LOG).get(HELD)).toBe("Subtask 2 (restart 2)");
    expect(subtaskRoles(LOG)[HELD]).toBe(subtaskRoles(LOG).s2);
  });

  it("no row names a task by its raw id", () => {
    for (const said of sentences(LOG)) expect(said).not.toMatch(/s2-[0-9a-f]{6}/);
  });

  it("counts once, and only when the last one that took its place is in the design", () => {
    expect(runEnd(LOG, 0, NO_OWNER).kind).toBe("all-merged");
    const without = changed((e) => (e.kind === "merged" && e.subtask === HELD ? null : e));
    const end = runEnd(without, 0, NO_OWNER);
    expect(end.kind === "ended" ? [end.merged, end.planned] : null).toEqual([2, 3]);
  });
});

describe("a person's decision that does not act", () => {
  const decision = (over: object) =>
    runEvent({
      seq: 900,
      ts: "2026-12-01T12:00:00.000000Z",
      kind: "decision_taken",
      subtask_id: "s1",
      item_id: "i1",
      verb: "approve",
      note: null,
      resolved_by: "A Person",
      acts: false,
      ...over,
    });
  const said = (over: object) => rowsOf([...LOG, decision(over)], MODELS).at(-1)?.sentence;

  it("says that it waits for the operator, where it is held and acts once confirmed", () => {
    const held = said({ why_not: "held_os_layer_off" });
    expect(held).toContain("; it is held, and counts only once the operator confirms it");
    expect(held).not.toContain("recorded only");
  });

  it("says that it is recorded only for every other reason, and on a line that gives none", () => {
    for (const over of [{ why_not: "scan_hit" }, { why_not: null }, {}])
      expect(said(over)).toMatch(/; it is recorded only$/);
  });

  it("says neither of one that acts, the confirmed one among them", () => {
    expect(said({ acts: true, why_not: null })).toMatch(/to approve$/);
  });
});

describe("a module left out of the design where rules decide", () => {
  const LEFT = {
    ...DONE,
    completeExcept: [{ subtask: "s2", restartable: true }],
  } as unknown as RunStatus;
  const first = LOG.findIndex((e) => e.kind === "subtask_restarted");
  const cut = LOG.slice(0, first);

  it("may be started again, and no person is said to do it", () => {
    const said = standingOf(LEFT, runEnd(cut, 0, NO_OWNER));
    expect(said.detail).toContain("the s2 module, which may be started again.");
    expect(`${said.sentence ?? ""} ${said.detail ?? ""}`).not.toMatch(/\bperson\b/);
  });

  it("the same of sizing's first pass", () => {
    const owed = { ...LEFT, kind: "restart_owed" } as unknown as RunStatus;
    const said = standingOf(owed, runEnd(cut, 0, NO_OWNER));
    expect(said.sentence).toContain("That pass may be started again.");
    expect(`${said.sentence ?? ""} ${said.detail ?? ""}`).not.toMatch(/\bperson\b/);
  });
});

describe("the lines a person needs besides", () => {
  const at = { seq: 900, ts: "2026-12-01T12:00:00.000000Z" };
  it.each([
    [
      { ...at, kind: "halted", reason: "usage_limit", detail: "resets soon" },
      "Waiting for the usage limit to reset; a resume after it goes on",
    ],
    [{ ...at, kind: "resumed", subtask_id: "s1" }, /^The run went on again, with the .* task 1$/],
    [
      { ...at, kind: "incident", subtask_id: null, cause: "merge_conflict", detail: "two hands" },
      "The harness recorded an incident: merge conflict",
    ],
  ])("%o has a row", (line, says) => {
    const row = rowsOf([...LOG, runEvent(line)], MODELS).at(-1);
    if (typeof says === "string") expect(row?.sentence).toBe(says);
    else expect(row?.sentence).toMatch(says);
    if ("detail" in line) expect(row?.more).toBe(line.detail);
  });
});
