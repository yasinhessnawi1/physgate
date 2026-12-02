import { Id } from "../data/Id";
import { type TechnicalRow, TechnicalDetails } from "../data/TechnicalDetails";
import { Icon } from "../icons/Icon";

/** What a failed check of bytes was about. */
export type IntegrityKind = "file" | "drawing" | "library" | "simulation" | "seal" | "queue";

/** One plain sentence per kind: what it means and what to do, in the reader's words. */
export const INTEGRITY_WORDS: Readonly<Record<IntegrityKind, string>> = {
  file: "This file changed after the run recorded it. Do not use it; ask the operator.",
  drawing: "The part changed after this drawing was made. Do not use this drawing.",
  library: "This rule file changed after it was approved.",
  simulation: "This simulation's data changed after it was recorded, so it is not shown.",
  seal: "The agent's record of this try is damaged or changed.",
  queue: "This item changed while you were looking. Reload before deciding.",
};

/**
 * A check of bytes that failed, said in words: a red banner with an icon and one sentence. It is
 * silent while the check holds (``broken`` false draws nothing), so a fingerprint that matches
 * never reaches the page. The fingerprints that differ, when the screen has them, sit in the
 * warning's own fold, whole.
 */
export function IntegrityWarning({
  kind,
  broken,
  recorded,
  found,
  subject,
}: {
  readonly kind: IntegrityKind;
  /** Whether the check failed. False draws nothing. */
  readonly broken: boolean;
  /** The fingerprint the record holds. */
  readonly recorded?: string | null;
  /** The fingerprint of the bytes read now. */
  readonly found?: string | null;
  /** Which file or record it is, by name. */
  readonly subject?: string;
}) {
  if (!broken) return null;
  const rows: TechnicalRow[] = [];
  if (subject !== undefined) rows.push(["Which", <Id key="which" value={subject} copy={false} />]);
  if (recorded !== undefined && recorded !== null)
    rows.push(["Recorded", <Id key="recorded" value={recorded} />]);
  if (found !== undefined && found !== null)
    rows.push(["Found now", <Id key="found" value={found} />]);
  return (
    <div className="pg-banner pg-banner-error pg-integrity" role="alert" data-integrity={kind}>
      <Icon name="octagon-x" size={16} />
      <span className="pg-banner-title">{INTEGRITY_WORDS[kind]}</span>
      {rows.length > 0 && <TechnicalDetails rows={rows} summary="What differs" />}
    </div>
  );
}
