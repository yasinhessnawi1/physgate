/** A count and its noun, in the right number: "1 edge", "4 nodes", "0 records". */
export function countOf(n: number, noun: string): string {
  return `${String(n)} ${noun}${n === 1 ? "" : "s"}`;
}

/**
 * How many decimals a cost is shown to: none from ten upward ("140 USD"), two below it, so a small
 * cost never reads as nothing ("0.25 USD", not "0 USD"). A cost is often a lower bound ("at
 * least"), so a whole figure is shown only when rounding does not raise it: 140.80 reads
 * "140.80", never "141", which would claim more than the records add up to. The exact figure
 * stays in the hover.
 */
export function costDecimals(value: number | string): number {
  const n = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(n) || Math.abs(n) < 10) return 2;
  return Math.round(n) <= n ? 0 : 2;
}
