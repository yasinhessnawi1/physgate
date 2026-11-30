/**
 * Sets of concept alternatives, as the server's two concept routes send them: the listing of the
 * sets in the one folder the server was started with, and one set's record less its plans.
 *
 * The server sends a set only after the record's own loader passed it whole, so a wrong shape
 * here refuses the whole answer rather than one field of it: a set is shown as recorded or not
 * shown. In the listing a set whose record the server refused keeps its row, with the server's
 * reason. Every quantity is read as the record's own pair of value and unit; a bare number where
 * the record holds a pair is a refusal.
 */
import { requireQuantity, type Quantity } from "../design/quantity";
import { ShapeError } from "./client";
import { FieldError, flag, list, number, record, text, whole } from "./fields";

export const CONCEPTS_ROUTE = "/api/concepts";

/** A set's name as a request may carry it: the record's own rule for a set's name. */
const SET_NAME = /^[A-Za-z0-9_-]{1,64}$/;

export function isSetName(name: string): boolean {
  return SET_NAME.test(name);
}

/** The route of one set; the name is held to the record's rule first, so it needs no escaping. */
export function conceptSetRoute(name: string): string {
  if (!isSetName(name)) throw new ShapeError("a set's name");
  return `${CONCEPTS_ROUTE}/${name}`;
}

/** The server's answer when it was started with no folder of sets. */
export const NO_CONCEPTS = "this server reads no concept alternatives";

/** How one call of a set ended, as the record says. */
export const STATUSES = ["proposed", "failed", "withheld"] as const;
export type AlternativeStatus = (typeof STATUSES)[number];

/** Why a set stopped before every call it was asked for was made. */
export const STOPS = ["canary_seen", "usage_limit"] as const;
export type StoppedOn = (typeof STOPS)[number];

export type SetRow =
  | {
      readonly kind: "read";
      readonly name: string;
      readonly model: string;
      readonly roles: readonly string[];
      readonly parts: boolean;
      readonly asked: Quantity;
      readonly stoppedOn: StoppedOn | null;
      /** How many calls the set's record holds. */
      readonly calls: Quantity;
      /** How each call ended; ``null`` for a set that stopped on marked material. */
      readonly statuses: readonly AlternativeStatus[] | null;
    }
  | { readonly kind: "refused"; readonly name: string; readonly reason: string };

export interface InterfaceFact {
  readonly id: string;
  readonly ownerRole: string;
  readonly quantities: Quantity;
  /** The modules the plan says read it; ``null`` where the plan's form lists none. */
  readonly consumers: readonly string[] | null;
}

export interface Contribution {
  readonly module: string;
  readonly criterion: string;
}

export interface RequirementCoverage {
  readonly requirement: string;
  readonly contributing: readonly Contribution[];
  readonly modules: readonly string[];
}

export type Coverage =
  | { readonly state: "shown"; readonly requirements: readonly RequirementCoverage[] }
  | { readonly state: "not_shown"; readonly reason: string };

export interface Facts {
  readonly modules: Quantity;
  readonly rolesWithAModule: Quantity;
  readonly interfaces: Quantity;
  readonly interfaceQuantities: Quantity;
  readonly systemRequirements: Quantity | null;
  readonly contributingCriteria: Quantity | null;
}

export interface Proposed {
  readonly planSha256: string;
  /** Each role that has a module, with its modules' names, in the record's order. */
  readonly modulesByRole: readonly (readonly [string, readonly string[]])[];
  readonly interfaces: readonly InterfaceFact[];
  readonly coverage: Coverage;
  readonly facts: Facts;
}

export interface TokenUsage {
  readonly input: Quantity;
  readonly output: Quantity;
  readonly cacheRead: Quantity;
  readonly cacheCreation: Quantity;
  readonly total: Quantity;
}

export type Cost =
  { readonly state: "reported"; readonly amount: Quantity } | { readonly state: "not_reported" };

export interface Alternative {
  /** Its place in the set, from 1, in the order the calls were made. */
  readonly index: number;
  readonly status: AlternativeStatus;
  readonly answeredBy: string | null;
  readonly turns: Quantity;
  readonly tokens: TokenUsage;
  readonly cost: Cost;
  /** The earlier alternatives, by their places, this call was asked to differ from. */
  readonly differsFrom: readonly number[];
  readonly proposed: Proposed | null;
  readonly failed: { readonly cause: string; readonly detail: string } | null;
}

