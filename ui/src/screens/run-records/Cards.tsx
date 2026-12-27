/**
 * What a run spent, as AI usage: per model at a price sheet's list prices, and per design task and
 * try, and per kind of spender, from the token account, with the account's own total. A row is
 * named by the task and try its session ran for, never by the session's id: the ids and the cache
 * columns are in the technical details. Routing is shown, at zero when it is zero. No figure here
 * is summed in the view.
 */
import type { RunEvent } from "../../api/events";
import type { CostRecord } from "../../api/records";
import type { Tokens, Usage } from "../../api/run";
import { Quantity } from "../../design/components/data/Quantity";
import { SourceChip } from "../../design/components/data/SourceChip";
import { type Source, sourceAttribute } from "../../design/components/data/source";
import { Term } from "../../design/components/help/Term";
import { countOf } from "../../words/count";
import { modelName } from "../../words/humanise";
import { CostCaveat, CUT_COUNTED, CUT_OFF } from "../common/cost";

function tok(value: number) {
  return <Quantity value={value} unit="tok" />;
}

function UsageCells({ usage, cache }: { readonly usage: Usage; readonly cache: boolean }) {
  return (
    <>
      <td className="pg-num">{tok(usage.input)}</td>
      <td className="pg-num">{tok(usage.output)}</td>
      {cache && (
        <>
          <td className="pg-num">{tok(usage.cacheRead)}</td>
          <td className="pg-num">{tok(usage.cacheWrite)}</td>
        </>
      )}
    </>
  );
}

function UsageHead({ cache }: { readonly cache: boolean }) {
  return (
    <>
      <th scope="col" className="pg-num">
        Input
      </th>
      <th scope="col" className="pg-num">
        Output
      </th>
      {cache && (
        <>
          <th scope="col" className="pg-num">
            Cache read
          </th>
          <th scope="col" className="pg-num">
            Cache write
          </th>
        </>
      )}
    </>
  );
}

/** What a session's attribution reads as, by its id: "Sizing task, try 2". */
export type AttributionLabels = ReadonlyMap<string, string>;

/**
 * Each AI session's attribution named by the design task and try the log says it ran for: an
 * agent's session by its session-ended line, a review by its review line. A session the log does
 * not name is not given a task: it reads as a session, never a guess.
 */
export function attributionLabels(
  events: readonly RunEvent[],
  names: ReadonlyMap<string, string>,
): AttributionLabels {
  const labels = new Map<string, string>();
  for (const e of events) {
    if (e.kind === "session_ended")
      labels.set(
        `session:${e.sessionId}`,
        `${names.get(e.subtask) ?? "A design task"}, try ${String(e.attempt)}`,
      );
    else if (e.kind === "review_ran" && e.sessionId !== null)
      labels.set(
        `reviewer:${e.sessionId}`,
        `${names.get(e.subtask) ?? "A design task"} review, try ${String(e.attempt)}`,
      );
  }
  return labels;
}

/** An attribution as recorded, read: a task's try, a review, the planning, routing. */
export function attributionWords(key: string, labels?: AttributionLabels): string {
  const named = labels?.get(key);
  if (named !== undefined) return named;
  const [kind = key] = key.split(":");
  const words: Record<string, string> = {
    session: "An AI session",
    reviewer: "A review",
    decomposition: "Planning the design tasks",
    routing: "Routing",
  };
  return words[kind] ?? key;
}

/** How many AI sessions the account names: agents', reviewers' and the planning's. */
export function sessionsCounted(tokens: Tokens): number {
  return Object.keys(tokens.byAttribution).filter((key) =>
    /^(session|reviewer|decomposition):/.test(key),
  ).length;
}

/** The kinds of spender, in words. */
const KIND_WORDS: Readonly<Record<string, string>> = {
  session: "all AI agents",
  reviewer: "all reviews",
  decomposition: "all planning",
  routing: "all routing",
};

