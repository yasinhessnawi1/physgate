// @vitest-environment happy-dom
/**
 * The Concepts screen over the answers the server's two concept routes gave for sets made by the
 * command's own code (no model called): one set made with the integration role, holding two
 * plans and a refused answer; one made without it; one recorded before the record said what its
 * seed is; one that stopped on marked material; and two folders the server refused. The files in ``api/served`` are those answers as the routes wrote them.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ShapeError } from "../../api/client";
import {
  CONCEPTS_ROUTE,
  conceptListing,
  conceptSet,
  conceptSetRoute,
  NO_CONCEPTS,
} from "../../api/concepts";
import listing from "../../api/served/concepts-listing.json";
import integrated from "../../api/served/concepts-set-integrated.json";
import plain from "../../api/served/concepts-set-plain.json";
import stopped from "../../api/served/concepts-set-stopped.json";
import { STATUS_KINDS } from "../../design/components/status/StatusTag";
import { namesACommand } from "../../rules/commands";
import { bannedIn } from "../../words/queue";
import Concepts, { Comparison, ConceptsLabel, CoverageGrid, SetHead, SetsTable } from "./Concepts";
import { CONCEPTS_COPY, progressWords } from "./words";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const INTEGRATED = "balancer-integrated";
const PLAIN = "balancer-plain";
const STOPPED = "balancer-stopped";

/** A deep copy of a served answer, to change one field of it. */
const copy = <T,>(value: T): T => structuredClone(value);

/** The text a person reads in ``html``, tags removed and entities as written. */
function words(html: string): string {
  return html
    .replace(/<[^>]+>/g, " ")
    .replaceAll("&#x27;", "'")
    .replaceAll("&quot;", '"')
    .replaceAll("&amp;", "&")
    .replace(/\s+/g, " ");
}

/** The cells of the table named ``label``, row by row, as text. */
function cells(host: ParentNode, label: string): string[][] {
  const table = host.querySelector(`table[aria-label="${label}"]`);
  if (table === null) throw new Error(`no table named ${label}`);
  return [...table.querySelectorAll("tbody tr")].map((row) =>
    [...row.querySelectorAll("td")].map((cell) => cell.textContent.trim()),
  );
}

function drawn(node: React.ReactNode): HTMLElement {
  const host = document.createElement("div");
  host.innerHTML = renderToStaticMarkup(node);
  return host;
}

describe("the listing is read as the route sends it", () => {
  const rows = conceptListing(listing);

  it("names each set with what its record says, and each refused folder with the server's reason", () => {
    expect(rows.map((row) => [row.name, row.kind])).toEqual([
      ["balancer-doctored", "refused"],
      ["balancer-earlier", "read"],
      [INTEGRATED, "read"],
      [PLAIN, "read"],
      [STOPPED, "read"],
      ["balancer-unreadable", "refused"],
    ]);
    const [doctored, , whole, , halted] = rows;
    expect(doctored?.kind === "refused" && doctored.reason).toContain(
      "plan_sha256 is the digest of the plan recorded beside it",
    );
    if (whole?.kind !== "read") throw new Error("the integrated set was not read");
    expect(whole.asked).toEqual({ value: 3, unit: "1" });
    expect(whole.calls).toEqual({ value: 3, unit: "1" });
    expect(whole.statuses).toEqual(["proposed", "proposed", "failed"]);
    expect(whole.stoppedOn).toBeNull();
    // A set that stopped on marked material is listed with how many calls it holds, alone.
    if (halted?.kind !== "read") throw new Error("the stopped set was not read");
    expect(halted.stoppedOn).toBe("canary_seen");
    expect(halted.calls).toEqual({ value: 2, unit: "1" });
    expect(halted.statuses).toBeNull();
  });

  it("refuses the whole listing for a row of another shape", () => {
    const changed = (change: (row: Record<string, unknown>) => void) => {
      const answer = copy(listing) as unknown as { sets: Record<string, unknown>[] };
      const row = answer.sets[2];
      if (row === undefined) throw new Error("the listing holds no second row");
      change(row);
      return answer;
    };
    for (const change of [
      (row: Record<string, unknown>) => (row.asked = 4),
      (row: Record<string, unknown>) => (row.asked = { value: 4, unit: "token" }),
      (row: Record<string, unknown>) => (row.statuses = ["proposed", "chosen"]),
      (row: Record<string, unknown>) => (row.stopped_on = "bored"),
      (row: Record<string, unknown>) => delete row.model,
      (row: Record<string, unknown>) => (row.calls = 3),
      // How the calls ended, sent for a set that is not shown, or not sent for one that is.
      (row: Record<string, unknown>) => (row.stopped_on = "canary_seen"),
      (row: Record<string, unknown>) => (row.shown = false),
      (row: Record<string, unknown>) => delete row.statuses,
      (row: Record<string, unknown>) => delete row.shown,
    ])
      expect(() => conceptListing(changed(change))).toThrow(ShapeError);
    expect(() => conceptListing({ sets: "none" })).toThrow(ShapeError);
  });
});

