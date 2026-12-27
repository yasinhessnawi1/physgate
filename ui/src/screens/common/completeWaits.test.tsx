// @vitest-environment happy-dom
/**
 * A finished run keeps the word "Complete" while a drawing waits for a signature or a line of the
 * parts list failed its check: no decision on either changes the run. What waits is said in the
 * same line as the word, in the badge and in the sentence, and never only behind "Details". Any
 * other open item, a module accepted without a passed review, a failed whole-design gate, or a
 * queue with an item of a kind not known here reads as it did.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { type RunEvent, runEvent } from "../../api/events";
import { queueListing, SOURCES } from "../../api/queue";
import { runStatus } from "../../api/run";
import served from "../../api/served/drawing-release-queue-open.json";
import { RunStanding } from "../../design/components/status/RunStanding";
import { standingOf } from "../../words/standing";
import type { RunRead } from "../home/data";
import { statusWords } from "../home/Home";
import { afterRunOpen, runEnd, runEndWords, waitingFor } from "../home/runEnd";
import { useChosenRun } from "./runs";

/** A finished run's log, recorded in the harness's own tests. */
const LOG_TEXT = readFileSync(
  resolve(process.cwd(), "../tests/unit/evaluation/whole/recorded_runs/finished.jsonl"),
  "utf8",
);
const LOG: readonly RunEvent[] = LOG_TEXT.split("\n")
  .filter(Boolean)
  .map((line) => runEvent(JSON.parse(line)));

type State = "complete" | "not_declared";
const servedStatus = (second: State = "complete", owner = true, superseded = {}) => ({
  next_step: { kind: "done", subtask_id: null, attempt: null, point: null },
  halted: null,
  owed_halt: null,
  completion: {
    owner,
    modules: [
      { subtask_id: "s1", sizing: false, state: "complete", open: [] },
      { subtask_id: "s2", sizing: false, state: second, open: [] },
    ],
  },
  superseded,
  acts: true,
});

/** Open items as the queue route sends them: the drawing's own answer, its source replaced. */
const { drawing, ...plain } = served.open[0] as Record<string, unknown>;
const items = (...sources: string[]) => ({
  decided: [],
  open: sources.map((source, i) => ({
    ...plain,
    ...(source === "drawing_release" ? { drawing } : {}),
    item_id: `run-1-item-${String(i)}`,
    source,
  })),
});

/** What each place says of the run: the run's own screens, Home's list and the one-line words. */
function said(
  queue: unknown,
  {
    status = servedStatus(),
    events = LOG,
  }: { status?: unknown; events?: readonly RunEvent[] } = {},
) {
  const read = runStatus(status);
  const { open } = queueListing(queue);
  const waits = afterRunOpen(open, read.superseded);
  const end = runEnd(events, waitingFor(open, read.superseded), read.completion, null, null, waits);
  const standing = standingOf(read, end);
  const home = renderToStaticMarkup(
    <>
      {statusWords({
        status: { ok: true, value: read },
        events: { ok: true, value: events },
        queue: { ok: true, value: { open, decided: [] } },
      } as unknown as RunRead)}
    </>,
  );
  return { ...standing, line: runEndWords(end), home };
}

const DRAWING = "drawing_release";
const LINE = "bom_line";
const ONE_DRAWING = "a drawing waits for a signature";
const ONE_LINE = "a line of the parts list failed its check";

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

describe("a finished run stays Complete while only a drawing or a parts line is open", () => {
  it.each([
    [[DRAWING], ONE_DRAWING],
    [[LINE], ONE_LINE],
    [[DRAWING, DRAWING], "2 drawings wait for a signature"],
    [[LINE, LINE, LINE], "3 lines of the parts list failed their check"],
    [[LINE, DRAWING], `${ONE_DRAWING}, and ${ONE_LINE}`],
    [
      [DRAWING, LINE, DRAWING, LINE],
      "2 drawings wait for a signature, and 2 lines of the parts list failed their check",
    ],
  ])("%j: %s", (sources, waits) => {
    const s = said(items(...sources));
    expect(s.word).toBe(`Complete · ${waits}`);
    expect(s.sentence).toBe(`Complete: every module is declared complete; ${waits}.`);
    expect(s.line).toBe(`Complete · ${waits}`);
    expect(s.detail).toBeNull();
  });

  it("Home's list and the run's own screens show it in the open, in the badge and the sentence", () => {
    const s = said(served);
    const own = renderToStaticMarkup(<RunStanding standing={s} />);
    for (const html of [s.home, own]) {
      expect(html).not.toContain("<details");
      expect(html.split(ONE_DRAWING)).toHaveLength(3);
      expect(html.replace(/<[^>]*>/g, "")).toContain(`Complete · ${ONE_DRAWING}`);
    }
  });

  it("with nothing open it says what it always said", () => {
    const s = said(items());
    expect([s.word, s.sentence, s.line]).toEqual([
      "Complete",
      "Complete: every module is declared complete.",
      "Complete",
    ]);
  });

  it("both kinds stay in the queue's own count", () => {
    expect(waitingFor(queueListing(items(DRAWING, LINE)).open, {})).toBe(2);
  });
});