export interface ConceptSet {
  readonly name: string;
  readonly setId: string;
  readonly model: string;
  readonly roles: readonly string[];
  readonly parts: boolean;
  readonly seed: number;
  /** What the seed is, in the record's own words. */
  readonly seedMeaning: string;
  readonly claudeVersion: string;
  /** The commit of the checkout the set was made from, or ``null`` where there was none. */
  readonly commit: string | null;
  readonly briefSha256: string;
  readonly asked: Quantity;
  readonly stoppedOn: StoppedOn | null;
  /** How many calls the set's record holds. */
  readonly calls: Quantity;
  /**
   * Whether the server sent the alternatives. It sends none of a set that stopped on marked
   * material, and ``alternatives`` is then empty.
   */
  readonly shown: boolean;
  readonly alternatives: readonly Alternative[];
}

const SHA256 = /^[0-9a-f]{64}$/;

function oneOf<T extends string>(raw: unknown, all: readonly T[], what: string): T {
  const value = text(raw, what);
  if (!all.includes(value as T)) throw new FieldError(`${what} is not one the record knows`);
  return value as T;
}

function texts(raw: unknown, what: string): readonly string[] {
  return list(raw, what).map((one) => text(one, what));
}

function digest(raw: unknown, what: string): string {
  const value = text(raw, what);
  if (!SHA256.test(value)) throw new FieldError(`${what} is not a sha256`);
  return value;
}

/** The record's own pair, with the unit the record gives that field: never a bare number. */
function pair(raw: unknown, unit: string, what: string, read = whole): Quantity {
  const given = record(raw, what);
  if (given.unit !== unit) throw new FieldError(`${what} is not in ${unit}`);
  const value = read(given.value, what);
  if (value < 0) throw new FieldError(`${what} is below zero`);
  return requireQuantity({ value, unit });
}

function stoppedOn(raw: unknown): StoppedOn | null {
  return raw === null ? null : oneOf(raw, STOPS, "why the set stopped");
}

/**
 * How each call ended, sent exactly for a set the server shows. It shows none of a set whose
 * record says a call showed marked material, whichever of the record's fields says so; and a
 * set that says it stopped for that is never one it shows.
 */
function statusesWhenShown(
  row: Readonly<Record<string, unknown>>,
  stopped: StoppedOn | null,
): readonly AlternativeStatus[] | null {
  const shown = flag(row.shown, "whether the calls are shown");
  if (shown !== Object.hasOwn(row, "statuses") || (shown && stopped === MARKED_MATERIAL))
    throw new FieldError("how the calls ended is sent for a set that is not shown");
  if (!shown) return null;
  return list(row.statuses, "the calls").map((s) => oneOf(s, STATUSES, "how a call ended"));
}

/** The stop a set records when a call showed marked material. */
export const MARKED_MATERIAL: StoppedOn = "canary_seen";

function setRow(raw: unknown): SetRow {
  const row = record(raw, "a set's row");
  const name = text(row.name, "a set's name");
  if (Object.hasOwn(row, "error"))
    return { kind: "refused", name, reason: text(row.error, "the reason") };
  const stopped = stoppedOn(row.stopped_on);
  return {
    kind: "read",
    name,
    model: text(row.model, "the model"),
    roles: texts(row.roles, "a role"),
    parts: flag(row.parts, "whether components are listed"),
    asked: pair(row.asked, "1", "how many were asked for"),
    calls: pair(row.calls, "1", "how many calls were recorded"),
    stoppedOn: stopped,
    statuses: statusesWhenShown(row, stopped),
  };
}

function guarded<T>(what: string, read: () => T): T {
  try {
    return read();
  } catch (error) {
    if (error instanceof FieldError) throw new ShapeError(`${what}: ${error.message}`);
    throw error;
  }
}

/** The listing: every set the folder holds, in the server's order. */
export function conceptListing(value: unknown): readonly SetRow[] {
  return guarded("a listing of concept alternatives", () =>
    list(record(value).sets, "the sets").map(setRow),
  );
}

function coverage(raw: unknown): Coverage {
  const given = record(raw, "the coverage");
  const state = oneOf(given.state, ["shown", "not_shown"] as const, "the coverage's state");
  if (state === "not_shown") return { state, reason: text(given.reason, "the reason") };
  return {
    state,
    requirements: list(given.requirements, "the requirements").map((one) => {
      const row = record(one, "a requirement");
      return {
        requirement: text(row.requirement, "a requirement"),
        contributing: list(row.contributing, "the contributing criteria").map((c) => {
          const contribution = record(c, "a contributing criterion");
          return {
            module: text(contribution.module, "a module"),
            criterion: text(contribution.criterion, "a criterion"),
          };
        }),
        modules: texts(row.modules, "a module"),
      };
    }),
  };
}

function count(raw: unknown, what: string): Quantity {
  return pair(raw, "1", what);
}

