/**
 * The run every screen shows, chosen once, at the top of the navigation: a button naming the run
 * with its status as a colour and an icon, and a searchable list of every run on this machine.
 * Choosing one keeps the screen and sets the address's ``run``, which every screen reads, and the
 * navigation's links carry it on. A link that names a run still opens that run.
 *
 * This is the chooser as drawn; the registry hands the shell the one that reads the runs
 * (``screens/common/RunSwitcher``), since the shell imports no screen code.
 */
import { type KeyboardEvent, useEffect, useId, useMemo, useRef, useState } from "react";

import type { RunListing } from "../api/records";
import { ToneDot, type Tone } from "../design/components/layout/Card";
import { Icon, type IconName } from "../design/components/icons/Icon";
import { PHASE_BADGES } from "../design/components/status/RunPhaseBadge";
import type { RunLabel } from "../words/runs";
import type { Phase } from "../words/standing";
import { hrefFor, type Route } from "./route";

/** A phase's colour, icon and word: going is live, waiting is amber, a halt is red, ended green. */
export const PHASE_LOOK: Readonly<Record<Phase, { tone: Tone; icon: IconName; word: string }>> = {
  going: { tone: "live", icon: "activity", word: "In progress" },
  "waiting-person": {
    tone: "warn",
    icon: PHASE_BADGES["waiting-person"][0],
    word: "Waiting for you",
  },
  "waiting-limit": {
    tone: "warn",
    icon: PHASE_BADGES["waiting-limit"][0],
    word: "Waiting for the usage limit",
  },
  stopped: { tone: "fail", icon: PHASE_BADGES.stopped[0], word: "Appears stopped" },
  halted: { tone: "fail", icon: PHASE_BADGES.halted[0], word: "Halted" },
  "halt-owed": { tone: "fail", icon: PHASE_BADGES["halt-owed"][0], word: "Halt owed" },
  done: { tone: "pass", icon: "check", word: "Ended" },
};

export interface ChooserRun {
  readonly key: string;
  readonly label: string;
  readonly detail: string;
  /** Where it stands, once read; ``undefined`` until then or when it could not be read. */
  readonly phase: Phase | undefined;
  /** Why the server could not read the run; ``null`` for a run it reads. */
  readonly error: string | null;
}

/** The runs as the chooser lists them, in the run list's order. */
export function chooserRuns(
  runs: readonly RunListing[],
  labels: ReadonlyMap<string, RunLabel>,
  phases: ReadonlyMap<string, Phase>,
): readonly ChooserRun[] {
  return runs.map((run) => {
    const key = `${String(run.root)}/${run.name}`;
    const label = labels.get(key);
    return {
      key,
      label: label?.label ?? `Run ${run.name}`,
      detail: label?.detail ?? "",
      phase: phases.get(key),
      error: run.error,
    };
  });
}

/** The runs whose label or detail holds every word of ``needle``, in any case. */
export function matching(runs: readonly ChooserRun[], needle: string): readonly ChooserRun[] {
  const words = needle
    .toLowerCase()
    .split(/\s+/)
    .filter((w) => w !== "");
  return runs.filter((run) => {
    const text = `${run.label} ${run.detail}`.toLowerCase();
    return words.every((w) => text.includes(w));
  });
}

/** The run a screen shows: the one the address names, else the first the server reads. */
export function chosenKey(runs: readonly ChooserRun[], wanted: string | null): string | null {
  const readable = runs.filter((r) => r.error === null);
  return (readable.find((r) => r.key === wanted) ?? readable[0])?.key ?? null;
}

/** The address of ``route``'s screen over the run ``key``: the run replaced, the rest dropped. */
export function chooseHref(route: Route, key: string): string {
  return hrefFor(route.area, route.view, new URLSearchParams({ run: key }));
}

function Status({ phase }: { readonly phase: Phase | undefined }) {
  if (phase === undefined) return <ToneDot tone="quiet" word="Status not read yet" />;
  const look = PHASE_LOOK[phase];
  return (
    <span className="pg-chooser-status" data-phase={phase}>
      <ToneDot tone={look.tone} word={look.word} />
      <Icon name={look.icon} size={12} />
      <span className="pg-chooser-status-word" aria-hidden="true">
        {look.word}
      </span>
    </span>
  );
}

