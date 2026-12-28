/**
 * The design areas as a block diagram: one box per area, coloured by how its work ended, and an
 * arrow for each link the plan made, labelled with the agreed values it carries. Laid out left
 * to right with dagre, the layout the design graph uses; drawn as one SVG that scales to the
 * card. A screen reader gets the same as a list.
 */
import dagre, { type EdgeLabel, type GraphLabel, type NodeLabel } from "@dagrejs/dagre";
import { useMemo, useState } from "react";

import { type AreaMap as AreaMapData, undeclared } from "./glance";
import { MODULE_STATE, roleWords } from "./words";

const BOX_W = 200;
const BOX_H = 64;
const LABEL_H = 16;
/** Characters of a link's label drawn on the arrow; the whole is in its tooltip and the list. */
const LABEL_CHARS = 34;

export interface Placed {
  readonly width: number;
  readonly height: number;
  readonly boxes: readonly { readonly role: string; readonly x: number; readonly y: number }[];
  readonly arrows: readonly {
    readonly from: string;
    readonly to: string;
    readonly points: readonly { readonly x: number; readonly y: number }[];
    readonly label: { readonly x: number; readonly y: number } | null;
  }[];
}

/** Characters of a word drawn on one line of a box: what fits between its bar and its edge. */
export const BOX_CHARS = 28;

/** How an area's work ended, on as many lines as its box needs, each broken at a space. */
export function boxLines(word: string): readonly string[] {
  const lines: string[] = [];
  for (const part of word.split(" ")) {
    const last = lines.at(-1);
    if (last !== undefined && `${last} ${part}`.length <= BOX_CHARS)
      lines[lines.length - 1] = `${last} ${part}`;
    else lines.push(part);
  }
  return lines;
}

/** A link's words, cut to fit its arrow. */
export function shortCarries(carries: readonly string[]): string {
  const all = carries.join(", ");
  return all.length <= LABEL_CHARS ? all : `${all.slice(0, LABEL_CHARS - 1).trimEnd()}…`;
}

/** The diagram laid out: the same areas and links give the same picture. */
export function placeAreas(map: AreaMapData): Placed {
  const graph = new dagre.graphlib.Graph<GraphLabel, NodeLabel, EdgeLabel>({ multigraph: false });
  graph.setGraph({ rankdir: "LR", nodesep: 28, ranksep: 96, edgesep: 16, marginx: 8, marginy: 8 });
  graph.setDefaultEdgeLabel(() => ({}));
  for (const area of map.areas) graph.setNode(area.role, { width: BOX_W, height: BOX_H });
  for (const link of map.links) {
    const words = shortCarries(link.carries);
    graph.setEdge(
      link.from,
      link.to,
      words === "" ? {} : { width: words.length * 6.4, height: LABEL_H, labelpos: "c" },
    );
  }
  // The completing area last: every other area leads into it, unseen and without pull, so the
  // whole design sits at the right end of the picture.
  const last = map.last;
  if (last !== null && graph.hasNode(last))
    for (const area of map.areas)
      if (area.role !== last && !graph.hasEdge(area.role, last))
        graph.setEdge(area.role, last, { weight: 0 });
  dagre.layout(graph);
  const size = graph.graph();
  return {
    width: Math.ceil(size.width ?? 0),
    height: Math.ceil(size.height ?? 0),
    boxes: map.areas.map((area) => {
      const at = graph.node(area.role);
      return { role: area.role, x: (at.x ?? 0) - BOX_W / 2, y: (at.y ?? 0) - BOX_H / 2 };
    }),
    arrows: map.links.map((link) => {
      const edge = graph.edge(link.from, link.to);
      return {
        from: link.from,
        to: link.to,
        points: sideToSide(edge.points ?? [], graph.node(link.from), graph.node(link.to)),
        label:
          link.carries.length === 0 || edge.x === undefined || edge.y === undefined
            ? null
            : { x: edge.x, y: edge.y },
      };
    }),
  };
}

/**
 * An arrow that runs forward leaves its box by the right side and enters the next by the left,
 * so it never cuts across a box stacked above or below its own. One that runs back keeps the
 * layout's own ends.
 */
export function sideToSide(
  points: readonly { readonly x: number; readonly y: number }[],
  from: { readonly x?: number; readonly y?: number },
  to: { readonly x?: number; readonly y?: number },
): readonly { readonly x: number; readonly y: number }[] {
  if (points.length < 2 || from.x === undefined || to.x === undefined) return points;
  if (to.x - from.x < BOX_W) return points;
  return [
    { x: from.x + BOX_W / 2, y: from.y ?? 0 },
    ...points.slice(1, -1),
    { x: to.x - BOX_W / 2, y: to.y ?? 0 },
  ];
}

