import type { GateMode } from "../design/components/verdict/GateMode";
import type { OsLayer } from "../design/components/system/OsLayerBadge";
import type { Source } from "../design/components/data/source";
import type { Phase, Standing } from "../words/standing";

/** A run as the top bar names it: its label, and the detail behind it. */
export interface RunName {
  readonly label: string;
  readonly detail: string;
  /** The run's key (``root/name``), so the navigation's chooser names the run the screen shows. */
  readonly key?: string;
}

/** What a view puts in the top bar: its title, and the record its figures come from. */
export interface Header {
  readonly title: string;
  readonly source?: Source;
  readonly gateMode?: GateMode;
  /** Whether the run's role sessions ran inside the OS layer (``null``: not recorded). */
  readonly osLayer?: OsLayer | null;
  readonly inProgress?: boolean;
  /** Where the run shown stands; drawn beside the gate mode when it is not going. */
  readonly phase?: Phase | undefined;
  /** Where the run shown stands, in words: its badge and, unless going, one sentence. */
  readonly standing?: Standing | undefined;
  /** The run shown, by its label; the chip leads with it. */
  readonly run?: RunName;
  /** No run exists yet, or the run could not be read: the chip says which, in words. */
  readonly runState?: "none" | "unread";
}

/** What the shell hands every view. */
export interface ViewProps {
  readonly setHeader: (header: Header) => void;
  readonly query: URLSearchParams;
}
