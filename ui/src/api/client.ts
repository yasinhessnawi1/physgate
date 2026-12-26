/**
 * The API client. Every response is either the record, checked at this boundary, or the
 * server's refusal with its reason: a view receives one or the other, never a partial record.
 */
import type { Refusal } from "../design/components/status/States";

export type Result<T> =
  { readonly ok: true; readonly value: T } | { readonly ok: false; readonly refusal: Refusal };

/** Raised by a guard when a response is not the shape the server promises. */
export class ShapeError extends Error {
  constructor(what: string) {
    super(`the server's answer is not ${what}`);
    this.name = "ShapeError";
  }
}

function refusalOf(status: number, body: unknown): Refusal {
  const record = typeof body === "object" && body !== null ? (body as Record<string, unknown>) : {};
  const context: Record<string, string> = {};
  for (const [key, value] of Object.entries(record)) {
    if (key !== "error") context[key] = String(value);
  }
  const error =
    typeof record.error === "string" ? record.error : `the server answered ${String(status)}`;
  return { status, error, context };
}

async function request(path: string, options: ReadOptions = {}): Promise<Result<string>> {
  const { timeoutMs, signal } = options;
  if (timeoutMs === undefined && signal === undefined) return answered(path, undefined);
  // The whole read, the answer's body included, is given up once the time has passed, or when
  // the caller stops it.
  const stop = new AbortController();
  const stopped = () => {
    stop.abort();
  };
  signal?.addEventListener("abort", stopped);
  if (signal?.aborted === true) stop.abort();
  const timer = timeoutMs === undefined ? undefined : setTimeout(stopped, timeoutMs);
  try {
    return await answered(path, stop.signal);
  } catch (error) {
    if (!stop.signal.aborted) throw error;
    // Stopped by the caller, or else by the time passing.
    const why =
      signal?.aborted === true || timeoutMs === undefined
        ? "the read was stopped"
        : `the server did not answer within ${String(Math.round(timeoutMs / 1000))} s`;
    return { ok: false, refusal: { status: 0, error: why, context: {} } };
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", stopped);
  }
}

async function answered(path: string, signal: AbortSignal | undefined): Promise<Result<string>> {
  const response = await fetch(path, {
    headers: { Accept: "application/json" },
    credentials: "omit",
    ...(signal === undefined ? {} : { signal }),
  });
  const text = await response.text();
  if (response.ok) return { ok: true, value: text };
  let body: unknown = {};
  try {
    body = JSON.parse(text);
  } catch {
    body = {};
  }
  return { ok: false, refusal: refusalOf(response.status, body) };
}

function guarded<T>(text: string, guard: (value: unknown) => T): Result<T> {
  try {
    return { ok: true, value: guard(JSON.parse(text)) };
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    return { ok: false, refusal: { status: 0, error: message, context: {} } };
  }
}

/** How a read may be bounded. */
export interface ReadOptions {
  /** Give the read up, as a refusal, when the server has not answered within this many ms. */
  readonly timeoutMs?: number;
  /** Stop the read, as a refusal, when this signal is aborted (a page that left the record). */
  readonly signal?: AbortSignal;
}

/** One JSON document, held to ``guard``. */
export async function getJson<T>(
  path: string,
  guard: (value: unknown) => T,
  options: ReadOptions = {},
): Promise<Result<T>> {
  const answer = await request(path, options);
  return answer.ok ? guarded(answer.value, guard) : answer;
}

/**
 * A text document as the server sent it, unparsed: for a file the page hands on as text (a
 * schematic the viewer draws), never one it shows as a record.
 */
export async function getText(path: string, options: ReadOptions = {}): Promise<Result<string>> {
  return request(path, options);
}

/** A JSON-lines document: every line held to ``guard``; one bad line refuses the whole. */
export async function getLines<T>(
  path: string,
  guard: (value: unknown) => T,
  options: ReadOptions = {},
): Promise<Result<readonly T[]>> {
  const answer = await request(path, options);
  if (!answer.ok) return answer;
  const lines = answer.value.split("\n").filter((line) => line !== "");
  return guarded(`[${lines.join(",")}]`, (value) => {
    if (!Array.isArray(value)) throw new ShapeError("a list of records");
    return value.map(guard);
  });
}

