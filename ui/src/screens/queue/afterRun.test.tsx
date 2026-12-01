// @vitest-environment happy-dom
/**
 * An item raised after its run's end that links no transcript can be approved from the page.
 *
 * A drawing's release item and a failing bill-of-materials line's item bind a file's bytes or a
 * check's verdict, which no session gave, so the server binds an approve of one that links no
 * transcript to the item's digest alone. The page mirrors that rule: approve is offered on such
 * an item, with the note it always takes. Every other item that links no transcript, and either
 * of these two where a linked transcript does not hold its seal, keeps approve disabled with the
 * words it always had.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { type ItemView, itemView } from "../../api/queue";
import { type PaletteEntry, PaletteProvider } from "../../shell/palette";
import { UNSEALED_WORDS } from "../../words/queue";
import { Decide } from "./Decide";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const DIGEST = "b".repeat(64);
const AFTER_RUN = ["drawing_release", "bom_line"] as const;

type Seal = "holds" | "tampered";

function raw(source: string, seals: readonly Seal[] = []): Record<string, unknown> {
  return {
    position: 0,
    item_sha256: DIGEST,
    open: true,
    item: {
      kind: "item",
      item_id: "run-1-BOM-0123456789abcdef",
      ts: "2026-12-01T09:00:00.000000Z",
      run_id: "run-1",
      subtask_id: "integration",
      source,
      decision_required: "For the electrical role: decide the line.",
      artefact_diff: "Line electrical.motor_driver failed its check.",
      triggering_finding: "A line of the bill of materials failed its check.",
      quantities: [],
      trajectories: seals.map((_, i) => `/r/sessions/s-${String(i)}/stdout.jsonl`),
      consequence: {
        attempt: null,
        attempt_commit: null,
        on_approve: "record_only",
        on_reject: "record_only",
        why_record_only: "source",
        confirmed_indicators: [],
        scan_hits: [],
      },
    },
    trajectories: seals.map((status, i) => ({
      link: `/r/sessions/s-${String(i)}/stdout.jsonl`,
      session_id: `s-${String(i)}`,
      status,
    })),
  };
}

let root: Root | null = null;
function mount(node: React.ReactNode): HTMLElement {
  act(() => {
    root?.unmount();
  });
  document.body.innerHTML = "";
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  act(() => {
    root?.render(node);
  });
  return host;
}

afterEach(() => {
  act(() => {
    root?.unmount();
  });
  root = null;
  document.body.innerHTML = "";
});

/** The page's decision panel over ``view``, and what it lists in the command palette. */
function decide(view: ItemView): { host: HTMLElement; listed: () => readonly PaletteEntry[] } {
  let listed: readonly PaletteEntry[] = [];
  const registry = {
    entries: [],
    register: (_: string, entries: readonly PaletteEntry[]) => {
      listed = entries;
    },
    unregister: () => undefined,
  };
  const host = mount(
    <PaletteProvider registry={registry}>
      <Decide
        view={view}
        runId="run-1"
        operator="yasin"
        holdsToken
        send={vi.fn()}
        onDecided={vi.fn()}
      />
    </PaletteProvider>,
  );
  return { host, listed: () => listed };
}

function approveButton(host: HTMLElement): HTMLButtonElement | undefined {
  return [...host.querySelectorAll<HTMLButtonElement>(".pg-queue-actions button")].find(
    (b) => !b.textContent.startsWith("Reject"),
  );
}

describe("an item raised after its run's end that links no transcript", () => {
  it.each(AFTER_RUN)("%s: approve is offered on the button and in the palette", (source) => {
    const { host, listed } = decide(itemView(raw(source)));
    const approve = approveButton(host);
    expect(approve).toBeDefined();
    expect(approve?.disabled).toBe(false);
    expect(listed().find((e) => e.id === "queue-approve")?.disabledBecause).toBeNull();
    expect(host.textContent).not.toContain(UNSEALED_WORDS.approve);
  });

  it.each(AFTER_RUN)("%s: approve opens a confirmation that takes a note, as always", (source) => {
    const { host } = decide(itemView(raw(source)));
    act(() => {
      approveButton(host)?.click();
    });
    const dialog = [...host.querySelectorAll("dialog")].find((d) => d.open);
    expect(dialog).toBeDefined();
    expect(dialog?.querySelector("textarea")).not.toBeNull();
  });

  it.each(AFTER_RUN)(
    "%s: a linked transcript that does not hold its seal still disables approve",
    (source) => {
      const { host, listed } = decide(itemView(raw(source, ["tampered"])));
      expect(approveButton(host)?.disabled).toBe(true);
      expect(listed().find((e) => e.id === "queue-approve")?.disabledBecause).toBe(
        UNSEALED_WORDS.approve,
      );
    },
  );
});

describe("every other item that links no transcript", () => {
  it.each(["review_unavailable", "sign_off", "gate_escalation"])(
    "%s: approve stays disabled with the words it always had",
    (source) => {
      const { host, listed } = decide(itemView(raw(source)));
      expect(approveButton(host)?.disabled).toBe(true);
      expect(host.textContent).toContain(UNSEALED_WORDS.approve);
      expect(listed().find((e) => e.id === "queue-approve")?.disabledBecause).toBe(
        UNSEALED_WORDS.approve,
      );
    },
  );
});
