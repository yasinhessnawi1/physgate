// @vitest-environment happy-dom
import { act, useEffect } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { actToken, forgetToken, takeTokenWhenOpenedAgain } from "../api/client";
import type { OsLayer } from "../design/components/system/OsLayerBadge";
import { VIEWS, type ViewDef } from "../screens/registry";
import { AREA_IDS } from "./areas";
import { GROUPS } from "./groups";
import type { Header, ViewProps } from "./header";
import { parseHash } from "./route";
import { Shell } from "./Shell";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

/** Every root a test mounts, unmounted after it so no React work outlives the test's window. */
const roots: Root[] = [];

beforeEach(() => {
  window.localStorage.clear();
  // No server answers here: every read is refused at once, so none is still pending at teardown.
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(
        new Response(JSON.stringify({ error: "no server in this test" }), { status: 503 }),
      ),
    ),
  );
});

afterEach(() => {
  act(() => {
    for (const root of roots.splice(0)) root.unmount();
  });
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
  document.head.innerHTML = "";
  window.location.hash = "";
  vi.restoreAllMocks();
});

function mount(views: readonly ViewDef[] = []) {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  roots.push(root);
  act(() => {
    root.render(<Shell views={views} />);
  });
  return host;
}

/** A view that reports a header and draws nothing else. */
function reporting(header: Header): ViewDef {
  function Reporter({ setHeader }: ViewProps) {
    useEffect(() => {
      setHeader(header);
    }, [setHeader]);
    return <p>reported</p>;
  }
  return {
    group: "run",
    area: "orchestration",
    slug: "probe",
    title: "Probe",
    icon: "activity",
    component: Reporter,
  };
}

describe("the operator's address opened in a tab that shows the page already", () => {
  it("ends the reading only state on the page, and on the view it was on", () => {
    const Asks: ViewDef["component"] = () => (
      <p id="asks">{actToken() === null ? "reads only" : "may decide"}</p>
    );
    takeTokenWhenOpenedAgain();
    window.location.hash = "#/orchestration/probe";
    const host = mount([{ ...reporting({ title: "Probe" }), component: Asks }]);
    expect(host.querySelector(".pg-read-only")).not.toBeNull();
    expect(host.querySelector("#asks")?.textContent).toBe("reads only");
    window.history.replaceState(null, "", "#act=secret");
    const event = new Event("hashchange");
    Object.defineProperty(event, "oldURL", { value: "http://localhost/#/orchestration/probe" });
    act(() => {
      window.dispatchEvent(event);
    });
    expect(host.querySelector(".pg-read-only")).toBeNull();
    expect(host.querySelector("#asks")?.textContent).toBe("may decide");
    expect(window.location.hash).toBe("#/orchestration/probe");
    forgetToken();
  });
});

describe("the view registry", () => {
  it("is not empty; every view names one of the groups and one of today's address areas", () => {
    expect(VIEWS.length).toBeGreaterThan(0);
    const groups = new Set(GROUPS.map((g) => g.id));
    for (const view of VIEWS) {
      expect(groups.has(view.group)).toBe(true);
      expect(AREA_IDS).toContain(view.area);
    }
  });

  it("has no two views at one address", () => {
    const keys = VIEWS.map((v) => `${v.area}/${v.slug}`);
    expect(new Set(keys).size).toBe(keys.length);
  });

  it("opens Home at the home address, and keeps the run records' old address under This run", () => {
    const home = VIEWS.filter((v) => v.area === "home")[0];
    expect(home?.title).toBe("Home");
    expect(home?.group).toBe("home");
    const records = VIEWS.find((v) => v.slug === "run-records");
    expect(records?.area).toBe("home");
    expect(records?.group).toBe("run");
  });

  it("lists the library under Reference, before the glossary, with an inspector", () => {
    const library = VIEWS.find((v) => v.slug === "library");
    expect(library?.group).toBe("reference");
    expect(library?.area).toBe("reference");
    expect(library?.title).toBe("Library");
    expect(library?.icon).toBe("library");
    expect(library?.inspector).toBe(true);
    const reference = VIEWS.filter((v) => v.group === "reference").map((v) => v.slug);
    expect(reference).toEqual(["library", "glossary"]);
  });
});