function path(points: readonly { readonly x: number; readonly y: number }[]): string {
  return points
    .map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`)
    .join(" ");
}

export function AreaMap({
  map,
  details,
  hrefOf,
}: {
  readonly map: AreaMapData;
  /** A line under an area's name, such as the part or the circuit it made. */
  readonly details: ReadonlyMap<string, string>;
  /** Where clicking an area goes. */
  readonly hrefOf: (role: string) => string;
}) {
  const placed = useMemo(() => placeAreas(map), [map]);
  const stateOf = new Map(map.areas.map((a) => [a.role, a.state] as const));
  const reasonOf = new Map(
    map.areas.flatMap((a) => (a.reason === null ? [] : [[a.role, a.reason] as const])),
  );
  // A built area not declared complete opens its reason under the diagram, from its box.
  const [opened, setOpened] = useState<string | null>(null);
  const openedReason = opened === null ? undefined : reasonOf.get(opened);
  const summary = map.areas
    .map((a) => `${roleWords(a.role)}: ${MODULE_STATE[a.state].word}`)
    .join("; ");
  return (
    <div className="pg-areamap">
      <svg
        className="pg-areamap-svg"
        viewBox={`0 0 ${String(placed.width)} ${String(placed.height)}`}
        width={placed.width}
        role="group"
        aria-label={`Design areas and how they connect. ${summary}.`}
      >
        <defs>
          <marker
            id="pg-areamap-head"
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="7"
            markerHeight="7"
            orient="auto-start-reverse"
          >
            <path className="pg-areamap-head" d="M0,0 L10,5 L0,10 z" />
          </marker>
        </defs>
        {placed.arrows.map((arrow) => {
          const link = map.links.find((l) => l.from === arrow.from && l.to === arrow.to);
          const words = link === undefined ? "" : shortCarries(link.carries);
          return (
            <g key={`${arrow.from}>${arrow.to}`} className="pg-areamap-link">
              <title>
                {`${roleWords(arrow.from)} ${link?.both === true ? "and" : "to"} ${roleWords(arrow.to)}${
                  link === undefined || link.carries.length === 0
                    ? ""
                    : `: ${link.carries.join(", ")}`
                }`}
              </title>
              <path
                d={path(arrow.points)}
                markerEnd="url(#pg-areamap-head)"
                {...(link?.both === true ? { markerStart: "url(#pg-areamap-head)" } : {})}
              />
              {arrow.label !== null && words !== "" && (
                <text x={arrow.label.x} y={arrow.label.y + 4} textAnchor="middle">
                  {words}
                </text>
              )}
            </g>
          );
        })}
        {placed.boxes.map((box) => {
          const state = stateOf.get(box.role) ?? "not-started";
          const said = MODULE_STATE[state];
          const reason = reasonOf.get(box.role);
          const lines = boxLines(said.word);
          // A word that needs two lines leaves no room for what the area made.
          const detail = undeclared(state) || lines.length > 1 ? undefined : details.get(box.role);
          return (
            <a
              key={box.role}
              href={hrefOf(box.role)}
              className={`pg-areamap-box pg-tone-${said.tone}`}
              {...(reason === undefined
                ? {}
                : {
                    "aria-expanded": opened === box.role,
                    onClick: (event) => {
                      event.preventDefault();
                      setOpened(opened === box.role ? null : box.role);
                    },
                  })}
            >
              <title>
                {`${roleWords(box.role)}: ${said.word}${reason === undefined ? "" : `. ${reason}`}`}
              </title>
              <rect x={box.x} y={box.y} width={BOX_W} height={BOX_H} rx="8" />
              <rect
                className="pg-areamap-bar"
                x={box.x}
                y={box.y}
                width="6"
                height={BOX_H}
                rx="3"
              />
              <text className="pg-areamap-name" x={box.x + 18} y={box.y + 24}>
                {roleWords(box.role)}
              </text>
              <text className="pg-areamap-sub" x={box.x + 18} y={box.y + 44}>
                {detail !== undefined
                  ? `${said.word} · ${detail}`
                  : lines.map((line, i) => (
                      <tspan key={line} x={box.x + 18} dy={i === 0 ? 0 : 14}>
                        {line}
                      </tspan>
                    ))}
              </text>
            </a>
          );
        })}
      </svg>
      {opened !== null && openedReason !== undefined && (
        <p className="pg-areamap-reason" role="status">
          <strong>
            {roleWords(opened)}: {MODULE_STATE[stateOf.get(opened) ?? "built-not-declared"].word}.
          </strong>{" "}
          {openedReason}{" "}
          <a className="pg-hit" href={hrefOf(opened)}>
            Open its record →
          </a>
        </p>
      )}
      <ul className="pg-visually-hidden">
        {map.areas.map((a) => (
          <li key={a.role}>
            {roleWords(a.role)}: {MODULE_STATE[a.state].word}
            {a.reason === null ? "" : `. ${a.reason}`}
          </li>
        ))}
        {map.links.map((l) => (
          <li key={`${l.from}>${l.to}`}>
            {roleWords(l.from)} {l.both ? "and" : "to"} {roleWords(l.to)}
            {l.carries.length === 0 ? "" : `: ${l.carries.join(", ")}`}
          </li>
        ))}
      </ul>
      <ul className="pg-areamap-key" aria-hidden="true">
        {Object.values(MODULE_STATE)
          .filter((s) => map.areas.some((a) => MODULE_STATE[a.state].word === s.word))
          .map((s) => (
            <li key={s.word}>
              <span className={`pg-dot pg-dot-${s.tone}`} /> {s.word}
            </li>
          ))}
      </ul>
    </div>
  );
}
