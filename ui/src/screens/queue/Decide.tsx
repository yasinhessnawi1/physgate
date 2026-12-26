/**
 * Approve or reject an open item, or, on a disputed value or a failed contract, choose one of its
 * two positions. Each button opens a confirmation that says first, in one sentence, what is
 * recorded and by whom; then the exact line the queue writes, echoing the note as it is typed;
 * what the server checks first and does not write; and what follows: what the item says the verb
 * will do where the run acts on decisions, and otherwise nothing else in it. A rejection
 * needs a reason, and so does an approve the server refuses without one. What the attempt assumed,
 * and the module's rounds before a restart, stand above the buttons. What the page showed of the item goes with the decision, so the server refuses
 * it if the item changed meanwhile. Approve and the domain's value bind only to sealed work, so
 * both are disabled while a transcript does not hold its seal; approve also while the item links
 * none, but on an item raised after its run's end, which binds its digest alone.
 */
import { useMemo, useState } from "react";

import type { Result } from "../../api/client";
import {
  AFTER_RUN_SOURCES,
  APPROVE_NEEDS_REASON,
  type Consequence,
  isBlank,
  type ItemView,
  offeredPositions,
  type Position,
  type Resolved,
  type Verb,
} from "../../api/queue";
import { Button, type Confirmation } from "../../design/components/actions/Button";
import { Quantity } from "../../design/components/data/Quantity";
import { ErrorState } from "../../design/components/status/States";
import { usePaletteEntries } from "../../shell/palette";
import {
  assumedLead,
  assumedWhy,
  chooseWords,
  consequenceWords,
  decidedWords,
  effectWords,
  DECISION_COPY,
  decisionSummary,
  earlierDecisionWords,
  earlierRoundWords,
  POSITION_WORDS,
  reasonRule,
  setAsideLine,
  supersededOutcome,
  UNSEALED_WORDS,
} from "../../words/queue";
import { countOf } from "../../words/count";
import { nodeLabel, quantityLabel } from "../../words/humanise";
import { dayAndMinute, utc } from "../../words/runs";
import { lineToWrite, whyNot } from "./model";
import { useRunPhase } from "./runPhase";
import { RunStateNote } from "./RunStateNote";

/** The approve button's label, on the button and in the palette. */
function approveLabelOf(consequence: Consequence | null): `${string}…` {
  return consequence === null ? "Approve…" : consequenceWords(consequence).approveLabel;
}

