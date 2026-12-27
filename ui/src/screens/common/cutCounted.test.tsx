/** A cost that is a lower bound only for a response cut off that the totals count says that. */
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { costRecord } from "../../api/records";
import { tokens } from "../../api/run";
import { CostCaveat, CUT_COUNTED, CUT_OFF } from "./cost";

const LINE = {
  usd: "1.00",
  nok: "10.00",
  basis: "list_price",
  prices_date: "2026-12-01",
  partial: false,
  rows: [],
  lower_bound: true,
};
const USAGE = {
  input_tokens: 1,
  output_tokens: 1,
  cache_read_input_tokens: 0,
  cache_creation_input_tokens: 0,
};
const said = (more: object) =>
  renderToStaticMarkup(<CostCaveat cost={costRecord({ ...LINE, ...more })} />);

describe("a response cut off that the totals count", () => {
  it("is the reason given, and no call is said to be unread", () => {
    const text = said({ cut_short_in_binary_totals: { "builder:s1:1": USAGE } });
    expect(text).toContain(CUT_COUNTED);
    expect(text).not.toContain("0 calls");
    expect(text).not.toContain(CUT_OFF);
  });

  it("changes nothing for a line with none, or with one in no total", () => {
    expect(said({ cut_short_in_binary_totals: {} })).toContain("0 calls");
    expect(said({ not_in_binary_totals_billing_unknown: { a: USAGE } })).toContain(CUT_OFF);
    expect(said({ not_in_binary_totals_billing_unknown: { a: USAGE } })).not.toContain(CUT_COUNTED);
  });

  it("is read from the token account too", () => {
    const account = {
      by_attribution: {},
      by_kind: {},
      total: USAGE,
      not_in_binary_totals_billing_unknown: {},
    };
    expect(tokens(account).cutCounted).toBeUndefined();
    const read = tokens({ ...account, cut_short_in_binary_totals: { "builder:s1:1": USAGE } });
    expect(Object.keys(read.cutCounted ?? {})).toEqual(["builder:s1:1"]);
  });
});