export function TokensCard({
  tokens,
  cost,
  source,
  labels,
}: {
  readonly tokens: Tokens;
  readonly cost: CostRecord | null;
  readonly source: Source;
  readonly labels?: AttributionLabels;
}) {
  const attributions = Object.entries(tokens.byAttribution);
  const bound = cost !== null && (cost.lowerBound || cost.cutShort.length > 0);
  return (
    <section
      className="pg-card pg-panel"
      aria-label="Tokens and cost"
      data-source={sourceAttribute(source)}
    >
      <header className="pg-panel-head">
        <h2 className="pg-panel-title">AI usage</h2>
      </header>
      {cost !== null && (
        <>
          {cost.partial && (
            <p className="pg-panel-note">Partial: some usage was read from an unfinished stream.</p>
          )}
          <details className="pg-details">
            <summary>{bound ? "Why at least?" : "Details"}</summary>
            <p className="pg-panel-note">
              {cost.basis === "list_price_estimate" ? (
                <>
                  A <Term term="list-price">list-price estimate</Term>, at the price sheet of{" "}
                  {cost.pricesDate}: the subscription is not billed per token.
                </>
              ) : (
                `The tokens at the list prices of the price sheet of ${cost.pricesDate}.`
              )}
              <CostCaveat cost={cost} />
            </p>
          </details>
          <div className="pg-table-wrap" role="region" aria-label="Cost by model" tabIndex={0}>
            <table className="pg-table" aria-label="By model">
              <thead>
                <tr>
                  <th scope="col">AI model</th>
                  <th scope="col" className="pg-num">
                    Output
                  </th>
                  <th scope="col" className="pg-num">
                    {cost.lowerBound ? "Cost, at least" : "Cost"}
                  </th>
                </tr>
              </thead>
              <tbody>
                {cost.rows.map((row) => (
                  <tr key={row.model}>
                    <td title={row.model}>{modelName(row.model)}</td>
                    <td className="pg-num">
                      <Quantity {...row.outputTokens} />
                    </td>
                    <td className="pg-num">
                      <Quantity {...row.usd} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <details className="pg-details">
        <summary>
          Usage by design task and try ({countOf(sessionsCounted(tokens), "AI session")})
        </summary>
        <div
          className="pg-table-wrap"
          role="region"
          aria-label="Tokens by attribution"
          tabIndex={0}
        >
          <table className="pg-table" aria-label="By attribution">
            <thead>
              <tr>
                <th scope="col">Spent by</th>
                <UsageHead cache={false} />
              </tr>
            </thead>
            <tbody>
              {attributions.map(([attribution, usage]) => (
                <tr key={attribution}>
                  <td>{attributionWords(attribution, labels)}</td>
                  <UsageCells usage={usage} cache={false} />
                </tr>
              ))}
              {Object.entries(tokens.byKind).map(([kind, usage]) => (
                <tr key={`kind-${kind}`} className="pg-subtotal">
                  <th scope="row">{KIND_WORDS[kind] ?? `all ${kind}`}</th>
                  <UsageCells usage={usage} cache={false} />
                </tr>
              ))}
              <tr className="pg-total">
                <th scope="row">the run</th>
                <UsageCells usage={tokens.total} cache={false} />
              </tr>
            </tbody>
          </table>
        </div>
      </details>
      {cost === null && Object.keys(tokens.cutCounted ?? {}).length > 0 && (
        <p className="pg-panel-note">{CUT_COUNTED}</p>
      )}
      {Object.keys(tokens.cutShort).length > 0 && (
        <>
          <p className="pg-panel-note">
            {cost === null && `${CUT_OFF} `}
            Cut off: these tokens are in no total above, nor in the totals the session reported;
            whether they were billed is not known.
          </p>
          <div className="pg-table-wrap" role="region" aria-label="Tokens cut off" tabIndex={0}>
            <table className="pg-table" aria-label="Cut off">
              <thead>
                <tr>
                  <th scope="col">Cut off in</th>
                  <UsageHead cache />
                </tr>
              </thead>
              <tbody>
                {Object.entries(tokens.cutShort).map(([attribution, usage]) => (
                  <tr key={attribution}>
                    <td>{attributionWords(attribution, labels)}</td>
                    <UsageCells usage={usage} cache />
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <details className="pg-details pg-technical">
        <summary>Technical details</summary>
        <div className="pg-table-wrap" role="region" aria-label="Tokens by session id" tabIndex={0}>
          <table className="pg-table" aria-label="By session id">
            <thead>
              <tr>
                <th scope="col">Recorded as</th>
                <UsageHead cache />
              </tr>
            </thead>
            <tbody>
              {attributions.map(([attribution, usage]) => (
                <tr key={attribution}>
                  <td className="mono">{attribution}</td>
                  <UsageCells usage={usage} cache />
                </tr>
              ))}
              <tr className="pg-total">
                <th scope="row">the run</th>
                <UsageCells usage={tokens.total} cache />
              </tr>
            </tbody>
          </table>
        </div>
        <SourceChip {...{ ...source, id: `${source.id} · token account` }} />
      </details>
    </section>
  );
}