describe("nothing else keeps the word", () => {
  const ENDED = "Ended with 1 decision still waiting for a person.";

  it.each(SOURCES.filter((s) => s !== DRAWING && s !== LINE))(
    "an open item from %s, alone or beside the two, counts against Complete",
    (source) => {
      const open = (...sources: string[]) => {
        const listed = queueListing(items(...sources.map(() => DRAWING))).open.map((item, i) => ({
          ...item,
          source: sources[i] as typeof item.source,
        }));
        const status = runStatus(servedStatus());
        return standingOf(
          status,
          runEnd(LOG, listed.length, status.completion, null, null, afterRunOpen(listed, {})),
        );
      };
      expect([open(source).word, open(source).sentence]).toEqual(["Ended", ENDED]);
      const beside = open(DRAWING, LINE, source);
      expect(beside.word).toBe("Ended");
      expect(beside.sentence).toBe("Ended with 3 decisions still waiting for a person.");
    },
  );

  it("a queue with an item of a kind not known here is refused whole, so nothing is claimed", () => {
    expect(() => queueListing(items(DRAWING, "something_new"))).toThrow();
    const status = runStatus(servedStatus());
    const end = runEnd(LOG, null, status.completion, null, null, afterRunOpen(null, {}));
    expect(standingOf(status, end).word).toBe("Ended");
  });

  it("a queue that was not read is never made up for by what waits", () => {
    const status = runStatus(servedStatus());
    const waits = { drawings: 1, partsLines: 0 };
    expect(runEnd(LOG, null, status.completion, null, null, waits).kind).toBe("ended");
  });

  it("a module not complete", () => {
    const s = said(items(DRAWING), { status: servedStatus("not_declared") });
    expect([s.word, s.sentence]).toEqual(["Ended", ENDED]);
  });

  it("a run in which no subtask declares completion", () => {
    expect(said(items(), { status: servedStatus("complete", false) }).line).toBe(
      "All merged · gate passed",
    );
    const s = said(items(DRAWING), { status: servedStatus("complete", false) });
    expect([s.word, s.sentence]).toEqual(["Ended", ENDED]);
  });

  const gated = (verdict: string): readonly RunEvent[] => [
    ...LOG.filter((e) => e.kind !== "integration_gate_ran"),
    { seq: 9999, ts: "t", kind: "integration_gate_ran", verdict, mode: "on" },
  ];

  it.each(["fail", "something_new"])("a whole-design gate whose verdict is %s", (verdict) => {
    const s = said(items(DRAWING), { events: gated(verdict) });
    expect([s.word, s.sentence]).toEqual(["Ended", ENDED]);
  });

  it("a log with no whole-design gate has no failure of it: the run is Complete with and without", () => {
    const events = LOG.filter((e) => e.kind !== "integration_gate_ran");
    expect(events.length).toBeLessThan(LOG.length);
    expect(said(items(), { events }).word).toBe("Complete");
    expect(said(items(DRAWING), { events }).word).toBe(`Complete · ${ONE_DRAWING}`);
  });

  it("a warning of the whole-design gate is no failure: the run is Complete with and without", () => {
    expect(said(items(), { events: gated("warn") }).word).toBe("Complete");
    expect(said(items(DRAWING), { events: gated("warn") }).word).toBe(`Complete · ${ONE_DRAWING}`);
  });

  it("an end that only recorded its decisions, or that owes a sign-off", () => {
    const { completion } = runStatus(servedStatus());
    const waits = { drawings: 1, partsLines: 0 };
    expect(runEnd(LOG, 1, completion, [], null, waits).kind).toBe("ended");
    expect(runEnd(LOG, 1, completion, null, ["s1"], waits).kind).toBe("ended");
  });

  it("an item another one took the place of is counted nowhere", () => {
    const status = servedStatus("complete", true, { "run-1-item-0": "run-1-item-9" });
    const beside = said(items(DRAWING, LINE), { status });
    expect(beside.word).toBe(`Complete · ${ONE_LINE}`);
    expect(beside.home).toContain(`Complete · ${ONE_LINE}`);
    const alone = said(items(DRAWING), { status });
    expect(alone.word).toBe("Complete");
    expect(alone.home).toContain("Complete: every module is declared complete.");
  });
});

describe("the run's own screens read it from the server's answers", () => {
  const SUPERSEDED = servedStatus("complete", true, { "run-1-item-0": "run-1-item-9" });

  it.each([
    ["names what waits", servedStatus(), served, ONE_DRAWING],
    ["leaves out a superseded item", SUPERSEDED, items(DRAWING, LINE), ONE_LINE],
  ])("the chosen run's standing %s", async (_, status, queue, waits) => {
    const answers: Readonly<Record<string, string>> = {
      status: JSON.stringify(status),
      events: LOG_TEXT,
      queue: JSON.stringify(queue),
    };
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        const path = url.split("?")[0] ?? "";
        const last = path.split("/").at(-1) ?? "";
        const body =
          last === "runs"
            ? JSON.stringify({
                runs: [
                  {
                    root: 0,
                    name: "r",
                    run_id: "run-1",
                    manifest_id: "m-1",
                    gate_mode: "on",
                  },
                ],
              })
            : answers[last];
        return Promise.resolve(
          body === undefined
            ? new Response(JSON.stringify({ error: "none" }), { status: 503 })
            : new Response(body, { status: 200 }),
        );
      }),
    );
    const Shown = () => <p>{useChosenRun(new URLSearchParams("run=0/r")).standing?.word}</p>;
    const host = document.createElement("div");
    const root = createRoot(host);
    root.render(<Shown />);
    await vi.waitFor(() => {
      expect(host.textContent).toBe(`Complete · ${waits}`);
    });
    root.unmount();
  });
});
