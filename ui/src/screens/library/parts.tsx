/**
 * What the library's sections share: the address of a record, a role as one chip, a file's state
 * as a tag only when it says something (loud when the file changed after its approval), a fold
 * for the technical details, a digest shortened with the whole one copyable, and who promoted a
 * file and when, as recorded.
 */
import { type ReactNode, useCallback, useState } from "react";

import type { FileState, PromotionLine } from "../../api/library";
import { ActorBadge } from "../../design/components/actor/ActorBadge";
import { DOMAIN_KINDS, type Domain, DomainChip } from "../../design/components/data/DomainChip";
import { Icon } from "../../design/components/icons/Icon";
import { hrefFor } from "../../shell/route";
import { earlierVersionWords, LIBRARY_COPY, roleWord, STATE_FLAGS } from "../../words/library";
import { dayAndMinute, utc } from "../../words/runs";
import { STATE_TAGS } from "./model";

import "./library.css";

export const AREA = "reference";
export const SLUG = "library";

/** This screen's address with ``changes`` made to its query. */
export function withQuery(query: URLSearchParams, changes: Record<string, string | null>): string {
  const next = new URLSearchParams(query);
  for (const [key, value] of Object.entries(changes)) {
    if (value === null) next.delete(key);
    else next.set(key, value);
  }
  return hrefFor(AREA, SLUG, next);
}

export function go(href: string) {
  window.location.hash = href.slice(1);
}

function isDomain(role: string): role is Domain {
  return (DOMAIN_KINDS as readonly string[]).includes(role);
}

/**
 * A role, always as the same outlined chip: a domain's own chip (and colour) for the schema's
 * five domains, and the chip in the text colour for any other role.
 */
export function RoleTag({ role }: { readonly role: string }) {
  return isDomain(role) ? (
    <DomainChip domain={role} />
  ) : (
    <span className="pg-domain pg-domain-role">{roleWord(role)}</span>
  );
}

/**
 * A file's state, only where it says something. A file whose bytes match its newest approval shows
 * nothing. One put back to an older approval is a neutral tag, its sentence with the ``newer``
 * approval's date on hover and to a screen reader. A file changed after its approval is a red tag with its icon and words, its sentence on
 * hover and to a screen reader. Never approved, or not checkable, is a neutral tag.
 */
export function StateFlag({
  state,
  newer,
}: {
  readonly state: FileState;
  /** The newest approval of other text, where the file is an earlier approved version. */
  readonly newer: PromotionLine | null;
}) {
  if (state === "matches") return null;
  if (state === "differs")
    return (
      <span
        className="pg-lib-changed"
        data-state={state}
        title={LIBRARY_COPY.changedSinceApproved}
        role="note"
        aria-label={`${STATE_FLAGS.differs}. ${LIBRARY_COPY.changedSinceApproved}`}
      >
        <Icon name="git-compare" size={12} />
        {STATE_FLAGS.differs}
      </span>
    );
  if (state === "earlier") {
    const words = earlierVersionWords(newer?.promoted ?? null);
    return (
      <span
        className="pg-status"
        data-status-kind={STATE_TAGS.earlier}
        data-state={state}
        title={words}
        role="note"
        aria-label={`${STATE_FLAGS.earlier}. ${words}`}
      >
        <Icon name="clock" size={12} />
        {STATE_FLAGS.earlier}
      </span>
    );
  }
  return (
    <span className="pg-status" data-status-kind={STATE_TAGS[state]} data-state={state}>
      <Icon name="minus" size={12} />
      {STATE_FLAGS[state]}
    </span>
  );
}

/** Ids, paths and fingerprints, in a fold closed by default, placed last. */
export function Technical({ children }: { readonly children: ReactNode }) {
  return (
    <details className="pg-details pg-lib-tech">
      <summary>{LIBRARY_COPY.technical}</summary>
      {children}
    </details>
  );
}

/** A digest's first seven characters, the whole one on hover and copyable. */
export function ShortDigest({ value }: { readonly value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <span className="pg-id-wrap">
      <span className="pg-id pg-lib-digest" title={value}>
        {value.slice(0, 7)}
      </span>
      <button
        type="button"
        className="pg-id-copy pg-hit"
        aria-label={`Copy ${value}`}
        onClick={() => {
          void navigator.clipboard
            .writeText(value)
            .then(() => {
              setCopied(true);
            })
            .catch(() => {
              setCopied(false);
            });
        }}
      >
        {copied ? "Copied" : "Copy"}
      </button>
    </span>
  );
}

/** When a promotion was made, in the viewer's time zone, the UTC time on hover. */
export function PromotedAt({ line }: { readonly line: PromotionLine | null }) {
  if (line?.promoted === null || line?.promoted === undefined)
    return <span className="pg-muted">none</span>;
  return (
    <time dateTime={line.promoted} title={utc(line.promoted)}>
      {dayAndMinute(line.promoted)}
    </time>
  );
}

/** Who promoted it: a named person, as the line names them, never merged with another name. */
export function PromotedBy({ line }: { readonly line: PromotionLine | null }) {
  const name = line?.promotedBy ?? null;
  if (name === null || name.trim() === "") return <span className="pg-muted">none</span>;
  return <ActorBadge kind="human" name={name} size="sm" />;
}

/**
 * Focus ``element``, trying again on the next frames while it cannot take focus: the shell shows
 * its inspector region only after the record is put there, and an element in a hidden region
 * takes no focus. It gives up once the element is gone or after a second's worth of frames.
 */
function focusWhenShown(element: HTMLElement, frames = 60) {
  element.focus();
  if (document.activeElement === element || frames === 0 || !element.isConnected) return;
  requestAnimationFrame(() => {
    focusWhenShown(element, frames - 1);
  });
}

/**
 * Focus moves to the inspector's heading when a record opens there, so a keyboard reaches what
 * it opened without hunting for it. The heading is focusable by script only. The ref is a new
 * function for each record, so a heading drawn once its record is read is focused then too.
 */
export function useFocusOnOpen(key: string): (element: HTMLElement | null) => void {
  return useCallback(
    (element: HTMLElement | null) => {
      if (element !== null) focusWhenShown(element);
    },
    // The key is what changes the ref: each record opened is focused once.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [key],
  );
}