describe("a set is read as the route sends it", () => {
  const set = conceptSet(integrated);

  it("is sent without any plan, and read with every quantity as the record's own pair", () => {
    expect(JSON.stringify(integrated)).not.toContain('"plan":');
    expect(set.name).toBe(INTEGRATED);
    expect(set.setId).toBe(INTEGRATED);
    expect(set.shown).toBe(true);
    expect(set.calls).toEqual({ value: 3, unit: "1" });
    expect(set.seedMeaning).toBe("names sessions; not a reproducibility seed");
    expect(set.alternatives.map((a) => a.status)).toEqual(["proposed", "proposed", "failed"]);
    const [first, second, failed] = set.alternatives;
    expect(first?.tokens.total).toEqual({ value: 517, unit: "token" });
    expect(first?.cost).toEqual({ state: "reported", amount: { value: 0.25, unit: "USD" } });
    expect(second?.differsFrom).toEqual([1]);
    expect(first?.proposed?.modulesByRole).toEqual([
      ["control", ["drive"]],
      ["firmware", ["fw"]],
    ]);
    expect(first?.proposed?.interfaces).toEqual([
      {
        id: "iface.drive",
        ownerRole: "control",
        quantities: { value: 1, unit: "1" },
        consumers: ["fw"],
      },
    ]);
    expect(failed?.proposed).toBeNull();
    expect(failed?.failed?.cause).toBe("invalid_plan");
  });

  it("reads a cost the call did not state as not reported, never as zero", () => {
    const [first, second] = conceptSet(plain).alternatives;
    expect(first?.cost).toEqual({ state: "not_reported" });
    expect(second?.cost.state).toBe("reported");
    expect(first?.proposed?.coverage).toEqual({
      state: "not_shown",
      reason: "no_integration_role",
    });
    expect(first?.proposed?.interfaces[0]?.consumers).toBeNull();
    expect(first?.proposed?.facts.systemRequirements).toBeNull();
  });

  it("refuses the whole set for a field of another shape", () => {
    type Loose = Record<string, unknown>;
    const changed = (change: (record: Loose, first: Loose) => void) => {
      const answer = copy(integrated) as unknown as { record: Loose & { alternatives: Loose[] } };
      const first = answer.record.alternatives[0];
      if (first === undefined) throw new Error("the set holds no alternative");
      change(answer.record, first);
      return answer;
    };
    for (const change of [
      // A bare number where the record holds a value with its unit.
      (_: Loose, first: Loose) => ((first.tokens as Loose).total = 517),
      (_: Loose, first: Loose) => (first.turns = 2),
      (_: Loose, first: Loose) => (first.cost = { state: "reported", value: 0.25 }),
      (_: Loose, first: Loose) => (first.cost = { state: "reported", value: 0.25, unit: "NOK" }),
      (_: Loose, first: Loose) => (first.status = "chosen"),
      // A proposed call with no plan's facts, and a plan's facts on a call that failed.
      (_: Loose, first: Loose) => (first.proposed = null),
      (_: Loose, first: Loose) => (first.status = "failed"),
      (_: Loose, first: Loose) => (first.index = 2),
      (record: Loose) => (record.asked = 4),
      (record: Loose) => (record.brief_sha256 = "abc"),
      (record: Loose) => delete record.roles,
    ])
      expect(() => conceptSet(changed(change))).toThrow(ShapeError);
  });

  it("reads a set that stopped on marked material with none of its alternatives", () => {
    const text = JSON.stringify(stopped);
    for (const word of ['"alternatives"', "proposed", "tokens", "iface", "drive"])
      expect(text, word).not.toContain(word);
    const set = conceptSet(stopped);
    expect(set.shown).toBe(false);
    expect(set.stoppedOn).toBe("canary_seen");
    expect(set.calls).toEqual({ value: 2, unit: "1" });
    expect(set.alternatives).toEqual([]);
  });

  it("refuses alternatives sent for a set that stopped on marked material, or none for another", () => {
    type Loose = Record<string, unknown>;
    const leaked = copy(stopped) as unknown as { record: Loose };
    leaked.record.alternatives = (integrated as unknown as { record: Loose }).record.alternatives;
    expect(() => conceptSet(leaked)).toThrow(ShapeError);
    const claimed = copy(stopped) as unknown as Loose;
    claimed.shown = true;
    expect(() => conceptSet(claimed)).toThrow(ShapeError);
    const hidden = copy(integrated) as unknown as Loose;
    hidden.shown = false;
    expect(() => conceptSet(hidden)).toThrow(ShapeError);
    const halted = copy(integrated) as unknown as { record: Loose };
    halted.record.stopped_on = "canary_seen";
    expect(() => conceptSet(halted)).toThrow(ShapeError);
  });

  it("reads a set the server withholds though its record names another stop, or none", () => {
    for (const stop of [null, "usage_limit"]) {
      const answer = copy(stopped) as unknown as { record: Record<string, unknown> };
      answer.record.stopped_on = stop;
      const set = conceptSet(answer);
      expect(set.shown).toBe(false);
      expect(set.alternatives).toEqual([]);
      expect(set.calls).toEqual({ value: 2, unit: "1" });
    }
    const rows = copy(listing) as unknown as { sets: Record<string, unknown>[] };
    const halted = rows.sets[4];
    if (halted === undefined) throw new Error("the listing holds no fifth row");
    halted.stopped_on = null;
    const read = conceptListing(rows)[4];
    expect(read?.kind === "read" && read.statuses).toBeNull();
  });

  it("asks for a set only by a name a set can have", () => {
    expect(conceptSetRoute(INTEGRATED)).toBe(`${CONCEPTS_ROUTE}/${INTEGRATED}`);
    for (const name of ["../runs", "a/b", "a.b", "", "x".repeat(65), "a b"])
      expect(() => conceptSetRoute(name)).toThrow(ShapeError);
  });
});