describe("the Simulation screen's registry line", () => {
  it("lists it under Analyse, at the simulation address, with the chart icon and no what-if icon", () => {
    const simulation = VIEWS.find((v) => v.slug === "series");
    expect(simulation?.group).toBe("analyse");
    expect(simulation?.area).toBe("simulation");
    expect(simulation?.title).toBe("Simulation");
    expect(simulation?.icon).toBe("chart-line");
    expect(simulation?.inspector).toBeUndefined();
    expect(VIEWS.filter((v) => v.group === "analyse").map((v) => v.slug)).toEqual([
      "series",
      "evidence",
      "alternatives",
    ]);
  });
});

describe("the Concepts screen's registry line", () => {
  it("lists it last under Analyse, at the concept address, with no inspector", () => {
    const concepts = VIEWS.find((v) => v.slug === "alternatives");
    expect(concepts?.group).toBe("analyse");
    expect(concepts?.area).toBe("concept");
    expect(concepts?.title).toBe("Concepts");
    expect(concepts?.icon).toBe("git-compare-arrows");
    expect(concepts?.inspector).toBeUndefined();
    expect(VIEWS.filter((v) => v.group === "analyse").at(-1)).toBe(concepts);
  });
});

describe("the shell", () => {
  it("groups the navigation as the design's shell does, in order", () => {
    expect(GROUPS.map((g) => g.name)).toEqual([
      "Home and Queue",
      "This run",
      "Analyse",
      "Reference",
      "This app",
    ]);
  });

  it("lists only registered views, under their groups, and no empty group", () => {
    window.location.hash = "#/home/run-records";
    const host = mount(VIEWS);
    const links = [...host.querySelectorAll('nav[aria-label="Areas"] section .pg-nav-link')];
    expect(links.map((l) => l.textContent)).toEqual(
      GROUPS.flatMap((g) => VIEWS.filter((v) => v.group === g.id).map((v) => v.title)),
    );
    const shown = [...host.querySelectorAll(".pg-nav-heading")].map((h) => h.textContent);
    expect(shown).toEqual(
      GROUPS.filter((g) => VIEWS.some((v) => v.group === g.id)).map((g) => g.name),
    );
    // Analyse lists the Simulation screen now; a group with no view is still left out above.
    expect(shown).toContain("Analyse");
  });

  it("a skip link is the first tab stop; it focuses the content and leaves the route alone", () => {
    window.location.hash = "#/home/run-records";
    const host = mount(VIEWS);
    const first = host.querySelector("a, button, [tabindex]");
    expect(first?.classList.contains("pg-skip-link")).toBe(true);
    expect(first?.textContent).toBe("Skip to content");
    const main = host.querySelector("main");
    expect(main?.id).toBe("pg-content");
    expect(main?.getAttribute("aria-labelledby")).toBe("pg-page-title");
    expect(host.querySelector("#pg-page-title")?.textContent).toBe("Run records");
    act(() => {
      (first as HTMLAnchorElement).click();
    });
    expect(document.activeElement).toBe(main);
    expect(window.location.hash).toBe("#/home/run-records");
  });

  it("shows an address with nothing registered as an empty state, not a blank page", () => {
    window.location.hash = "#/simulation";
    const host = mount([]);
    expect(host.querySelector(".pg-state-empty")?.textContent).toContain(
      "Nothing is registered at this address",
    );
    expect(host.querySelector(".pg-page-title")?.textContent).toBe("Nothing here");
  });

  it("parses a route from the hash", () => {
    const route = parseHash("#/home/run-records?run=0/run-on");
    expect([route.area, route.view, route.query.get("run")]).toEqual([
      "home",
      "run-records",
      "0/run-on",
    ]);
    expect(parseHash("").area).toBe("home");
  });
});

