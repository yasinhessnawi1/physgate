/**
 * Choosing the run. The run is chosen once, at the top of the navigation, for every screen:
 * ``RunChooser`` reads the runs and where each stands and draws the shell's chooser; the registry
 * hands it to the shell. A screen that still mounts ``RunSwitcher`` draws nothing there; its
 * props are kept so every screen that mounts it builds unchanged.
 *
 * Where each run stands is read only while the list is open (and for the chosen run always), so
 * the chooser adds no reads to a screen nobody is choosing on.
 */
import { useEffect, useMemo, useRef, useState } from "react";

import type { RunListing } from "../../api/records";
import type { AreaId } from "../../shell/areas";
import type { Route } from "../../shell/route";
import { chooseHref, chooserRuns, RunChooserView } from "../../shell/RunChooser";
import type { RunLabel } from "../../words/runs";
import { type Phase, phaseOf } from "../../words/standing";
import { useStatuses } from "../home/data";
import { runListing } from "../../api/records";
import { useJson } from "./read";
import { runKey, useLabels } from "./runs";

export interface RunSwitcherProps {
  readonly runs: readonly RunListing[];
  readonly chosen: RunListing | undefined;
  readonly labels: ReadonlyMap<string, RunLabel>;
  readonly area: AreaId;
  readonly slug: string;
  /** The query to keep, the run replaced. */
  readonly keep?: URLSearchParams;
  readonly allShown: boolean;
  readonly showAll: () => void;
}

/** Nothing: the navigation's run chooser is the one place a run is chosen. */
export const RunSwitcher: (props: RunSwitcherProps) => null = () => null;

/**
 * The chooser over the runs the server lists, for the screen ``route`` shows. On a screen that
 * shows a run (``active``) it reads the run list and the chosen run's status; on any other it
 * reads nothing until the list is opened, and names the run the address or the navigation keeps.
 */
export function RunChooser({
  route,
  active,
  remembered,
  shown = null,
}: {
  readonly route: Route;
  readonly active: boolean;
  /** The run the navigation carries, when the address names none. */
  readonly remembered: string | null;
  /**
   * The run the screen says it shows, by its key: with no run in the address a screen chooses
   * its own, and the chooser names that one rather than asking for a choice.
   */
  readonly shown?: string | null;
}) {
  const [open, setOpen] = useState(false);
  const list = useJson(active || open ? "/api/runs" : null, runListing);
  const listed = useMemo(() => (list.result?.ok === true ? list.result.value : []), [list.result]);
  const labels = useLabels(listed, new Map());
  // A screen that shows a run reads it from the address alone, so the chooser does too; elsewhere
  // it names the run the navigation carries.
  const wanted = route.query.get("run") ?? (active ? shown : remembered);
  const readable = useMemo(() => listed.filter((r) => r.error === null), [listed]);
  // With no run named, a screen chooses its own (Home the run going, Settings the newest), so
  // the chooser names one only when a single run can be read and every screen shows it.
  const shownRun =
    readable.find((r) => runKey(r) === wanted) ??
    (wanted === null && readable.length === 1 ? (readable[0] ?? null) : null);
  const asked = useMemo(
    () => (open ? readable : shownRun === null ? [] : [shownRun]),
    [open, readable, shownRun],
  );
  const { found } = useStatuses(asked);
  const phases = useMemo(() => {
    const out = new Map<string, Phase>();
    for (const [k, status] of found) if (status.ok) out.set(k, phaseOf(status.value));
    return out;
  }, [found]);
  const runs = chooserRuns(listed, labels, phases);
  // Click outside the chooser closes it.
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (event: MouseEvent) => {
      if (box.current !== null && !box.current.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", away);
    return () => {
      document.removeEventListener("mousedown", away);
    };
  }, [open]);
  if (list.result?.ok === false || (list.result?.ok === true && listed.length === 0)) return null;
  return (
    <div ref={box} className="pg-chooser-box">
      <RunChooserView
        runs={runs}
        chosen={list.result === null || shownRun === null ? null : runKey(shownRun)}
        {...(list.result === null && wanted !== null ? { named: wanted } : {})}
        open={open}
        onOpen={setOpen}
        onChoose={(key) => {
          window.location.hash = chooseHref(route, key).slice(1);
        }}
      />
    </div>
  );
}
