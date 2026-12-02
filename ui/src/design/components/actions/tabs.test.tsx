// @vitest-environment happy-dom
/**
 * Tabs switch a whole section, as a tab list a keyboard can walk: one tab stop, the arrow keys
 * move and choose, Home and End jump, and the panel is named by the chosen tab.
 */
import { act, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it } from "vitest";

import { TabPanel, Tabs } from "./Tabs";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const TABS = [
  { value: "diagram", label: "Diagram" },
  { value: "list", label: "List", count: 12 },
  { value: "changes", label: "What changed" },
] as const;
type Value = (typeof TABS)[number]["value"];

let root: Root | null = null;

afterEach(() => {
  act(() => {
    root?.unmount();
  });
  root = null;
  document.body.replaceChildren();
});

/** The tabs over a panel that names the chosen section, as a screen holds them. */
function Harness({ chosen }: { readonly chosen: (value: Value) => void }) {
  const [value, setValue] = useState<Value>("diagram");
  return (
    <>
      <Tabs
        tabs={TABS}
        value={value}
        label="Show the design as"
        idBase="graph"
        onChange={(next) => {
          chosen(next);
          setValue(next);
        }}
      />
      <TabPanel idBase="graph" value={value}>
        <p className="shown">{value}</p>
      </TabPanel>
    </>
  );
}

function mount(chosen: Value[] = []): HTMLElement {
  const host = document.createElement("main");
  document.body.append(host);
  root = createRoot(host);
  act(() => {
    root?.render(<Harness chosen={(v) => chosen.push(v)} />);
  });
  return host;
}

const tabs = (host: HTMLElement) => [...host.querySelectorAll<HTMLButtonElement>('[role="tab"]')];

function press(target: HTMLElement, key: string) {
  act(() => {
    target.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
  });
}

describe("tabs are a tab list, not pressed buttons", () => {
  it("draw a named tablist of tabs, the chosen one selected and the only tab stop", () => {
    const html = renderToStaticMarkup(
      <Tabs tabs={TABS} value="list" label="Show the design as" idBase="g" onChange={() => 0} />,
    );
    expect(html).toContain('role="tablist"');
    expect(html).toContain('aria-label="Show the design as"');
    expect(html.match(/role="tab"/g)).toHaveLength(3);
    expect(html.match(/aria-selected="true"/g)).toHaveLength(1);
    expect(html).toMatch(/aria-selected="true"[^>]*tabindex="0"/);
    expect(html.match(/tabindex="-1"/g)).toHaveLength(2);
    expect(html).not.toContain("aria-pressed");
  });

  it("show a tab's count beside its label", () => {
    const html = renderToStaticMarkup(
      <Tabs tabs={TABS} value="list" label="Sections" idBase="g" onChange={() => 0} />,
    );
    expect(html).toMatch(/List<\/span><span class="pg-tab-count">12</);
  });

  it("name the panel by the chosen tab, and each tab controls it", () => {
    const host = mount();
    const panel = host.querySelector('[role="tabpanel"]');
    expect(panel?.getAttribute("aria-labelledby")).toBe("graph-tab-diagram");
    for (const tab of tabs(host)) expect(tab.getAttribute("aria-controls")).toBe(panel?.id);
  });
});

describe("the keyboard walks the tabs", () => {
  it("Right chooses the next tab and focuses it, and wraps from the last to the first", () => {
    const chosen: Value[] = [];
    const host = mount(chosen);
    const [first] = tabs(host);
    if (first === undefined) throw new Error("no tab");
    first.focus();
    press(first, "ArrowRight");
    expect(chosen).toEqual(["list"]);
    expect(document.activeElement?.textContent).toContain("List");
    expect(host.querySelector(".shown")?.textContent).toBe("list");
    press(tabs(host)[1] as HTMLElement, "ArrowRight");
    press(tabs(host)[2] as HTMLElement, "ArrowRight");
    expect(chosen).toEqual(["list", "changes", "diagram"]);
    expect(tabs(host)[0]?.getAttribute("aria-selected")).toBe("true");
  });

  it("Left wraps from the first to the last, Home and End jump to either end", () => {
    const chosen: Value[] = [];
    const host = mount(chosen);
    press(tabs(host)[0] as HTMLElement, "ArrowLeft");
    expect(chosen).toEqual(["changes"]);
    press(tabs(host)[2] as HTMLElement, "Home");
    press(tabs(host)[0] as HTMLElement, "End");
    expect(chosen).toEqual(["changes", "diagram", "changes"]);
    expect(document.activeElement?.textContent).toBe("What changed");
  });

  it("moves the one tab stop with the choice", () => {
    const host = mount();
    press(tabs(host)[0] as HTMLElement, "ArrowRight");
    expect(tabs(host).map((t) => t.tabIndex)).toEqual([-1, 0, -1]);
  });

  it("leaves every other key to the page", () => {
    const chosen: Value[] = [];
    const host = mount(chosen);
    press(tabs(host)[0] as HTMLElement, "ArrowDown");
    press(tabs(host)[0] as HTMLElement, "a");
    expect(chosen).toEqual([]);
  });

  it("a click chooses its tab", () => {
    const chosen: Value[] = [];
    const host = mount(chosen);
    act(() => {
      tabs(host)[2]?.click();
    });
    expect(chosen).toEqual(["changes"]);
  });
});