describe("what the screen says", () => {
  it("carries the label in the words agreed, and no copy names a command or a decision's effect", () => {
    expect(CONCEPTS_COPY.label.toLowerCase()).toBe("for comparison only: not measured");
    const label = renderToStaticMarkup(<ConceptsLabel />);
    expect(words(label)).toContain(CONCEPTS_COPY.label);
    // "Not measured" is said outside the fold; the longer sentence is behind it.
    expect(label.replace(/<details[\s\S]*?<\/details>/g, "")).toContain("not measured");
    expect(label).toContain("<summary>Why?</summary>");
    const said = [
      ...Object.values(CONCEPTS_COPY),
      progressWords(3, 2, null),
      progressWords(3, 2, "canary_seen"),
      progressWords(3, 1, "usage_limit"),
      progressWords(3, 3, null),
    ];
    for (const text of said) {
      expect(namesACommand(text), text).toBe(false);
      expect(bannedIn(text), text).toEqual([]);
    }
  });

  it("says a set with fewer calls than asked and no stop was not finished", () => {
    expect(progressWords(3, 2, null)).toBe(
      "3 alternatives asked for, 2 calls recorded. Not finished: the record names no stop, so the calls ended before the next one was recorded.",
    );
    expect(progressWords(3, 3, null)).toBe("3 alternatives asked for, 3 calls recorded.");
    expect(progressWords(3, 2, "canary_seen")).toBe(
      "3 alternatives asked for, 2 calls recorded. Stopped: a person must mark the version.",
    );
    expect(CONCEPTS_COPY.stopped.toLowerCase()).toBe("stopped: a person must mark the version");
    expect(progressWords(3, 1, "usage_limit")).toContain("usage limit was reached");
    // A set the server does not show is stopped for a person, whatever stop its record names.
    for (const stop of [null, "usage_limit", "canary_seen"] as const)
      expect(progressWords(3, 2, stop, false)).toBe(
        "3 alternatives asked for, 2 calls recorded. Stopped: a person must mark the version.",
      );
  });

  it("draws how a call ended as a neutral state, in the record's own three words", () => {
    expect(STATUS_KINDS["concept-proposed"][1]).toBe("Proposed");
    expect(STATUS_KINDS["concept-failed"][1]).toBe("Call failed");
    expect(STATUS_KINDS["concept-withheld"][1]).toBe("Withheld");
  });
});

