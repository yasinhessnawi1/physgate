/**
 * The words the screens use, from the one table the inline explanations read: first the control,
 * firmware and electronics terms a mechanical engineer meets here, then physgate's words for its
 * own parts. The gate's nine checks and the queue's reasons for asking a person are listed in
 * their groups from their own tables. Above them, a picture of how a run goes, and a search field
 * that narrows every group at once.
 */
import { useEffect, useId, useState } from "react";

import { SOURCES } from "../../api/queue";
import { CHECK_NAMES } from "../../api/run";
import {
  GLOSSARY,
  GLOSSARY_GROUPS,
  type GlossaryEntry,
} from "../../design/components/help/glossary";
import { Icon, type IconName } from "../../design/components/icons/Icon";
import type { ViewProps } from "../../shell/header";
import { CHECK_WORDS } from "../../words/checks";
import { SOURCE_WORDS } from "../../words/queue";
import "./glossary.css";

const ENTRIES: readonly GlossaryEntry[] = Object.values(GLOSSARY);

/** How a run goes, one step per box: what the picture at the top of the page shows. */
export const RUN_STEPS: readonly { icon: IconName; step: string; label: string }[] = [
  { icon: "file-text", step: "Brief", label: "what to design" },
  { icon: "network", step: "Design tasks", label: "split by design area" },
  { icon: "bot", step: "AI agent", label: "does one task" },
  { icon: "shield-check", step: "Physics gate", label: "checks the numbers" },
  { icon: "eye", step: "Reviewer", label: "a second AI reads it" },
  { icon: "user-round", step: "You", label: "sign off what matters" },
];

/** Whether an entry's word or its line holds every word of ``query``, in any case. */
export function matches(term: string, means: string, query: string): boolean {
  const text = `${term} ${means}`.toLowerCase();
  return query
    .toLowerCase()
    .split(/\s+/)
    .filter((word) => word !== "")
    .every((word) => text.includes(word));
}

interface Row {
  readonly term: string;
  readonly means: string;
}

/** Every row of a group: its table entries, then, for two groups, the rows of their own tables. */
function rowsOf(group: (typeof GLOSSARY_GROUPS)[number]): readonly Row[] {
  const rows: Row[] = ENTRIES.filter((e) => e.group === group).map((e) => ({
    term: e.term,
    means: e.means,
  }));
  if (group === "The gate and its verdicts")
    rows.push(
      ...CHECK_NAMES.map((name) => ({
        term: CHECK_WORDS[name].name,
        means: CHECK_WORDS[name].explains,
      })),
    );
  if (group === "The queue")
    rows.push(
      ...SOURCES.map((source) => ({
        term: SOURCE_WORDS[source].kind,
        means: SOURCE_WORDS[source].why,
      })),
    );
  return rows;
}

export default function Glossary({ setHeader }: ViewProps) {
  const [query, setQuery] = useState("");
  const searchId = useId();
  useEffect(() => {
    setHeader({ title: "Glossary" });
  }, [setHeader]);
  const groups = GLOSSARY_GROUPS.map((group) => ({
    group,
    rows: rowsOf(group).filter((row) => matches(row.term, row.means, query)),
  })).filter((g) => g.rows.length > 0);
  return (
    <div className="pg-screen pg-glossary">
      <p className="pg-screen-lead">
        What the words on these screens mean. A dotted word on any screen shows its line on hover.
      </p>
      <figure className="pg-card pg-panel pg-glossary-flow">
        <figcaption className="pg-panel-title">How a run goes</figcaption>
        <ol className="pg-glossary-steps">
          {RUN_STEPS.map((s) => (
            <li key={s.step} className="pg-glossary-step">
              <Icon name={s.icon} size={20} />
              <strong>{s.step}</strong>
              <span>{s.label}</span>
            </li>
          ))}
        </ol>
      </figure>
      <label className="pg-field pg-glossary-search" htmlFor={searchId}>
        <Icon name="search" />
        <span className="pg-visually-hidden">Search the glossary</span>
        <input
          id={searchId}
          type="search"
          value={query}
          placeholder="Search, for example: phase margin"
          onChange={(event) => {
            setQuery(event.target.value);
          }}
        />
      </label>
      {groups.length === 0 && <p className="pg-panel-empty">No word matches this search.</p>}
      {groups.map(({ group, rows }) => (
        <section key={group} className="pg-card pg-panel" aria-label={group}>
          <h2 className="pg-panel-title">{group}</h2>
          <dl className="pg-glossary-list">
            {rows.map((row) => (
              <div key={row.term} className="pg-glossary-entry">
                <dt>{row.term}</dt>
                <dd>{row.means}</dd>
              </div>
            ))}
          </dl>
        </section>
      ))}
    </div>
  );
}
