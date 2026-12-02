import { type KeyboardEvent, type ReactNode, useRef } from "react";

import { Icon, type IconName } from "../icons/Icon";

export interface TabDef<V extends string> {
  readonly value: V;
  readonly label: string;
  readonly icon?: IconName;
  /** A count shown beside the label, such as the rows the section holds. */
  readonly count?: number;
}

/** The id of the tab that names ``value``, for its panel's ``aria-labelledby``. */
export function tabId(idBase: string, value: string): string {
  return `${idBase}-tab-${value}`;
}

/** The id of the panel the tabs switch. */
export function panelId(idBase: string): string {
  return `${idBase}-panel`;
}

/**
 * Sections of one screen, as a tab list: the chosen tab underlined, the others one arrow key
 * away. A tab switches the whole section below it; a filter that narrows a list is a
 * ``Segmented`` instead. The screen keeps the chosen tab in its address, so a link, back and
 * forward open the same section: the tabs only report a choice.
 *
 * Keyboard: Left and Right move to the previous and next tab and choose it, wrapping at either
 * end; Home and End go to the first and last. Only the chosen tab is a tab stop.
 */
export function Tabs<V extends string>({
  tabs,
  value,
  onChange,
  label,
  idBase,
}: {
  readonly tabs: readonly TabDef<V>[];
  readonly value: V;
  readonly onChange: (value: V) => void;
  /** The tab list's accessible name. */
  readonly label: string;
  /** The prefix of the tabs' and the panel's ids; one per screen. */
  readonly idBase: string;
}) {
  const list = useRef<HTMLDivElement>(null);
  const move = (event: KeyboardEvent<HTMLButtonElement>, at: number) => {
    const last = tabs.length - 1;
    const to =
      event.key === "ArrowRight"
        ? at === last
          ? 0
          : at + 1
        : event.key === "ArrowLeft"
          ? at === 0
            ? last
            : at - 1
          : event.key === "Home"
            ? 0
            : event.key === "End"
              ? last
              : null;
    if (to === null) return;
    event.preventDefault();
    const next = tabs[to];
    if (next === undefined) return;
    onChange(next.value);
    list.current?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[to]?.focus();
  };
  return (
    <div className="pg-tabs" role="tablist" aria-label={label} ref={list}>
      {tabs.map((tab, i) => {
        const on = tab.value === value;
        return (
          <button
            key={tab.value}
            type="button"
            role="tab"
            id={tabId(idBase, tab.value)}
            className="pg-tab"
            aria-selected={on}
            aria-controls={panelId(idBase)}
            tabIndex={on ? 0 : -1}
            onClick={() => {
              onChange(tab.value);
            }}
            onKeyDown={(event) => {
              move(event, i);
            }}
          >
            {tab.icon !== undefined && <Icon name={tab.icon} />}
            <span>{tab.label}</span>
            {tab.count !== undefined && <span className="pg-tab-count">{tab.count}</span>}
          </button>
        );
      })}
    </div>
  );
}

/** The section the tabs switch, named by the chosen tab. */
export function TabPanel({
  idBase,
  value,
  children,
}: {
  readonly idBase: string;
  readonly value: string;
  readonly children?: ReactNode;
}) {
  return (
    <div
      className="pg-tab-panel"
      role="tabpanel"
      id={panelId(idBase)}
      aria-labelledby={tabId(idBase, value)}
    >
      {children}
    </div>
  );
}
