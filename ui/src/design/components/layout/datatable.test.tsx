// @vitest-environment happy-dom
/**
 * A table shows the columns a reader needs: one a screen marks secondary waits under "Columns"
 * until asked for, and a row's long prose opens under it on demand, never in a cell.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it } from "vitest";

import { DataTable, type DataTableColumn } from "./DataTable";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

interface Doc {
  readonly name: string;
  readonly digest: string;
  readonly why: string | null;
}

const ROWS: readonly Doc[] = [
  { name: "Mechanical rules", digest: "98f3ece1", why: "Approved by the owner on 20 Nov." },
  { name: "Control guide", digest: "7a0061fc", why: null },
  { name: "Review checklist", digest: "c90862e7", why: "Changed since approved." },
];

const COLUMNS: readonly DataTableColumn<Doc>[] = [
  { key: "name", label: "Document", render: (d) => d.name },
  { key: "digest", label: "Fingerprint", render: (d) => d.digest, secondary: true },
];

let root: Root | null = null;

afterEach(() => {
  act(() => {
    root?.unmount();
  });
  root = null;
  document.body.replaceChildren();
});

function mount(details?: (d: Doc) => string | null): HTMLElement {
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  act(() => {
    root?.render(
      <DataTable
        label="Documents"
        columns={COLUMNS}
        rows={ROWS}
        rowKey={(d) => d.name}
        {...(details === undefined ? {} : { details })}
      />,
    );
  });
  return host;
}

const headers = (host: HTMLElement) =>
  [...host.querySelectorAll("thead th")].map((th) => th.textContent);

describe("a secondary column", () => {
  it("is not drawn until a person asks for it under Columns", () => {
    const host = mount();
    expect(headers(host)).toEqual(["Document"]);
    expect(host.textContent).not.toContain("98f3ece1");
    expect(host.querySelector(".pg-columns summary")?.textContent).toBe("Columns");
    const box = host.querySelector<HTMLInputElement>('.pg-columns input[type="checkbox"]');
    act(() => {
      box?.click();
    });
    expect(headers(host)).toEqual(["Document", "Fingerprint"]);
    expect(host.textContent).toContain("98f3ece1");
  });

  it("leaves a table with no secondary column without the Columns menu", () => {
    const host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
    act(() => {
      root?.render(
        <DataTable
          label="Plain"
          columns={COLUMNS.slice(0, 1)}
          rows={ROWS}
          rowKey={(d) => d.name}
        />,
      );
    });
    expect(host.querySelector(".pg-columns")).toBeNull();
  });
});

describe("a row's details", () => {
  it("open under the row from its chevron and close again; a row with none has no chevron", () => {
    const host = mount((d) => d.why);
    const toggles = [...host.querySelectorAll<HTMLButtonElement>("button.pg-more")];
    expect(toggles).toHaveLength(2);
    expect(host.querySelector(".pg-row-details")).toBeNull();
    act(() => {
      toggles[0]?.click();
    });
    const opened = host.querySelector(".pg-row-details td");
    expect(opened?.textContent).toBe("Approved by the owner on 20 Nov.");
    expect(opened?.getAttribute("colspan")).toBe("2");
    expect(toggles[0]?.getAttribute("aria-expanded")).toBe("true");
    act(() => {
      toggles[0]?.click();
    });
    expect(host.querySelector(".pg-row-details")).toBeNull();
  });

  it("mark every other row for the zebra, the details row aside", () => {
    const host = mount((d) => d.why);
    act(() => {
      host.querySelector<HTMLButtonElement>("button.pg-more")?.click();
    });
    const marks = [...host.querySelectorAll("tbody tr:not(.pg-row-details)")].map((tr) =>
      tr.classList.contains("pg-row-even"),
    );
    expect(marks).toEqual([false, true, false]);
  });
});
