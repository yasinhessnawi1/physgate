/**
 * What the gate's per-check records say of each node.
 *
 * A node the server names the judging call of is read from that call alone: the one its accepted
 * try was merged on, or a later accepted one with a finding on it. Where the call's records name
 * the node they are its verdict; where none does, the node was checked together with others and
 * nothing was found on it, which is never a pass. Every other node is read from the latest gate
 * line that names it, as is a node whose call the records read here do not hold yet.
 *
 * The checks at the parts' release judge the values a person stated. They are read only for a node
 * the server names that call of, so a node a try wrote is never read from them.
 *
 * Fail if any record there failed, else warn, else pass; unchecked when every record there is
 * unchecked. A verdict over records of which some were left unchecked says so beside it ("pass ·
 * part unchecked"), since a pass over part of a node is not a pass over the node. A node no record
 * names and no call is known of has no verdict, which is never a pass.
 */
import type { NodeGate } from "../../api/graph";
import type { GateCheck } from "../../api/run";
import type { GateMode } from "../../design/components/verdict/GateMode";
import type { Verdict } from "../../design/components/verdict/verdict";
import { TOGETHER_WORDS } from "../../words/checks";

export interface NodeVerdict {
  readonly verdict: Verdict;
  /** Some, not all, of the node's records in that gate line were left unchecked. */
  readonly partUnchecked: boolean;
}

/** Checked together with others, with nothing found on the node: no verdict of its own. */
export const TOGETHER = "together";

export type NodeStanding = NodeVerdict | typeof TOGETHER;

type Judged = ReadonlyMap<string, NodeGate>;

const NONE: Judged = new Map();

/** The records that say how ``node`` stands, or that it was checked together with others. */
export function checksOf(
  node: string,
  checks: readonly GateCheck[],
  judged: Judged = NONE,
  release: readonly GateCheck[] = [],
): readonly GateCheck[] | typeof TOGETHER {
  const mine = checks.filter((c) => c.node === node);
  const gate = judged.get(node);
  if (gate !== undefined) {
    const call = [...checks, ...release].filter((c) => c.seq === gate.seq);
    const own = call.filter((c) => c.node === node);
    if (gate.named && own.length > 0) return own;
    if (!gate.named && own.length === 0 && call.length > 0) return TOGETHER;
  }
  const latest = Math.max(-1, ...mine.map((c) => c.seq));
  return mine.filter((c) => c.seq === latest);
}

export function nodeVerdicts(
  checks: readonly GateCheck[],
  judged: Judged = NONE,
  release: readonly GateCheck[] = [],
): ReadonlyMap<string, NodeStanding> {
  const nodes = new Set(judged.keys());
  for (const c of checks) if (c.node !== null) nodes.add(c.node);
  const found = new Map<string, NodeStanding>();
  for (const node of nodes) {
    const own = checksOf(node, checks, judged, release);
    if (own === TOGETHER) {
      found.set(node, TOGETHER);
      continue;
    }
    if (own.length === 0) continue;
    const outcomes = own.map((c) => c.outcome);
    const verdict: Verdict = outcomes.includes("fail")
      ? "fail"
      : outcomes.includes("warn")
        ? "warn"
        : outcomes.includes("pass")
          ? "pass"
          : "unchecked";
    found.set(node, {
      verdict,
      partUnchecked: verdict !== "unchecked" && outcomes.includes("unchecked"),
    });
  }
  return found;
}

/**
 * How a node stands in words, for the command palette: under observe the gate enforced nothing,
 * so it reads "would pass", never "pass"; a part-unchecked verdict says so.
 */
export function verdictWords(found: NodeStanding, mode: GateMode): string {
  if (found === TOGETHER) return TOGETHER_WORDS;
  const word =
    mode === "observe" && found.verdict !== "unchecked" ? `would ${found.verdict}` : found.verdict;
  return found.partUnchecked ? `${word} · part unchecked` : word;
}