describe("the list of sets", () => {
  const host = drawn(<SetsTable rows={conceptListing(listing)} selected={INTEGRATED} />);
  const rows = cells(host, "Sets");

  it("leads each row with the set's name, then how each call ended, in the calls' order", () => {
    expect(rows.map((row) => row[0]?.split(/(?<=[a-z])(?=[A-Z0-9])/)[0])).toEqual([
      "balancer-doctored",
      "balancer-earlier",
      INTEGRATED,
      PLAIN,
      STOPPED,
      "balancer-unreadable",
    ]);
    const tags = [...host.querySelectorAll("tbody tr")].map((row) =>
      [...row.querySelectorAll("[data-status-kind]")].map((tag) =>
        tag.getAttribute("data-status-kind"),
      ),
    );
    expect(tags).toEqual([
      [],
      ["concept-proposed", "concept-proposed"],
      ["concept-proposed", "concept-proposed", "concept-failed"],
      ["concept-proposed", "concept-proposed"],
      [],
      [],
    ]);
    expect(rows[2]?.[0]).toContain("3 alternatives asked for, 3 calls recorded.");
  });

  it("says of a set that stopped on marked material that a person must mark the version, and how no call ended", () => {
    expect(rows[4]?.[0]).toContain(
      "3 alternatives asked for, 2 calls recorded. Stopped: a person must mark the version.",
    );
    expect(rows[4]?.[1]).toBe("Stopped: a person must mark the version");
  });

  it("keeps a refused set's row with the server's reason, and offers to open only a set it read", () => {
    expect(rows[0]?.[0]).toContain(
      "This set could not be shown: the set's record is refused: alternatives.0.proposed: plan_sha256 is the digest of the plan recorded beside it",
    );
    const links = [...host.querySelectorAll("a")].map((a) => [
      a.getAttribute("href"),
      a.textContent.trim(),
    ]);
    expect(links).toEqual([
      ["#/concept/alternatives?set=balancer-earlier", "Open balancer-earlier"],
      [`#/concept/alternatives?set=${INTEGRATED}`, `Open ${INTEGRATED}`],
      [`#/concept/alternatives?set=${PLAIN}`, `Open ${PLAIN}`],
      [`#/concept/alternatives?set=${STOPPED}`, `Open ${STOPPED}`],
    ]);
    expect(host.querySelector('tr[aria-selected="true"]')?.textContent).toContain(INTEGRATED);
  });
});