describe("the top bar", () => {
  const states: [OsLayer | null, string][] = [
    [{ state: "present", mechanism: "seatbelt" }, "OS layer · Seatbelt"],
    [{ state: "absent", reason: "bwrap missing", noOsProtection: false }, "OS layer absent"],
    [{ state: "absent", reason: "native Windows", noOsProtection: true }, "No OS protection"],
    [null, "OS layer not recorded"],
  ];

  it.each(states)(
    "the run chip shows the gate mode, in progress and the OS layer: %j",
    (layer, words) => {
      window.location.hash = "#/orchestration/probe";
      const host = mount([
        reporting({
          title: "Probe",
          source: { id: "0/run-on", commit: "0123456789" },
          gateMode: "observe",
          inProgress: true,
          osLayer: layer,
        }),
      ]);
      const chip = host.querySelector('[aria-label="The run shown"]');
      expect(chip?.textContent).toContain("Observe · not gated");
      expect(chip?.textContent).toContain("In progress · partial");
      expect(chip?.textContent).toContain(words);
      expect(chip?.querySelector(".pg-source")?.getAttribute("aria-label")).toContain("0/run-on");
    },
  );

  it("keeps the title whole, in the breadcrumb, after its group", () => {
    window.location.hash = "#/orchestration/probe";
    const host = mount([
      reporting({ title: "A very long screen title that must never be cut short" }),
    ]);
    const crumbs = [...host.querySelectorAll(".pg-breadcrumb li")].map((li) => li.textContent);
    expect(crumbs).toEqual(["This run", "A very long screen title that must never be cut short"]);
  });

  it("names the operator from the page, and says read only without the act token", () => {
    const meta = document.createElement("meta");
    meta.name = "physgate-operator";
    meta.content = "Yasin K.";
    document.head.append(meta);
    const host = mount([]);
    expect(host.querySelector(".pg-avatar")?.getAttribute("aria-label")).toBe("Yasin K.");
    expect(host.querySelector(".pg-read-only")?.textContent).toContain("Read only");
  });
});

describe("the collaborator's dock is a placeholder", () => {
  it("⌘J and Ctrl+J toggle it; open, it holds the one sentence and nothing else", () => {
    const host = mount([]);
    expect(host.querySelector(".pg-dock-panel")).toBeNull();
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "j", metaKey: true }));
    });
    const panel = host.querySelector(".pg-dock-panel");
    expect(panel?.textContent).toBe("The collaborator is not available in this build.");
    expect(
      panel?.querySelectorAll("input, textarea, button, [contenteditable], .pg-msg, .pg-change"),
    ).toHaveLength(0);
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "j", ctrlKey: true }));
    });
    expect(host.querySelector(".pg-dock-panel")).toBeNull();
  });

  it("the rail shows the collaborator's icon and no count", () => {
    const host = mount([]);
    const rail = host.querySelector(".pg-dock-rail");
    expect(rail?.querySelector('[data-icon="messages-square"]')).not.toBeNull();
    expect(rail?.textContent).toBe("");
  });
});

describe("theme and density", () => {
  function prefersDark(dark: boolean) {
    vi.spyOn(window, "matchMedia").mockImplementation(
      (query: string) =>
        ({
          matches: dark && query.includes("dark"),
          media: query,
          addEventListener: () => undefined,
          removeEventListener: () => undefined,
        }) as unknown as MediaQueryList,
    );
  }

  it("follows the system until a theme is chosen, then keeps the choice", () => {
    prefersDark(true);
    const host = mount([]);
    expect(document.documentElement.dataset.theme).toBe("dark");
    const toggle = host.querySelector<HTMLButtonElement>('button[title^="Theme"]');
    act(() => {
      toggle?.click();
    });
    expect(window.localStorage.getItem("physgate.theme")).toBe("light");
    expect(document.documentElement.dataset.theme).toBe("light");
  });

  it("switches density at run time and keeps it", () => {
    const host = mount([]);
    expect(document.documentElement.dataset.density).toBe("compact");
    act(() => {
      host.querySelector<HTMLButtonElement>('button[title^="Density"]')?.click();
    });
    expect(document.documentElement.dataset.density).toBe("comfortable");
    expect(window.localStorage.getItem("physgate.density")).toBe("comfortable");
  });

  it("renders the same when the storage throws", () => {
    prefersDark(false);
    const ids = (html: string) => html.replace(/_r_[a-z0-9]+_/g, "_id_");
    const normal = ids(mount([]).innerHTML);
    document.body.innerHTML = "";
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    const host = mount([]);
    expect(ids(host.innerHTML)).toBe(normal);
    act(() => {
      host.querySelector<HTMLButtonElement>('button[title^="Density"]')?.click();
    });
    expect(document.documentElement.dataset.density).toBe("comfortable");
  });
});

describe("a two-key shortcut survives a change of route between its keys", () => {
  it("g, then the route changes, then t: still goes to the timeline", () => {
    window.location.hash = "#/orchestration/gate-checks?run=0/a";
    mount([]);
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "g" }));
    });
    // The route changes between the two keys, as a link or another shortcut would change it.
    act(() => {
      window.location.hash = "#/orchestration/gate-checks?run=0/b";
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "t" }));
    });
    expect(window.location.hash).toBe("#/orchestration/run-timeline?run=0%2Fb");
  });
});

