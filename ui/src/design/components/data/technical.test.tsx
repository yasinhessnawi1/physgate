// @vitest-environment happy-dom
/** The fold where ids and fingerprints live: closed by default, its rows a two-column list. */
import type { ReactNode } from "react";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it } from "vitest";

import { Id } from "./Id";
import { TechnicalDetails } from "./TechnicalDetails";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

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

describe("the technical details fold", () => {
  it("is the native fold, closed by default, titled for ids and fingerprints", () => {
    const host = mount(<TechnicalDetails rows={[["Seed", "20261101"]]} />);
    const fold = host.querySelector("details");
    expect(fold?.classList.contains("pg-details")).toBe(true);
    expect(fold?.open).toBe(false);
    expect(fold?.querySelector(":scope > summary")?.textContent).toBe(
      "Technical details (ids and fingerprints)",
    );
  });

  it("lists each row as a term and its value, in the order given", () => {
    const host = mount(
      <TechnicalDetails
        rows={[
          ["Seed", "20261101"],
          ["Harness commit", <Id key="c" value={"a".repeat(40)} />],
        ]}
      />,
    );
    const terms = [...host.querySelectorAll("dt")].map((t) => t.textContent);
    expect(terms).toEqual(["Seed", "Harness commit"]);
    expect(host.querySelectorAll("dd")[0]?.textContent).toBe("20261101");
    expect(host.querySelectorAll("dd")[1]?.querySelector(".pg-id")?.textContent).toBe(
      "a".repeat(40),
    );
  });

  it("takes other content after its rows, and a title of its own", () => {
    const host = mount(
      <TechnicalDetails summary="How it was produced">
        <p className="extra">made with a script</p>
      </TechnicalDetails>,
    );
    expect(host.querySelector("summary")?.textContent).toBe("How it was produced");
    expect(host.querySelector("dl")).toBeNull();
    expect(host.querySelector("details .extra")?.textContent).toBe("made with a script");
  });
});
