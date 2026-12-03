/**
 * Which of the navigation's groups are open. The navigation is the app's frame: it never scrolls
 * as a page does, so a window too short for every group shows some closed, and a person opens the
 * one they want. What a person closes stays closed in this browser; the group of the screen shown
 * is always open, so the way back to where you are is never hidden.
 */
import { readStored, writeStored } from "./prefs";

export const NAV_CLOSED_KEY = "physgate.nav.closed";

/** The groups a person closed, as stored; none when nothing is stored or it cannot be read. */
export function closedGroups(stored: string | null): ReadonlySet<string> {
  if (stored === null || stored === "") return new Set();
  return new Set(stored.split(",").filter((id) => /^[a-z]+$/.test(id)));
}

export function readClosed(store?: () => Storage): ReadonlySet<string> {
  return closedGroups(readStored(NAV_CLOSED_KEY, store));
}

export function writeClosed(closed: ReadonlySet<string>, store?: () => Storage): void {
  writeStored(NAV_CLOSED_KEY, [...closed].sort().join(","), store);
}

/** Whether a group is drawn open: the screen's own group always, any other unless closed. */
export function groupOpen(
  id: string,
  active: string | undefined,
  closed: ReadonlySet<string>,
  fitted: ReadonlySet<string>,
): boolean {
  return id === active || (!closed.has(id) && !fitted.has(id));
}

/**
 * The next group to close so the navigation fits the window: the lowest open one that is neither
 * the screen's own group nor the one the person has just opened. ``null`` when none is left, and
 * the navigation then scrolls rather than hiding the way back.
 */
export function nextToFit(
  order: readonly string[],
  isOpen: (id: string) => boolean,
  active: string | undefined,
  justOpened: string | null,
): string | null {
  for (let i = order.length - 1; i >= 0; i -= 1) {
    const id = order[i];
    if (id !== undefined && id !== active && id !== justOpened && isOpen(id)) return id;
  }
  return null;
}
