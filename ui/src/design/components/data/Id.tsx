import { createContext, useContext, useState } from "react";

import { Icon } from "../icons/Icon";

/**
 * Inside a "Technical details" fold every id is shown whole: the reader opened the fold to see
 * them, so a fingerprint there is not folded a second time.
 */
export const WholeIds = createContext(false);

const HEX = /^[0-9a-f]+$/i;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * Whether a value is a machine fingerprint rather than a name a person reads: a value given a
 * ``short`` cut it is longer than, a whole 40- or 64-character hex digest (a commit, a sha256),
 * a UUID (a session), or a value written ``sha256:…``. A number that happens to be hex (a seed
 * such as 20261101) and a hash its caller already cut are not: they stay plain.
 */
export function isFingerprint(value: string, short?: number): boolean {
  if (short !== undefined && value.length > short) return true;
  if ((value.length === 40 || value.length === 64) && HEX.test(value)) return true;
  if (UUID.test(value)) return true;
  return value.toLowerCase().startsWith("sha256:");
}

/**
 * A secondary identifier: a key, a hash or a record id, shown after the plain-words label, in
 * mono and smaller.
 *
 * A name (a file, a node, a run) is shown whole, and copyable unless ``copy`` is false. A
 * fingerprint (see ``isFingerprint``) is not shown by default: it reads as a small "Fingerprint"
 * toggle (a session's UUID reads "Id"), and the whole value, with its Copy button, opens on
 * click, before the toggle (which then reads "Hide"). The value stays in the page while closed,
 * hidden, so it is one click from being read and selected. Inside ``TechnicalDetails`` a fingerprint is shown whole at once. Copying is a
 * convenience; when the page may not write to the clipboard the id is still there to select.
 */
export function Id({
  value,
  copy = true,
  short,
  name,
}: {
  readonly value: string;
  readonly copy?: boolean;
  /** The value is a fingerprint, opened whole on demand, when it is longer than this. */
  readonly short?: number;
  /** What the id is ("manifest id"), so its toggle's name says what it opens. */
  readonly name?: string;
}) {
  const whole = useContext(WholeIds);
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const folded = !whole && isFingerprint(value, short);
  const shown = open || !folded;
  const copyButton = copy && (
    <button
      type="button"
      className="pg-id-copy pg-hit"
      aria-label={`Copy ${value}`}
      hidden={!shown}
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
  );
  if (!folded) {
    const plain = <span className="pg-id">{value}</span>;
    return copy ? (
      <span className="pg-id-wrap">
        {plain}
        {copyButton}
      </span>
    ) : (
      plain
    );
  }
  const word = UUID.test(value) ? "Id" : "Fingerprint";
  const what = name ?? word.toLowerCase();
  // The accessible name holds the visible word, so a reader who says what they see reaches it.
  const closed = name === undefined ? `Show the ${what}` : `${word}: show the ${what}`;
  return (
    <span className="pg-id-wrap pg-id-print" data-fingerprint="">
      <span className="pg-id" hidden={!open}>
        {value}
      </span>
      <button
        type="button"
        className="pg-id-whole pg-hit"
        aria-expanded={open}
        aria-label={open ? `Hide the ${what}` : closed}
        {...(name === undefined ? {} : { title: name })}
        onClick={() => {
          setOpen((was) => !was);
        }}
      >
        <Icon name="scan" size={12} /> {open ? "Hide" : word}
      </button>
      {copyButton}
    </span>
  );
}
