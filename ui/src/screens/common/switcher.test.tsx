// @vitest-environment happy-dom
/**
 * A screen no longer draws its own list of runs: the run is chosen once, in the navigation, for
 * every screen. A screen that still mounts the switcher draws nothing there.
 */
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { RunListing } from "../../api/records";
import { RunSwitcher } from "./RunSwitcher";

const RUN: RunListing = {
  root: 0,
  name: "bench-12",
  runId: "bench-12",
  manifestId: "m",
  gateMode: "on",
  osLayer: null,
  error: null,
  started: "2026-11-16T19:52:00Z",
};

describe("a screen's own run switcher", () => {
  it("draws nothing: the navigation's chooser is the one place a run is chosen", () => {
    const html = renderToStaticMarkup(
      <RunSwitcher
        runs={[RUN, { ...RUN, name: "bench-13" }]}
        chosen={RUN}
        labels={new Map()}
        area="orchestration"
        slug="run-timeline"
        allShown
        showAll={() => undefined}
      />,
    );
    expect(html).toBe("");
  });
});