function proposed(raw: unknown): Proposed {
  const given = record(raw, "the plan's facts");
  const facts = record(given.facts, "the counts");
  const optional = (value: unknown, what: string) => (value === null ? null : count(value, what));
  return {
    planSha256: digest(given.plan_sha256, "the plan's digest"),
    modulesByRole: Object.entries(record(given.modules_by_role, "the modules by role")).map(
      ([role, modules]) => [role, texts(modules, "a module")] as const,
    ),
    interfaces: list(given.interfaces, "the interfaces").map((one) => {
      const face = record(one, "an interface");
      return {
        id: text(face.id, "an interface's id"),
        ownerRole: text(face.owner_role, "an interface's role"),
        quantities: count(face.quantities, "an interface's quantities"),
        consumers: face.consumers === null ? null : texts(face.consumers, "a module"),
      };
    }),
    coverage: coverage(given.coverage),
    facts: {
      modules: count(facts.modules, "the modules"),
      rolesWithAModule: count(facts.roles_with_a_module, "the roles"),
      interfaces: count(facts.interfaces, "the interfaces"),
      interfaceQuantities: count(facts.interface_quantities, "the interface quantities"),
      systemRequirements: optional(facts.system_requirements, "the system requirements"),
      contributingCriteria: optional(facts.contributing_criteria, "the contributing criteria"),
    },
  };
}

function cost(raw: unknown): Cost {
  const given = record(raw, "the cost");
  const state = oneOf(given.state, ["reported", "not_reported"] as const, "the cost's state");
  if (state === "not_reported") return { state };
  return { state, amount: pair(given, "USD", "the cost", number) };
}

function alternative(raw: unknown): Alternative {
  const given = record(raw, "an alternative");
  const status = oneOf(given.status, STATUSES, "how a call ended");
  const tokens = record(given.tokens, "the tokens");
  const token = (key: string) => pair(tokens[key], "token", "a token count");
  const failed = given.failed === null ? null : record(given.failed, "the failure");
  const read: Alternative = {
    index: whole(given.index, "an alternative's place"),
    status,
    answeredBy: given.answered_by === null ? null : text(given.answered_by, "the model"),
    turns: count(given.turns, "the turns"),
    tokens: {
      input: token("input"),
      output: token("output"),
      cacheRead: token("cache_read"),
      cacheCreation: token("cache_creation"),
      total: token("total"),
    },
    cost: cost(given.cost),
    differsFrom: list(given.differs_from, "the earlier alternatives").map((n) =>
      whole(n, "an alternative's place"),
    ),
    proposed: given.proposed === null ? null : proposed(given.proposed),
    failed:
      failed === null
        ? null
        : {
            cause: text(failed.cause, "the cause"),
            detail: text(failed.detail, "the detail"),
          },
  };
  // The record holds a plan exactly for a proposed call and a failure exactly for a failed one.
  if ((status === "proposed") !== (read.proposed !== null))
    throw new FieldError("a proposed alternative holds its plan's facts, and no other does");
  if ((status === "failed") !== (read.failed !== null))
    throw new FieldError("a failed alternative says why, and no other does");
  return read;
}

/** One set, as the server sends it: its name and its record less every plan. */
export function conceptSet(value: unknown): ConceptSet {
  return guarded("a set of concept alternatives", () => {
    const answer = record(value);
    const given = record(answer.record, "the record");
    const harness = record(given.harness, "the checkout");
    const shown = flag(answer.shown, "whether the alternatives are sent");
    const stopped = stoppedOn(given.stopped_on);
    // Nothing of an alternative is sent for a set the server does not show, and a set that
    // says it stopped on marked material is never one it shows.
    if (shown !== Object.hasOwn(given, "alternatives") || (shown && stopped === MARKED_MATERIAL))
      throw new FieldError("the alternatives are sent for a set that is not shown");
    const alternatives = shown ? list(given.alternatives, "the alternatives").map(alternative) : [];
    alternatives.forEach((one, at) => {
      if (one.index !== at + 1) throw new FieldError("the alternatives are not numbered in order");
    });
    const calls = shown
      ? requireQuantity({ value: alternatives.length, unit: "1" })
      : pair(answer.calls, "1", "how many calls were recorded");
    return {
      name: text(answer.name, "the set's name"),
      setId: text(given.set_id, "the set's id"),
      model: text(given.model, "the model"),
      roles: texts(given.roles, "a role"),
      parts: flag(given.parts, "whether components are listed"),
      seed: whole(given.seed, "the seed"),
      seedMeaning: text(given.seed_meaning, "what the seed is"),
      claudeVersion: text(given.claude_version, "the binary's version"),
      commit: harness.commit === null ? null : text(harness.commit, "the commit"),
      briefSha256: digest(given.brief_sha256, "the brief's digest"),
      asked: count(given.asked, "how many were asked for"),
      stoppedOn: stopped,
      calls,
      shown,
      alternatives,
    };
  });
}
