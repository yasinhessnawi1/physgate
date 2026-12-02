import { Fragment, type ReactNode, useId, useMemo, useState } from "react";

import { Icon } from "../icons/Icon";

export interface DataTableColumn<Row> {
  readonly key: string;
  readonly label: string;
  /** Right-aligned, tabular mono. */
  readonly numeric?: boolean;
  /** A secondary id: mono and smaller. */
  readonly mono?: boolean;
  /** Sortable by this value; a column without it does not sort. */
  readonly sortValue?: (row: Row) => string | number;
  readonly render: (row: Row) => ReactNode;
  /** Its cell may wrap onto further lines (the default keeps cells on one line where they fit). */
  readonly wrap?: boolean;
  /**
   * Not shown until a person asks for it under "Columns": a column few readers need, such as a
   * fingerprint or a source. The screen marks it; the table hides it.
   */
  readonly secondary?: boolean;
}

export interface DataTableProps<Row> {
  /** The table's accessible name. */
  readonly label: string;
  readonly columns: readonly DataTableColumn<Row>[];
  readonly rows: readonly Row[];
  readonly rowKey: (row: Row) => string;
  /** The text a row is filtered by; with it, the table has a filter field. */
  readonly filterText?: (row: Row) => string;
  readonly selectedKey?: string | null;
  /** Shown when there are no rows, or none match the filter. */
  readonly empty?: ReactNode;
  /**
   * What a row says at length, opened under it on demand: long prose belongs here, not in a
   * cell. ``null`` for a row with nothing more to say.
   */
  readonly details?: (row: Row) => ReactNode;
}

/**
 * A dense table with a sticky header. Columns sort by their own value and the filter narrows the
 * rows by their text; neither changes a value shown. Numeric columns align right in tabular mono.
 * A column marked secondary is hidden until asked for under "Columns"; a row with details opens
 * them under itself from a chevron.
 */
export function DataTable<Row>({
  label,
  columns,
  rows,
  rowKey,
  filterText,
  selectedKey = null,
  empty,
  details,
}: DataTableProps<Row>) {
  const [sort, setSort] = useState<{ key: string; dir: "asc" | "desc" } | null>(null);
  const [filter, setFilter] = useState("");
  const [extra, setExtra] = useState<ReadonlySet<string>>(new Set());
  const [opened, setOpened] = useState<ReadonlySet<string>>(new Set());
  const filterId = useId();
  const secondary = columns.filter((c) => c.secondary === true);
  const visible = columns.filter((c) => c.secondary !== true || extra.has(c.key));
  const span = visible.length + (details === undefined ? 0 : 1);
  const shown = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    const kept =
      filterText === undefined || needle === ""
        ? [...rows]
        : rows.filter((row) => filterText(row).toLowerCase().includes(needle));
    const column = sort === null ? undefined : columns.find((c) => c.key === sort.key);
    const value = column?.sortValue;
    if (value === undefined || sort === null) return kept;
    return kept.sort((a, b) => {
      const [x, y] = [value(a), value(b)];
      const order =
        typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y));
      return sort.dir === "asc" ? order : -order;
    });
  }, [rows, filter, filterText, sort, columns]);
  return (
    <div className="pg-data-table">
      {secondary.length > 0 && (
        <details className="pg-columns">
          <summary className="pg-hit">Columns</summary>
          <fieldset className="pg-columns-menu">
            <legend className="pg-visually-hidden">Columns of {label} to show</legend>
            {secondary.map((column) => (
              <label key={column.key} className="pg-columns-item">
                <input
                  type="checkbox"
                  checked={extra.has(column.key)}
                  onChange={(event) => {
                    const next = new Set(extra);
                    if (event.target.checked) next.add(column.key);
                    else next.delete(column.key);
                    setExtra(next);
                  }}
                />
                {column.label}
              </label>
            ))}
          </fieldset>
        </details>
      )}
      {filterText !== undefined && (
        <label className="pg-table-filter" htmlFor={filterId}>
          <Icon name="filter" />
          <span className="pg-visually-hidden">Filter {label}</span>
          <input
            id={filterId}
            type="search"
            value={filter}
            placeholder="Filter"
            onChange={(event) => {
              setFilter(event.target.value);
            }}
          />
        </label>
      )}
      <div className="pg-table-wrap" role="region" aria-label={label} tabIndex={0}>
        <table className="pg-table" aria-label={label}>
          <thead>
            <tr>
              {details !== undefined && (
                <th scope="col" className="pg-th-more">
                  <span className="pg-visually-hidden">More</span>
                </th>
              )}
              {visible.map((column) => {
                const sorted = sort?.key === column.key ? sort.dir : null;
                return (
                  <th
                    key={column.key}
                    scope="col"
                    className={column.numeric === true ? "pg-num" : undefined}
                    aria-sort={
                      sorted === null ? undefined : sorted === "asc" ? "ascending" : "descending"
                    }
                  >
                    {column.sortValue === undefined ? (
                      column.label
                    ) : (
                      <button
                        type="button"
                        className="pg-th-sort pg-hit"
                        onClick={() => {
                          setSort({
                            key: column.key,
                            dir: sorted === "asc" ? "desc" : "asc",
                          });
                        }}
                      >
                        {column.label}
                        <Icon
                          name={
                            sorted === null
                              ? "chevrons-up-down"
                              : sorted === "asc"
                                ? "arrow-up"
                                : "arrow-down"
                          }
                          size={12}
                        />
                      </button>
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {shown.map((row, index) => {
              const key = rowKey(row);
              const more = details?.(row) ?? null;
              const open = more !== null && opened.has(key);
              return (
                <Fragment key={key}>
                  <tr
                    className={index % 2 === 1 ? "pg-row-even" : undefined}
                    aria-selected={selectedKey === null ? undefined : selectedKey === key}
                  >
                    {details !== undefined && (
                      <td className="pg-td-more">
                        {more !== null && (
                          <button
                            type="button"
                            className="pg-more pg-hit"
                            aria-expanded={open}
                            aria-label={open ? "Hide the details" : "Show the details"}
                            onClick={() => {
                              const next = new Set(opened);
                              if (open) next.delete(key);
                              else next.add(key);
                              setOpened(next);
                            }}
                          >
                            <Icon name="arrow-right" size={12} />
                          </button>
                        )}
                      </td>
                    )}
                    {visible.map((column) => (
                      <td
                        key={column.key}
                        className={
                          [
                            column.numeric === true ? "pg-num" : null,
                            column.mono === true ? "pg-id" : null,
                            column.wrap === true ? "pg-wrap" : null,
                          ]
                            .filter((c) => c !== null)
                            .join(" ") || undefined
                        }
                      >
                        {column.render(row)}
                      </td>
                    ))}
                  </tr>
                  {open && (
                    <tr className="pg-row-details">
                      <td colSpan={span}>{more}</td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
        {shown.length === 0 && empty !== undefined && <div className="pg-table-empty">{empty}</div>}
      </div>
    </div>
  );
}