describe("the run chosen applies to every screen", () => {
  const views: ViewDef[] = [
    {
      group: "run",
      area: "orchestration",
      slug: "gate-checks",
      title: "Gate checks",
      icon: "shield-check",
      component: () => <p>checks</p>,
    },
    {
      group: "run",
      area: "orchestration",
      slug: "run-timeline",
      title: "Run timeline",
      icon: "activity",
      component: () => <p>timeline</p>,
    },
  ];
  const hrefs = (host: HTMLElement) =>
    [...host.querySelectorAll('nav[aria-label="Areas"] section a.pg-nav-link')].map((a) =>
      a.getAttribute("href"),
    );

  it("every screen's link in the navigation carries the run the address names", () => {
    window.location.hash = "#/orchestration/gate-checks?run=0/b";
    const host = mount(views);
    expect(hrefs(host)).toEqual([
      "#/orchestration/gate-checks?run=0%2Fb",
      "#/orchestration/run-timeline?run=0%2Fb",
    ]);
  });

  it("keeps the run on a screen whose address names none, such as the glossary's", () => {
    window.location.hash = "#/orchestration/gate-checks?run=0/b";
    const host = mount(views);
    act(() => {
      window.location.hash = "#/reference/glossary";
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });
    expect(hrefs(host)[1]).toBe("#/orchestration/run-timeline?run=0%2Fb");
  });

  it("reads the runs on a screen that shows a run, and nothing on any other until opened", () => {
    const asked: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((path: string) => {
        asked.push(path);
        return Promise.resolve(new Response(JSON.stringify({ runs: [] }), { status: 200 }));
      }),
    );
    const glossary: ViewDef = {
      group: "reference",
      area: "reference",
      slug: "glossary",
      title: "Glossary",
      icon: "book-open",
      component: () => <p>glossary</p>,
    };
    window.location.hash = "#/reference/glossary";
    mount([glossary]);
    expect(asked).toEqual([]);
    window.location.hash = "#/orchestration/gate-checks";
    mount([{ ...(views[0] as ViewDef), run: true }]);
    expect(asked).toContain("/api/runs");
  });

  it("carries no run before one is chosen", () => {
    const host = mount(views);
    expect(hrefs(host)).toEqual(["#/orchestration/gate-checks", "#/orchestration/run-timeline"]);
  });
});

describe("the navigation's foot: how this app is set up", () => {
  /** A view under the foot group, drawing nothing of its own. */
  const settings: ViewDef = {
    group: "settings",
    area: "home",
    slug: "settings",
    title: "Settings",
    icon: "settings",
    component: () => <p>settings</p>,
  };
  const home: ViewDef = {
    group: "home",
    area: "home",
    slug: "overview",
    title: "Home",
    icon: "layout-dashboard",
    component: () => <p>home</p>,
  };

  it("is the last group, This app, drawn at the foot", () => {
    expect(GROUPS.at(-1)).toEqual({ id: "settings", name: "This app", foot: true });
    expect(GROUPS.filter((g) => g.foot === true).map((g) => g.id)).toEqual(["settings"]);
  });

  it("lists its views at the foot, above About and licences, under a heading read but not shown", () => {
    const host = mount([settings, home]);
    const foot = host.querySelector(".pg-nav-foot");
    const section = foot?.querySelector('section[aria-label="This app"]');
    expect(section?.querySelector("a.pg-nav-link")?.textContent).toBe("Settings");
    expect(section?.querySelector("a.pg-nav-link")?.getAttribute("href")).toBe("#/home/settings");
    const heading = section?.querySelector("h2");
    expect(heading?.textContent).toBe("This app");
    expect(heading?.classList.contains("pg-visually-hidden")).toBe(true);
    const links = [...(foot?.querySelectorAll("a.pg-nav-link") ?? [])].map((a) => a.textContent);
    expect(links).toEqual(["Settings", "About and licences"]);
    // The main list holds the other groups only.
    const main = [...host.querySelectorAll('nav[aria-label="Areas"] > section')].map((s) =>
      s.getAttribute("aria-label"),
    );
    expect(main).toEqual(["Home and Queue"]);
  });

  it("draws no foot section when no view is registered under it", () => {
    const host = mount([home]);
    expect(host.querySelector('section[aria-label="This app"]')).toBeNull();
    expect(host.querySelector(".pg-nav-foot a.pg-nav-link")?.textContent).toBe(
      "About and licences",
    );
  });

  it("names its group in the breadcrumb: This app, then the view", () => {
    window.location.hash = "#/home/settings";
    const host = mount([home, settings]);
    const crumbs = [...host.querySelectorAll(".pg-breadcrumb li")].map((li) => li.textContent);
    expect(crumbs).toEqual(["This app", "Settings"]);
    const link = host.querySelector('.pg-nav-foot a[aria-current="page"]');
    expect(link?.textContent).toBe("Settings");
  });

  it("is listed last in the palette's Go to", () => {
    const host = mount([settings, home]);
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "k", metaKey: true }));
    });
    const goTo = [
      ...host.querySelectorAll('[role="group"][aria-label="Go to"] [role="option"]'),
    ].map((o) => o.textContent);
    expect(goTo).toEqual(["Home", "Settings"]);
  });

  it("registers Settings last, under This app, at the home address", () => {
    const last = VIEWS.at(-1);
    expect([last?.group, last?.area, last?.slug, last?.title, last?.icon]).toEqual([
      "settings",
      "home",
      "settings",
      "Settings",
      "settings",
    ]);
  });
});