/**
 * The chooser drawn from its runs: a button, and the list it opens with a search field. Up and
 * Down move through the runs, Enter chooses, Escape closes and returns to the button.
 */
export function RunChooserView({
  runs,
  chosen,
  onChoose,
  open,
  onOpen,
  named,
}: {
  readonly runs: readonly ChooserRun[];
  readonly chosen: string | null;
  readonly onChoose: (key: string) => void;
  readonly open: boolean;
  readonly onOpen: (open: boolean) => void;
  /** The run's key, named before the runs are read: on a screen that reads none until opened. */
  readonly named?: string;
}) {
  const id = useId();
  const [needle, setNeedle] = useState("");
  const [active, setActive] = useState(0);
  const button = useRef<HTMLButtonElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const shown = useMemo(() => matching(runs, needle), [runs, needle]);
  const current = runs.find((r) => r.key === chosen);
  useEffect(() => {
    if (open) field.current?.focus();
  }, [open]);
  const close = () => {
    onOpen(false);
    setNeedle("");
    button.current?.focus();
  };
  const choose = (run: ChooserRun | undefined) => {
    if (run === undefined || run.error !== null) return;
    onChoose(run.key);
    close();
  };
  const onKey = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActive((a) => (shown.length === 0 ? 0 : (a + step + shown.length) % shown.length));
    } else if (event.key === "Enter") {
      event.preventDefault();
      choose(shown[active]);
    } else if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      close();
    }
  };
  const optionId = (i: number) => `${id}-run-${String(i)}`;
  return (
    <nav className="pg-chooser" aria-label="Runs">
      <button
        ref={button}
        type="button"
        className="pg-chooser-button pg-hit"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={`${id}-list`}
        title={current?.detail}
        onClick={() => {
          onOpen(!open);
        }}
      >
        <span className="pg-chooser-over">Run</span>
        <span className="pg-chooser-current">
          {current === undefined ? (
            <span className="pg-chooser-label">
              {named === undefined
                ? runs.length === 0
                  ? "Choose a run"
                  : "No run yet"
                : `Run ${named.split("/").slice(1).join("/")}`}
            </span>
          ) : (
            <>
              <Status phase={current.phase} />
              <span className="pg-chooser-label">{current.label}</span>
            </>
          )}
        </span>
        <Icon name="chevrons-up-down" size={14} />
      </button>
      <div className="pg-chooser-pop" hidden={!open}>
        <label className="pg-chooser-search">
          <Icon name="search" size={13} />
          <span className="pg-visually-hidden">Search the runs</span>
          <input
            ref={field}
            type="search"
            role="combobox"
            aria-expanded={open}
            aria-controls={`${id}-list`}
            aria-autocomplete="list"
            aria-activedescendant={shown.length === 0 ? undefined : optionId(active)}
            placeholder="Search runs"
            value={needle}
            onChange={(event) => {
              setNeedle(event.target.value);
              setActive(0);
            }}
            onKeyDown={onKey}
          />
        </label>
        <ul className="pg-chooser-list" role="listbox" id={`${id}-list`} aria-label="Runs">
          {shown.map((run, i) => (
            <li
              key={run.key}
              id={optionId(i)}
              role="option"
              aria-selected={run.key === chosen}
              aria-disabled={run.error !== null}
              className={[
                "pg-run-link",
                "pg-chooser-option",
                i === active ? "pg-chooser-active" : "",
                run.key === chosen ? "pg-run-link-on" : "",
              ]
                .filter((c) => c !== "")
                .join(" ")}
              title={run.error ?? run.detail}
              onMouseDown={(event) => {
                event.preventDefault();
              }}
              onClick={() => {
                choose(run);
              }}
            >
              <Status phase={run.phase} />
              <span className="pg-chooser-label">{run.label}</span>
              {run.error !== null && <span className="pg-chooser-why">Could not be read</span>}
            </li>
          ))}
          {shown.length === 0 && <li className="pg-chooser-none">No run matches.</li>}
        </ul>
      </div>
    </nav>
  );
}