describe("one set, its alternatives in columns", () => {
  const set = conceptSet(integrated);
  const host = drawn(
    <>
      <SetHead set={set} />
      <Comparison set={set} />
      <CoverageGrid set={set} />
    </>,
  );
  const table = cells(host, "Alternatives side by side");
  const row = (label: string) => {
    const found = table.find((cellsOfRow) => cellsOfRow[0] === label);
    if (found === undefined) throw new Error(`no row ${label}`);
    return found.slice(1);
  };

  it("gives each alternative a column, in the order the calls were made", () => {
    const heads = [
      ...host.querySelectorAll('table[aria-label="Alternatives side by side"] thead th'),
    ].map((th) => th.textContent);
    expect(heads).toEqual([
      "What the record states",
      "Alternative 1",
      "Alternative 2",
      "Alternative 3",
    ]);
  });

  it("lists the modules by role and the interfaces of each plan, and says where there is no plan", () => {
    expect(row("Modules, control")).toEqual(["drive", "balance", "No plan"]);
    expect(row("Modules, firmware")).toEqual(["fw", "loop", "No plan"]);
    expect(row("Modules, integration")).toEqual(["No module", "No module", "No plan"]);
    const [first, second] = row("Interfaces");
    expect(first).toBe("iface.driveproduced by control, 1 quantity; read by fw");
    expect(second).toContain("iface.tiltproduced by firmware, 2 quantities; read by balance");
    expect(second).toContain("iface.torqueproduced by control, 1 quantity; read by loop");
    expect(row("Size of the plan")[0]).toBe("2 modules in 2 roles; 1 interface holding 1 quantity");
  });

  it("shows a failed call as such, with the record's words and no plan", () => {
    const ended = row("How the call ended");
    expect(ended[0]).toBe("Proposed");
    expect(ended[2]).toContain("Call failed");
    expect(ended[2]).toContain("Invalid plan");
    expect(ended[2]).not.toContain("invalid_plan");
    expect(ended[2]).toContain("module directories modules/drive and modules/drive overlap");
    expect(row("Digest of the plan").slice(2)).toEqual(["No plan"]);
    // Not drawn as a verdict of the gate or a reviewer.
    expect(host.innerHTML).not.toMatch(/pg-verdict|data-icon="(check|x)"/);
  });

  it("shows a call whose answer was withheld as such, with nothing of a plan", () => {
    // No record of a set that is shown holds one today: marked material stops the set, and the
    // server then sends none of its alternatives. The record's form still allows it.
    const answer = copy(integrated) as unknown as {
      record: { alternatives: Record<string, unknown>[] };
    };
    const last = answer.record.alternatives[2];
    if (last === undefined) throw new Error("the set holds no third alternative");
    Object.assign(last, { status: "withheld", failed: null, proposed: null });
    const withheld = cells(
      drawn(<Comparison set={conceptSet(answer)} />),
      "Alternatives side by side",
    );
    const ended = withheld.find((r) => r[0] === "How the call ended")?.[3];
    expect(ended).toContain("Withheld");
    expect(ended).toContain("nothing it answered is recorded");
    expect(withheld.find((r) => r[0] === "Modules, control")?.[3]).toBe("No plan");
  });

  it("says beside the seed what the seed is, in the record's own words", () => {
    const facts = [...host.querySelectorAll('section[aria-label="Set balancer-integrated"] dd')];
    expect(facts.map((dd) => dd.textContent)).toContain(
      "11names sessions; not a reproducibility seed",
    );
  });

  it("shows the tokens and the list-price cost as recorded, each with its unit and its source", () => {
    const tokens = row("Tokens");
    expect(tokens[0]).toContain("Total517token");
    expect(tokens[1]).toContain("Total900token");
    const cost = row("Cost at list price");
    expect(cost[0]).toContain("0.25USD");
    expect(cost[1]).toContain("0.5USD");
    expect(cost[2]).toContain("0.125USD");
    const figures = [...host.querySelectorAll(".pg-quantity")];
    expect(figures.length).toBe(3 * 5 + 3);
    for (const figure of figures)
      expect(figure.closest("[data-source]")?.getAttribute("data-source")).toBe(
        `${INTEGRATED}@1111111`,
      );
  });

  it("draws the coverage as requirements by alternatives, and says what a plan does not list", () => {
    expect(cells(host, "Requirement coverage")).toEqual([
      [
        "Requirement 2",
        "drive, criterion 1fw, criterion 2",
        "balance, criterion 2loop, criterion 1",
        "No plan",
      ],
      ["Requirement 3", "fw, criterion 3", "loop, criterion 3", "No plan"],
      ["Requirement 1", "Not listed in this plan", "balance, criterion 1", "No plan"],
    ]);
  });

  it("says the coverage is not shown for a set made without the integration role", () => {
    const without = drawn(<CoverageGrid set={conceptSet(plain)} />);
    expect(without.querySelector("table")).toBeNull();
    expect(without.textContent).toContain(CONCEPTS_COPY.coverageNotShown);
    const cost = cells(drawn(<Comparison set={conceptSet(plain)} />), "Alternatives side by side");
    expect(cost.find((r) => r[0] === "Cost at list price")?.[1]).toBe("Not reported");
  });

  it("has no control that decides anything: the only buttons show an id whole", () => {
    expect(host.querySelectorAll("form, input, select, textarea, [role='radio']").length).toBe(0);
    const buttons = [...host.querySelectorAll("button")].map((b) => b.textContent);
    expect(buttons.length).toBeGreaterThan(0);
    expect(new Set(buttons)).toEqual(new Set([" Fingerprint"]));
    expect(host.querySelectorAll("a").length).toBe(0);
  });
});