describe("the navigation fits the window: its groups open and close, and it never scrolls", () => {
  const view = (group: ViewDef["group"], slug: string): ViewDef => ({
    group,
    area: "home",
    slug,
    title: slug,
    icon: "settings",
    component: () => <p>{slug}</p>,
  });
  const views = [
    view("home", "overview"),
    view("run", "one"),
    view("run", "two"),
    view("analyse", "three"),
    view("reference", "four"),
  ];
  const opened = (host: Element) =>
    [...host.querySelectorAll('nav[aria-label="Areas"] > section')].map(
      (s) => `${s.getAttribute("aria-label") ?? ""}:${s.getAttribute("data-open") ?? ""}`,
    );
  const toggle = (host: Element, name: string) =>
    host.querySelector<HTMLButtonElement>(`section[aria-label="${name}"] .pg-nav-heading > button`);

  /** A navigation as tall as its shown links and headings, in a window ``rows`` 44 px rows tall. */
  function windowOf(rows: number) {
    const measure = function (this: HTMLElement) {
      if (!this.classList.contains("pg-nav")) return 0;
      const shown = [...this.querySelectorAll(".pg-nav-items:not([hidden]) > li")].length;
      return 44 * (shown + this.querySelectorAll("section").length);
    };
    vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockImplementation(measure);
    vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockImplementation(function (
      this: HTMLElement,
    ) {
      return this.classList.contains("pg-nav") ? 44 * rows : 0;
    });
  }

  it("a heading opens and closes its group, says which, and the choice is remembered", () => {
    window.location.hash = "#/home/overview";
    const host = mount(views);
    expect(opened(host)).toEqual([
      "Home and Queue:yes",
      "This run:yes",
      "Analyse:yes",
      "Reference:yes",
    ]);
    const run = toggle(host, "This run");
    expect(run?.getAttribute("aria-expanded")).toBe("true");
    act(() => run?.click());
    expect(run?.getAttribute("aria-expanded")).toBe("false");
    // Closed, its links stay in the page but are not drawn.
    expect(host.querySelector('section[aria-label="This run"] ul')?.hasAttribute("hidden")).toBe(
      true,
    );
    expect(window.localStorage.getItem("physgate.nav.closed")).toBe("run");
    const again = mount(views);
    expect(opened(again)).toContain("This run:no");
  });

  it("the group of the screen shown stays open, whatever was closed", () => {
    window.localStorage.setItem("physgate.nav.closed", "run,analyse");
    window.location.hash = "#/home/two";
    const host = mount(views);
    expect(opened(host)).toEqual([
      "Home and Queue:yes",
      "This run:yes",
      "Analyse:no",
      "Reference:yes",
    ]);
    act(() => toggle(host, "This run")?.click());
    expect(opened(host)).toContain("This run:yes");
  });

  it("too short a window closes the lowest groups but never the screen's own", () => {
    windowOf(7);
    window.location.hash = "#/home/overview";
    const host = mount(views);
    // Four headings and five links make nine rows; closing Reference and Analyse leaves seven.
    expect(opened(host)).toEqual([
      "Home and Queue:yes",
      "This run:yes",
      "Analyse:no",
      "Reference:no",
    ]);
    // Opening one closes another lower or higher one instead, never the one just opened.
    act(() => toggle(host, "Reference")?.click());
    expect(opened(host)).toContain("Reference:yes");
    const nav = host.querySelector<HTMLElement>(".pg-nav");
    expect(nav?.scrollHeight).toBeLessThanOrEqual(44 * 7);
  });
});
