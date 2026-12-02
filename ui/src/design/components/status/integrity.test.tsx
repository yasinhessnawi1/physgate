// @vitest-environment happy-dom
/**
 * A check of bytes that holds is silence; one that fails is a red banner in plain words, with
 * the fingerprints that differ in its own fold.
 */
import type { ReactNode } from "react";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it } from "vitest";

import { INTEGRITY_WORDS, type IntegrityKind, IntegrityWarning } from "./IntegrityWarning";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const RECORDED = "98f3".padEnd(64, "0");
const FOUND = "1c2d".padEnd(64, "0");

let root: Root | null = null;
afterEach(() => {
  act(() => {
    root?.unmount();
  });
  root = null;
  document.body.replaceChildren();
});

function mount(node: ReactNode): HTMLElement {
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  act(() => {
    root?.render(node);
  });
  return host;
}

const KINDS = Object.keys(INTEGRITY_WORDS) as IntegrityKind[];

describe("a check that holds draws nothing", () => {
  it.each(KINDS)("%s: not broken is silence", (kind) => {
    const host = mount(
      <IntegrityWarning kind={kind} broken={false} recorded={RECORDED} found={RECORDED} />,
    );
    expect(host.innerHTML).toBe("");
  });
});

describe("a check that fails is a red banner in plain words", () => {
  it.each([
    ["file", "This file changed after the run recorded it. Do not use it; ask the operator."],
    ["drawing", "The part changed after this drawing was made. Do not use this drawing."],
    ["library", "This rule file changed after it was approved."],
    ["simulation", "This simulation's data changed after it was recorded, so it is not shown."],
    ["seal", "The agent's record of this try is damaged or changed."],
    ["queue", "This item changed while you were looking. Reload before deciding."],
  ] as const)("%s says what it means and what to do", (kind, sentence) => {
    const host = mount(<IntegrityWarning kind={kind} broken />);
    const banner = host.querySelector<HTMLElement>('[role="alert"]');
    expect(banner?.classList.contains("pg-banner-error")).toBe(true);
    expect(banner?.querySelector('[data-icon="octagon-x"]')).not.toBeNull();
    expect(banner?.querySelector(".pg-banner-title")?.textContent).toBe(sentence);
    expect(banner?.getAttribute("data-integrity")).toBe(kind);
  });

  it("says nothing of a hash in its sentence, and has no fold when it has no fingerprints", () => {
    const host = mount(<IntegrityWarning kind="seal" broken />);
    for (const sentence of Object.values(INTEGRITY_WORDS)) {
      expect(sentence).not.toMatch(/sha|hash|digest|fingerprint|seal/i);
    }
    expect(host.querySelector("details")).toBeNull();
  });

  it("keeps the fingerprints that differ, whole, in its own closed fold", () => {
    const host = mount(
      <IntegrityWarning
        kind="file"
        broken
        subject="sensor_bracket.step"
        recorded={RECORDED}
        found={FOUND}
      />,
    );
    const fold = host.querySelector<HTMLDetailsElement>('[role="alert"] details');
    expect(fold?.open).toBe(false);
    expect(fold?.querySelector("summary")?.textContent).toBe("What differs");
    expect([...(fold?.querySelectorAll("dt") ?? [])].map((t) => t.textContent)).toEqual([
      "Which",
      "Recorded",
      "Found now",
    ]);
    const ids = [...(fold?.querySelectorAll<HTMLElement>(".pg-id") ?? [])];
    expect(ids.map((i) => i.textContent)).toEqual(["sensor_bracket.step", RECORDED, FOUND]);
    expect(ids.every((i) => !i.hidden)).toBe(true);
    // The banner's own line draws no fingerprint: they are in the fold only.
    expect(host.querySelector(".pg-banner-title")?.textContent).not.toContain("98f3");
  });
});
