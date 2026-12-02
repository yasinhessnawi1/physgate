import { describe, expect, it } from "vitest";

import { graphViewWords } from "../screens/design-graph/DesignGraph";
import { costDecimals, countOf } from "./count";

describe("a count reads in the right number", () => {
  it("one is singular, any other number plural", () => {
    expect(countOf(1, "edge")).toBe("1 edge");
    expect(countOf(4, "node")).toBe("4 nodes");
    expect(countOf(0, "record")).toBe("0 records");
    expect(countOf(1, "transcript")).toBe("1 transcript");
    expect(countOf(2, "byte")).toBe("2 bytes");
  });

  it("the design graph's view line: four nodes and one edge", () => {
    expect(graphViewWords(4, 1, 5)).toBe("View: 4 nodes and 1 edge at revision r5.");
  });
});

describe("a cost is shown whole from ten upward, and never rounds a small one to nothing", () => {
  it("decimals by size", () => {
    // A lower bound is never rounded up: 140.80 would read 141, more than the records add up to.
    expect(costDecimals("140.80")).toBe(2);
    expect(costDecimals("140.20")).toBe(0);
    expect(costDecimals(12)).toBe(0);
    expect(costDecimals("0.25")).toBe(2);
    expect(costDecimals("not a number")).toBe(2);
  });
});
