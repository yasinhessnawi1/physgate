/**
 * Why a run ended is said first: a whole design the gate refused, a plan its review did not pass,
 * a first sizing pass that must be started again. None of the three reads as waiting or as going.
 */
import { describe, expect, it } from "vitest";

import { type RunEvent, runEvent } from "../../api/events";
import { type RunStatus, runStatus } from "../../api/run";
import served from "../../api/served/status-ended-with-integration-item.json";
import { phaseOf, silentTooLong, standingOf } from "../../words/standing";
import { recordedEnd, runEnd, runEndWords } from "../home/runEnd";

const at = (seq: number) => ({ seq, ts: `2026-12-01T12:00:0${String(seq)}.000000Z` });
const GATE_FAILED: RunEvent = {
  ...at(3),
  kind: "integration_gate_ran",
  verdict: "fail",
  mode: "on",
};

const BASE = runStatus(served);
const status = (over: Partial<RunStatus>): RunStatus => ({ ...BASE, signaturesOwed: [], ...over });

describe("a run that only records decisions", () => {
  const recorded = status({ kind: "escalated", acts: false });

  it("says first that the whole design did not pass the gate", () => {
    const end = runEnd([GATE_FAILED], 1, recorded.completion, recordedEnd(recorded));
    const said = standingOf(recorded, end);
    expect(said.sentence).toBe(
      "Ended: the whole-design gate did not pass. This run recorded its decisions and acted on " +
        "none, so nothing waits for you.",
    );
    expect(runEndWords(end)).toContain("the whole-design gate did not pass");
  });

  it("says first that the plan did not pass its review, and that nothing was started", () => {
    const review = runEvent({ ...at(1), kind: "design_review_ran", held_item: "r-plan" });
    const end = runEnd([review], 1, recorded.completion, recordedEnd(recorded));
    expect(standingOf(recorded, end).sentence).toContain(
      "Ended: the plan did not pass its review, and no design task was started. ",
    );
    expect(runEndWords(end)).toContain("the plan did not pass its review");
  });

  it("does not give the gate as the reason where it only watched, or its mode is not known", () => {
    for (const mode of ["observe", "a later mode"]) {
      const watched: RunEvent = { ...GATE_FAILED, mode };
      const end = runEnd([watched], 1, recorded.completion, recordedEnd(recorded));
      expect(standingOf(recorded, end).sentence).toMatch(/^Ended: this run recorded its decisions/);
      expect(runEndWords(end)).toMatch(/^Ended · decisions recorded/);
    }
  });

  it("does not say that nothing was started once a decision that acts let the plan go", () => {
    const review = runEvent({ ...at(1), kind: "design_review_ran", held_item: "r-plan" });
    const decided = (acts: boolean) =>
      runEvent({
        ...at(2),
        kind: "decision_taken",
        subtask_id: null,
        item_id: "r-plan",
        verb: "approve",
        note: null,
        resolved_by: "A Person",
        acts,
        why_not: acts ? null : "record_only_source",
      });
    const said = (acts: boolean) =>
      standingOf(
        recorded,
        runEnd([review, decided(acts)], 0, recorded.completion, recordedEnd(recorded)),
      ).sentence;
    expect(said(false)).toContain("no design task was started");
    expect(said(true)).not.toContain("no design task was started");
  });

  it("says neither where the log holds neither", () => {
    const passed = runEvent({ ...at(1), kind: "design_review_ran" });
    for (const log of [[], [passed]]) {
      const end = runEnd(log, 0, recorded.completion, recordedEnd(recorded));
      expect(standingOf(recorded, end).sentence).toBe(
        "Ended: this run recorded its decisions and acted on none, so nothing waits for you.",
      );
    }
  });
});

describe("a run that acts on decisions and whose whole design failed the gate", () => {
  const failed = runStatus({ ...served, ended_on_failed_gate: true });

  it("has ended, with the failed gate named, once its item is decided and before", () => {
    expect(phaseOf(failed)).toBe("done");
    expect(standingOf(failed, null).sentence).toContain("the whole-design gate did not pass");
    const decided = runEnd([GATE_FAILED], 0, { owner: false, modules: [] });
    expect(standingOf(failed, decided).sentence).toContain("did not pass");
    const open = runEnd([GATE_FAILED], 1, failed.completion);
    expect(standingOf(failed, open).sentence).toBe(
      "Ended: the whole-design gate did not pass. 1 decision still waits for a person, and " +
        "cannot change that.",
    );
  });

  it("still waits for a person where the server says a decision can act, or says nothing", () => {
    expect(phaseOf(runStatus({ ...served, ended_on_failed_gate: false }))).toBe("waiting-person");
    expect(phaseOf(runStatus(served))).toBe("waiting-person");
  });
});

describe("a run that ended for sizing's first pass to be started again", () => {
  const owed = status({
    kind: "restart_owed",
    subtask: "budget-aaaaaa",
    completeExcept: [{ subtask: "budget-aaaaaa", restartable: true }],
  });

  it("has ended, and says what a person may do", () => {
    expect(silentTooLong(owed)).toBe(false);
    expect(phaseOf(owed)).toBe("done");
    const said = standingOf(owed, runEnd([], 0, owed.completion));
    expect(said.word).toBe("Ended");
    expect(said.sentence).toContain("sizing's first pass was rejected");
    expect(said.sentence).toContain("A person may start that pass again.");
    expect(said.detail).toBe(
      "Not in the design: the budget module, which a person may start again.",
    );
  });

  it("names no one where its log was not read, which says whether rules decide", () => {
    const said = standingOf(owed, null);
    expect(said.word).toBe("Ended");
    expect(said.sentence).toContain("That pass may be started again.");
    expect(said.detail).toBe("Not in the design: the budget module, which may be started again.");
  });
});

describe("the modules left out of an ended run's design", () => {
  it("are a sentence of their own after how the run ended", () => {
    const left = status({
      kind: "done",
      completeExcept: [{ subtask: "control-bbbbbb", restartable: false }],
    });
    expect(standingOf(left, runEnd([], 1, left.completion)).detail).toBe(
      "Ended · 1 waiting for you. Not in the design: the control module, which cannot be started again.",
    );
  });

  it("are read from the status, each with whether it may be started again", () => {
    const read = runStatus({
      ...served,
      complete_except: [
        { subtask: "control-bbbbbb", role: "control", why: "x", restartable: false, why_not: "y" },
      ],
    });
    expect(read.completeExcept).toEqual([{ subtask: "control-bbbbbb", restartable: false }]);
    expect(standingOf({ ...read, kind: "done" }, null).detail).toBe(
      "Not in the design: the control module, which cannot be started again.",
    );
  });
});