export function Decide({
  view,
  runId,
  operator,
  holdsToken,
  send,
  onDecided,
  supersededBy,
}: {
  readonly view: ItemView;
  readonly runId: string;
  readonly operator: string | null;
  /** Whether this page holds the action token; without it, it can only read. */
  readonly holdsToken: boolean;
  readonly send: (verb: Verb, note: string, position?: Position) => Promise<Result<Resolved>>;
  readonly onDecided: () => void;
  /** The item whose choice reopened a module this one is about, when a reopen superseded it. */
  readonly supersededBy?: string | undefined;
}) {
  const [answer, setAnswer] = useState<Result<Resolved> | null>(null);
  const phase = useRunPhase();
  // The buttons and the command palette open the same confirmation, under the same rules.
  const [opened, setOpened] = useState<Verb | Position | null>(null);
  const why = whyNot(operator, holdsToken);
  // The server refuses approve and the domain's value on a transcript that does not hold its seal,
  // and on an item that links none, but for one raised after its run's end: a drawing's release
  // or a failing bill-of-materials line binds bytes or a verdict no session gave, so an approve
  // of it binds the item's digest alone.
  const unsealed =
    view.trajectories.some((t) => t.status !== "holds") ||
    (view.trajectories.length === 0 && !AFTER_RUN_SOURCES.includes(view.item.source));
  const approveWhy = why ?? (unsealed ? UNSEALED_WORDS.approve : null);
  // A primitive, so the palette's entries are recomputed exactly when the label changes.
  const approveLabel = approveLabelOf(view.item.consequence);
  const entries = useMemo(
    () => [
      {
        id: "queue-approve",
        section: "This item",
        label: approveLabel,
        disabledBecause: approveWhy,
        run: () => {
          setOpened("approve");
        },
      },
      {
        id: "queue-reject",
        section: "This item",
        label: "Reject…",
        disabledBecause: why,
        run: () => {
          setOpened("reject");
        },
      },
    ],
    [why, approveWhy, approveLabel],
  );
  usePaletteEntries(entries);

  // A choice is offered where its button can be pressed; the domain's value needs a held seal.
  const positionWhy = (position: Position): string | null =>
    position === "domain" ? (why ?? (unsealed ? UNSEALED_WORDS.domain : null)) : why;
  // Beside the buttons: what each decision that can be taken now will do, from the item's own
  // record; on an item a reopen superseded, only what the run does with a decision on it.
  const consequence = view.item.consequence;
  const live = (key: string): boolean =>
    key === "approve"
      ? approveWhy === null
      : key === "reject"
        ? why === null
        : key === "note"
          ? true
          : positionWhy(key as Position) === null;
  const stated = consequence === null ? [] : effectWords(consequence).filter((e) => live(e.key));
  const shown: readonly { readonly key: string; readonly text: string }[] =
    supersededBy !== undefined
      ? [{ key: "superseded", text: supersededOutcome(supersededBy, view.item.source) }]
      : stated.length > 1
        ? stated
        : [];
  const choices = consequence === null ? null : consequenceWords(consequence);
  const approveNeedsReason = APPROVE_NEEDS_REASON.includes(view.item.source);
  const assumptions = view.item.assumptions ?? [];
  const rounds = view.item.earlierRounds ?? [];
  const confirmation = (verb: Verb, position?: Position): Confirmation => {
    const who = operator ?? "no one";
    const { consequence } = view.item;
    const chosen = position === undefined ? undefined : consequence?.onChoose?.[position];
    const binds = verb === "approve" || position === "domain";
    return {
      title:
        position !== undefined
          ? `Choose ${POSITION_WORDS[position].toLowerCase()}?`
          : verb === "approve"
            ? "Approve this item?"
            : "Reject this item?",
      summary: (note) => decisionSummary(who, verb, view.item.decisionRequired, note, position),
      writes: (note) =>
        (verb === "approve" && approveNeedsReason && isBlank(note)
          ? null
          : lineToWrite(view, verb, note, who, position)) ?? "nothing until the reason is written",
      check:
        `that the item is still the one shown (its digest ${view.itemSha256}) and that each of ` +
        `its ${countOf(view.trajectories.length, "transcript")} ` +
        (binds ? "still holds its seal" : "reads as it did when shown"),
      // What follows: the item's own consequence where the run acts on decisions, else nothing;
      // on an item a reopen superseded, a decision is recorded only, whatever it says.
      outcome:
        supersededBy !== undefined
          ? supersededOutcome(supersededBy, view.item.source)
          : position !== undefined
            ? chosen === undefined || consequence === null
              ? DECISION_COPY.then
              : chooseWords(consequence, chosen)
            : choices === null
              ? DECISION_COPY.then
              : verb === "approve"
                ? choices.approve
                : choices.reject,
      recordedAs: operator === null ? "no operator: this page names none" : `${operator} (human)`,
      confirmLabel: verb === "approve" ? "Approve" : verb === "reject" ? "Reject" : "Choose",
      ...(verb === "reject" || (verb === "approve" && approveNeedsReason)
        ? { needsReason: true }
        : { takesNote: true }),
      children: (
        <>
          {/* On a run that is not going, its state: the decision waits for a resume. */}
          <RunStateNote />
          <p className="pg-dialog-note">
            One line appended to queue_decisions.jsonl in run {runId}. This cannot be edited or
            undone; the item closes. The time is stamped when it is written, beside the time this
            server showed you the item if it still holds it, so the record says how long the
            decision took.
          </p>
        </>
      ),
      onConfirm: (note) => {
        setAnswer(null);
        // A position goes with a choice alone: approve and reject are sent as they always were.
        const sent = position === undefined ? send(verb, note) : send(verb, note, position);
        void sent.then((result) => {
          setAnswer(result);
          if (result.ok) onDecided();
        });
      },
    };
  };

  return (
    <section className="pg-queue-decide" aria-label="Decide">
      {/* First, so a page that cannot decide says so before anything else of the item. */}
      {why !== null && <p className="pg-queue-why-not">{why}</p>}
      {assumptions.length > 0 && (
        <section className="pg-queue-assumed" aria-label="Values this try assumed">
          <p>{assumedLead(assumptions.length, consequence?.onApprove === "merge_attempt")}</p>
          <ul className="pg-list">
            {assumptions.map((a) => (
              <li key={`${a.nodeId}/${a.name}`} className="pg-list-row">
                <span className="pg-list-row-main">
                  {quantityLabel(a.name)} · {nodeLabel(a.nodeId)}
                </span>
                <Quantity {...a.q} />
                <p className="pg-panel-note">{assumedWhy(a)}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
      {rounds.length > 0 && (
        <details className="pg-details pg-queue-rounds">
          <summary>This module was started again: its earlier rounds</summary>
          <ul className="pg-list">
            {rounds.map((r) => (
              <li key={r.round}>
                {earlierRoundWords(r)}
                {r.decisions.map((one) => (
                  <p key={one.itemId} className="pg-panel-note">
                    {earlierDecisionWords(one)}
                  </p>
                ))}
              </li>
            ))}
          </ul>
        </details>
      )}
      <div className="pg-queue-actions">
        <Button
          variant="act"
          label={approveLabel}
          confirm={confirmation("approve")}
          disabledBecause={approveWhy}
          open={opened === "approve"}
          onOpenChange={(open) => {
            setOpened(open ? "approve" : null);
          }}
        />
        <Button
          variant="reject"
          label="Reject…"
          confirm={confirmation("reject")}
          disabledBecause={why}
          open={opened === "reject"}
          onOpenChange={(open) => {
            setOpened(open ? "reject" : null);
          }}
        />
        {offeredPositions(view.item.source).map((position) => (
          <Button
            key={position}
            variant="act"
            label={`Choose ${POSITION_WORDS[position].toLowerCase()}…`}
            confirm={confirmation("choose", position)}
            disabledBecause={positionWhy(position)}
            open={opened === position}
            onOpenChange={(open) => {
              setOpened(open ? position : null);
            }}
          />
        ))}
      </div>
      {shown.length > 0 && (
        <ul className="pg-queue-effects">
          {shown.map((effect) => (
            <li key={effect.key} data-verb={effect.key}>
              {effect.text}
            </li>
          ))}
        </ul>
      )}
      <p className="pg-panel-note">
        {reasonRule(view.item.source)} {setAsideLine(phase === "going")}
      </p>
      {answer !== null &&
        (answer.ok ? (
          <p className="pg-queue-recorded" role="status">
            Recorded: {decidedWords(answer.value)}, by {answer.value.resolvedBy},{" "}
            <span title={utc(answer.value.ts)}>{dayAndMinute(answer.value.ts)}</span>
          </p>
        ) : (
          <ErrorState title="The decision was refused" {...answer.refusal} />
        ))}
    </section>
  );
}