/**
 * This page's action token, held in memory only. No route serves it: the operator opens the
 * address ``physgate ui --operator`` printed, whose fragment (``#act=…``) a browser never sends
 * to a server, and the page takes it from there once, at start.
 */
let held: string | null = null;

/** Whether this page was reloaded without a token: a reload forgets the one held in memory. */
let lostOnReload = false;

/** How the browser came to this page: "reload" when a person reloaded it. */
function navigationType(win: Window): string | null {
  const entry = win.performance.getEntriesByType("navigation")[0] as
    { readonly type?: string } | undefined;
  return entry?.type ?? null;
}

/** The fragment the operator's address carries the token in. */
export const ACT_FRAGMENT = "#act=";

/**
 * Take the action token from this page's address, if it carries one, and clear it from the
 * address bar, so the token is in memory only and not in the address a person might copy.
 */
export function takeTokenFromAddress(win: Window = window): void {
  const { hash, pathname, search } = win.location;
  if (!hash.startsWith(ACT_FRAGMENT)) {
    // Never stored anywhere: a reload starts with no token, and the page says why.
    lostOnReload = held === null && navigationType(win) === "reload";
    return;
  }
  lostOnReload = false;
  const token = decodeURIComponent(hash.slice(ACT_FRAGMENT.length));
  held = token === "" ? null : token;
  win.history.replaceState(null, "", `${pathname}${search}`);
}

/**
 * Take the token also when the operator's address is opened in a tab that shows this page already:
 * only the fragment differs, so the browser loads nothing. The view the page was on stays, and the
 * token leaves the address bar as it does on a load. Added before the shell listens, so the shell
 * never reads the token as the address of a view.
 */
export function takeTokenWhenOpenedAgain(win: Window = window): void {
  win.addEventListener("hashchange", (event) => {
    if (!win.location.hash.startsWith(ACT_FRAGMENT)) return;
    takeTokenFromAddress(win);
    const before = event.oldURL.indexOf("#");
    const view = before === -1 ? "" : event.oldURL.slice(before);
    if (view !== "" && !view.startsWith(ACT_FRAGMENT))
      win.history.replaceState(null, "", `${win.location.pathname}${win.location.search}${view}`);
  });
}

/** The action token this page holds, or ``null`` when it was opened without the operator's address. */
export function actToken(): string | null {
  return held;
}

/** Whether this page holds no token because it was reloaded, which forgets the one it held. */
export function tokenLostOnReload(): boolean {
  return lostOnReload;
}

/** Forget the token: for tests, which share one module between cases. */
export function forgetToken(): void {
  held = null;
  lostOnReload = false;
}

/** The name of the ``<meta>`` element naming the operator decisions are recorded under. */
export const OPERATOR_META = "physgate-operator";

/**
 * Who decisions taken here are recorded under, as the server put it in this page, or ``null`` when
 * the server was started without naming anyone, in which case nothing can be decided here.
 */
export function pageOperator(doc: Document = document): string | null {
  const meta = doc.querySelector<HTMLMetaElement>(`meta[name="${OPERATOR_META}"]`);
  return meta === null || meta.content === "" ? null : meta.content;
}

/** The header an action carries the token back in. */
export const ACT_TOKEN_HEADER = "X-Physgate-Act-Token";

/**
 * The one request that acts: a JSON body posted to ``path`` with this page's action token. The
 * browser sends the page's own origin with it. The answer is held to ``guard``, or is the
 * server's refusal with its reason; a page with no token sends nothing.
 */
export async function postAction<T>(
  path: string,
  body: string,
  guard: (value: unknown) => T,
  token: string | null = actToken(),
): Promise<Result<T>> {
  if (token === null)
    return {
      ok: false,
      refusal: {
        status: 0,
        error: "this page carries no action token, so it cannot act",
        context: {},
      },
    };
  const response = await fetch(path, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      [ACT_TOKEN_HEADER]: token,
    },
    body,
    credentials: "omit",
  });
  const text = await response.text();
  if (response.ok) return guarded(text, guard);
  let parsed: unknown = {};
  try {
    parsed = JSON.parse(text);
  } catch {
    parsed = {};
  }
  return { ok: false, refusal: refusalOf(response.status, parsed) };
}