// -- the whole screen over a stand-in server ---------------------------------------------------

type Answer = readonly [number, unknown];
let answers: Record<string, Answer> = {};
let asked: [string, string][] = [];
let root: Root | null = null;

beforeEach(() => {
  asked = [];
  answers = {
    [CONCEPTS_ROUTE]: [200, listing],
    [`${CONCEPTS_ROUTE}/${INTEGRATED}`]: [200, integrated],
    [`${CONCEPTS_ROUTE}/${PLAIN}`]: [200, plain],
    [`${CONCEPTS_ROUTE}/${STOPPED}`]: [200, stopped],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string, init?: RequestInit) => {
      asked.push([init?.method ?? "GET", input]);
      const [status, body] = answers[input] ?? [404, { error: "no route serves this path" }];
      return Promise.resolve(new Response(JSON.stringify(body), { status }));
    }),
  );
});

afterEach(() => {
  act(() => {
    root?.unmount();
  });
  root = null;
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

async function mount(search = ""): Promise<{ host: HTMLElement; headers: unknown[] }> {
  const host = document.createElement("main");
  document.body.append(host);
  const headers: unknown[] = [];
  const setHeader = (header: unknown) => {
    headers.push(header);
  };
  root = createRoot(host);
  await act(async () => {
    root?.render(<Concepts setHeader={setHeader} query={new URLSearchParams(search)} />);
    await Promise.resolve();
  });
  for (let i = 0; i < 6; i += 1)
    await act(async () => {
      await Promise.resolve();
    });
  return { host, headers };
}

describe("the screen", () => {
  it("lists the sets under the label and reads the listing alone until a set is opened", async () => {
    const { host } = await mount();
    expect(host.textContent).toContain(CONCEPTS_COPY.label);
    expect(host.querySelector('table[aria-label="Sets"]')).not.toBeNull();
    expect(host.querySelector('table[aria-label="Alternatives side by side"]')).toBeNull();
    expect(asked).toEqual([["GET", CONCEPTS_ROUTE]]);
  });

  it("shows the set the address names, under the same label, and names its record in the top bar", async () => {
    const { host, headers } = await mount(`set=${INTEGRATED}`);
    expect(host.textContent).toContain(CONCEPTS_COPY.label);
    expect(host.querySelector('table[aria-label="Alternatives side by side"]')).not.toBeNull();
    expect(host.querySelector('table[aria-label="Requirement coverage"]')).not.toBeNull();
    expect(asked).toEqual([
      ["GET", CONCEPTS_ROUTE],
      ["GET", `${CONCEPTS_ROUTE}/${INTEGRATED}`],
    ]);
    expect(headers.at(-1)).toEqual({
      title: "Concepts",
      source: { id: INTEGRATED, commit: "1".repeat(40) },
    });
  });

  it("shows a set that stopped on marked material as stopped, and none of its alternatives", async () => {
    const { host } = await mount(`set=${STOPPED}`);
    expect(host.textContent).toContain(CONCEPTS_COPY.label);
    const head = host.querySelector(`section[aria-label="Set ${STOPPED}"]`);
    expect(head?.textContent).toContain(
      "3 alternatives asked for, 2 calls recorded. Stopped: a person must mark the version.",
    );
    expect(host.textContent).toContain(CONCEPTS_COPY.stoppedBody);
    expect(host.querySelector('table[aria-label="Alternatives side by side"]')).toBeNull();
    expect(host.querySelector('table[aria-label="Requirement coverage"]')).toBeNull();
    // No state of any call, and no name out of any plan, anywhere on the page.
    const row = [...host.querySelectorAll('table[aria-label="Sets"] tbody tr')][4];
    expect(row?.querySelectorAll("[data-status-kind]").length).toBe(0);
    expect(head?.parentElement?.querySelectorAll(".pg-quantity").length).toBe(0);
    for (const word of ["iface", "drive", "Call failed", "Withheld"])
      expect(head?.textContent, word).not.toContain(word);
  });

  it("says so, as an empty state and no error, when the server was started with no folder of sets", async () => {
    answers = { [CONCEPTS_ROUTE]: [404, { error: NO_CONCEPTS }] };
    const { host } = await mount();
    expect(host.textContent).toContain(CONCEPTS_COPY.label);
    expect(host.querySelector(".pg-state-empty")?.textContent).toContain(
      "No folder of concept alternatives was given",
    );
    // Whether any were ever made is not known here.
    expect(host.querySelector(".pg-state-empty")?.textContent).not.toContain("generated");
    expect(host.querySelector(".pg-state-empty")?.textContent).toContain(CONCEPTS_COPY.noFolder);
    expect(host.querySelector(".pg-state-empty details")?.textContent).toContain(
      CONCEPTS_COPY.noFolder,
    );
    expect(host.querySelector('[role="alert"]')).toBeNull();
  });

  it("shows the server's refusal of a set whole, and none of the set", async () => {
    answers[`${CONCEPTS_ROUTE}/${PLAIN}`] = [
      422,
      { error: "the set's record names another set than its folder", set: PLAIN },
    ];
    const { host } = await mount(`set=${PLAIN}`);
    const alert = host.querySelector('[role="alert"]');
    expect(alert?.textContent).toContain("This set could not be shown");
    expect(alert?.textContent).toContain("names another set than its folder");
    expect(host.querySelector('table[aria-label="Alternatives side by side"]')).toBeNull();
    expect(host.textContent).toContain(CONCEPTS_COPY.label);
  });

  it("asks the server for nothing when the address names what no set can be called", async () => {
    const { host } = await mount("set=..%2Fruns");
    expect(host.textContent).toContain(CONCEPTS_COPY.notASet);
    expect(asked).toEqual([["GET", CONCEPTS_ROUTE]]);
  });

  it("only ever reads: every request is a GET to one of the two concept routes", async () => {
    await mount(`set=${INTEGRATED}`);
    await mount(`set=${PLAIN}`);
    expect(asked.length).toBeGreaterThan(2);
    for (const [method, path] of asked) {
      expect(method).toBe("GET");
      expect(path).toMatch(/^\/api\/concepts(\/[A-Za-z0-9_-]+)?$/);
    }
  });
});
