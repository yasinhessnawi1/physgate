// @vitest-environment happy-dom
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { type RunConfig, runConfig } from "../../api/records";
import { PairedRun } from "./PairedRun";
import { differences } from "./pairing";

const RECORDED = {
  run_id: "one",
  gate_mode: "on",
  harness: { commit: "c".repeat(40), clean: true },
  auth: "api_key",
  brief_sha256: "a",
  seed: 7,
  models: {
    decomposition: "model-x",
    roles: { control: "model-x", electrical: "model-x" },
    reviewers: { control: "model-y" },
  },
  bounds: { session_max_turns: 20 },
  reviewers: "paired",
  held_out_canaries: ["token-one"],
  os_layer: null,
};
const read = (over: Record<string, unknown> = {}): RunConfig =>
  runConfig({ manifest_id: "m", config: { ...RECORDED, ...over } });
const other = (over: Record<string, unknown> = {}) =>
  read({ run_id: "two", gate_mode: "observe", ...over });

function drawn(chosen: RunConfig, candidate: RunConfig): string {
  const host = document.createElement("div");
  host.innerHTML = renderToStaticMarkup(
    <PairedRun
      chosen={chosen}
      candidates={[["0/two", candidate]]}
      labels={new Map()}
      pairKey={null}
      pairHref={() => "#"}
    />,
  );
  return host.textContent.replace(/\s+/g, " ");
}

describe("two runs of one brief and seed are told apart by what they record", () => {
  it("differ in nothing else where every recorded setting is the same", () => {
    expect(differences(read(), other())).toEqual([]);
    expect(drawn(read(), other())).toContain("Every other setting compared here is the same.");
  });

  it("names the commit, each model and any other setting that differs", () => {
    const found = differences(
      read(),
      other({
        harness: { commit: "d".repeat(40), clean: true },
        models: { ...RECORDED.models, roles: { control: "model-z", electrical: "model-x" } },
        bounds: { session_max_turns: 30 },
        reviewers: "off",
      }),
    );
    expect(found).toHaveLength(4);
    const words = drawn(read(), other({ reviewers: "off", harness: { commit: null } }));
    expect(words).toContain("Also differs:");
    expect(words).toContain("The harness commit");
    expect(words).toContain("Who reviews the work");
    expect(words).not.toContain("only the gate mode differs");
    expect(words).not.toContain("is the same.");
  });

  it("names the state of the harness's checkout where one was changed and the other was not", () => {
    const changed = other({ harness: { ...RECORDED.harness, clean: false } });
    expect(differences(read(), changed)).toEqual(["The state of the harness's checkout"]);
    expect(drawn(read(), changed)).not.toContain("is the same.");
  });

  it("counts a setting only one of the two recorded as a difference", () => {
    expect(differences(read(), other({ skills: "on" }))).toHaveLength(1);
    expect(differences(read({ skills: "on" }), other())).toHaveLength(1);
  });

  it("does not depend on the order a record's fields are written in", () => {
    const turned = {
      reviewers: { control: "model-y" },
      roles: { electrical: "model-x", control: "model-x" },
      decomposition: "model-x",
    };
    expect(differences(read(), other({ models: turned }))).toEqual([]);
    const one = { bounds: { session_max_turns: 20, session_wall_clock_s: 60 } };
    const same = { bounds: { session_wall_clock_s: 60, session_max_turns: 20 } };
    expect(differences(read(one), other(same))).toEqual([]);
  });

  it("carries nothing of what was withheld, and says that it is not compared", () => {
    const withheld = { held_out_canaries: ["token-two"], withheld_whole: ["/somewhere"] };
    expect(JSON.stringify(other(withheld))).not.toMatch(/token-|somewhere/);
    expect(drawn(read(), other(withheld))).toContain(
      "What was withheld from the sessions is not compared here.",
    );
  });

  it("says that the rest is not known where a configuration was not read whole", () => {
    const { recorded, ...bare } = other();
    expect(recorded).toBeDefined();
    expect(differences(read(), bare)).toBeNull();
    expect(drawn(read(), bare)).toContain("What else differs is not known.");
  });
});
