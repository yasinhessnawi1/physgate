// @vitest-environment happy-dom
/**
 * A fingerprint (a hash, a commit, a session id) is not shown by default: it reads as a small
 * toggle, and its whole value, copied whole, opens on click. A name stays as it is.
 */
import type { ReactNode } from "react";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it } from "vitest";

import { Id, isFingerprint } from "./Id";
import { TechnicalDetails } from "./TechnicalDetails";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const HASH = "f5803efd773199de013be6a068f24d863957eba693d44d69fca63f3e92e4d7ea";
const COMMIT = "4450f986a1b2c3d4e5f60718293a4b5c6d7e8f90";
const SESSION = "058029c3-35f5-4c1d-9a7e-0123456789ab";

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

describe("a fingerprint is folded until a reader opens it", () => {
  it("reads as a 'Fingerprint' toggle, its value and Copy hidden, Copy still copying it whole", () => {
    const host = mount(<Id value={HASH} short={8} />);
    const toggle = host.querySelector<HTMLButtonElement>("button.pg-id-whole");
    expect(toggle?.textContent).toContain("Fingerprint");
    expect(toggle?.getAttribute("aria-expanded")).toBe("false");
    expect(host.querySelector<HTMLElement>(".pg-id")?.hidden).toBe(true);
    const copy = host.querySelector<HTMLButtonElement>(".pg-id-copy");
    expect(copy?.hidden).toBe(true);
    expect(copy?.getAttribute("aria-label")).toBe(`Copy ${HASH}`);
    // Nothing of the hash is drawn: no cut prefix stands in for it.
    expect(host.querySelector("button.pg-id-whole")?.textContent).not.toContain("f5803efd");
  });

  it("a click shows the whole value and its Copy, and a second click hides them again", () => {
    const host = mount(<Id value={HASH} short={8} />);
    const toggle = host.querySelector<HTMLButtonElement>("button.pg-id-whole");
    act(() => {
      toggle?.click();
    });
    const shown = host.querySelector<HTMLElement>(".pg-id");
    expect(shown?.hidden).toBe(false);
    expect(shown?.textContent).toBe(HASH);
    expect(host.querySelector<HTMLElement>(".pg-id-copy")?.hidden).toBe(false);
    expect(toggle?.getAttribute("aria-expanded")).toBe("true");
    act(() => {
      toggle?.click();
    });
    expect(host.querySelector<HTMLElement>(".pg-id")?.hidden).toBe(true);
  });

  it("an id as short as the cut is shown whole, with nothing to open", () => {
    const host = mount(<Id value="a2-g11" short={8} />);
    expect(host.querySelector(".pg-id")?.textContent).toBe("a2-g11");
    expect(host.querySelector("button.pg-id-whole")).toBeNull();
  });

  it("a session's UUID reads 'Id', and opens the same way", () => {
    const host = mount(<Id value={SESSION} />);
    expect(host.querySelector("button.pg-id-whole")?.textContent).toContain("Id");
    expect(host.querySelector<HTMLElement>(".pg-id")?.hidden).toBe(true);
  });
});

describe("each toggle names what it opens", () => {
  it("its accessible name names the id, closed and open", () => {
    const host = mount(<Id value={HASH} short={8} name="manifest id" />);
    const toggle = host.querySelector<HTMLButtonElement>("button.pg-id-whole");
    // It holds the visible word too, so the name a reader sees reaches the control.
    expect(toggle?.getAttribute("aria-label")).toBe("Fingerprint: show the manifest id");
    act(() => {
      toggle?.click();
    });
    expect(toggle?.getAttribute("aria-label")).toBe("Hide the manifest id");
  });

  it("without a name it says it is a fingerprint", () => {
    const host = mount(<Id value={COMMIT} copy={false} />);
    expect(host.querySelector("button.pg-id-whole")?.getAttribute("aria-label")).toBe(
      "Show the fingerprint",
    );
    expect(host.querySelector(".pg-id-copy")).toBeNull();
  });
});

describe("what counts as a fingerprint", () => {
  it.each([
    ["a whole sha256", HASH, undefined],
    ["a whole commit", COMMIT, undefined],
    ["a session's UUID", SESSION, undefined],
    ["a value written sha256:", "sha256:98f3", undefined],
    ["any value longer than the cut its caller gave", "e2e-show1b-manifest", 8],
  ])("%s is folded", (_what, value, short) => {
    expect(isFingerprint(value, short)).toBe(true);
  });

  it.each([
    ["a seed, though it is valid hex", "20261101"],
    ["a hash its caller already cut", "721a077c"],
    ["a short commit its caller already cut", "a3f91c2"],
    ["a run name", "e2e-show1b"],
    ["a file", "worktrees/_integration/modules/mechanical/sensor_bracket.step"],
    ["a node", "electrical.bypass_capacitor"],
    ["63 hex characters, one short of a sha256", HASH.slice(1)],
  ])("%s stays plain, shown whole", (_what, value) => {
    expect(isFingerprint(value)).toBe(false);
    const host = mount(<Id value={value} copy={false} />);
    expect(host.querySelector(".pg-id")?.textContent).toBe(value);
    expect(host.querySelector("button")).toBeNull();
    act(() => {
      root?.unmount();
    });
    root = null;
  });
});

describe("inside the technical details a fingerprint is shown whole", () => {
  it("draws the value and its Copy at once, with no second toggle", () => {
    const host = mount(<TechnicalDetails rows={[["Manifest", <Id key="m" value={HASH} />]]} />);
    expect(host.querySelector("button.pg-id-whole")).toBeNull();
    const shown = host.querySelector<HTMLElement>(".pg-id");
    expect(shown?.hidden).toBe(false);
    expect(shown?.textContent).toBe(HASH);
    expect(host.querySelector<HTMLElement>(".pg-id-copy")?.hidden).toBe(false);
  });
});
