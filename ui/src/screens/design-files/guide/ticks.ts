/**
 * What a person ticked, kept in this browser for this guide alone: a guide whose bytes changed is
 * another guide and starts with nothing ticked. A browser that keeps nothing still ticks for the
 * page's life.
 */
import { createContext, useCallback, useContext, useState } from "react";

import { readStored, writeStored } from "../../../shell/prefs";

export interface Ticks {
  readonly has: (id: string) => boolean;
  readonly set: (id: string, on: boolean) => void;
}

export const TicksContext = createContext<Ticks>({ has: () => false, set: () => undefined });
export const useTicks = (): Ticks => useContext(TicksContext);

const keyOf = (sha256: string): string => `physgate.guide.${sha256.slice(0, 16)}`;

function read(key: string): ReadonlySet<string> {
  try {
    const held: unknown = JSON.parse(readStored(key) ?? "[]");
    return new Set(
      Array.isArray(held) ? held.filter((v): v is string => typeof v === "string") : [],
    );
  } catch {
    return new Set();
  }
}

export function useGuideTicks(sha256: string): Ticks {
  const key = keyOf(sha256);
  const [state, setState] = useState(() => ({ key, on: read(key) }));
  const on = state.key === key ? state.on : read(key);
  const set = useCallback(
    (id: string, ticked: boolean) => {
      setState((was) => {
        const next = new Set(was.key === key ? was.on : read(key));
        if (ticked) next.add(id);
        else next.delete(id);
        writeStored(key, JSON.stringify([...next].sort()));
        return { key, on: next };
      });
    },
    [key],
  );
  return { has: (id) => on.has(id), set };
}
