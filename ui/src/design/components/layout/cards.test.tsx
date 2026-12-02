/**
 * A card leads with its title and says how it stands with a dot whose word is read aloud; a
 * stat card is one large figure with a few words, and is a link only when given one.
 */
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { Card } from "./Card";
import { sparkPoints, StatCard } from "./StatCard";

describe("a card", () => {
  it("is a section named by its title, with the dot's word for a screen reader", () => {
    const html = renderToStaticMarkup(
      <Card title="Waiting for you" tone="warn">
        <p>body</p>
      </Card>,
    );
    expect(html).toMatch(/^<section class="pg-card pg-ucard" aria-label="Waiting for you">/);
    expect(html).toContain('class="pg-dot pg-dot-warn" title="needs attention"');
    expect(html).toContain('<span class="pg-visually-hidden">needs attention</span>');
  });

  it("puts its footer last, after the body", () => {
    const html = renderToStaticMarkup(
      <Card title="Files" footer={<details>Technical details</details>}>
        <p>body</p>
      </Card>,
    );
    expect(html.indexOf("body")).toBeLessThan(html.indexOf("Technical details"));
    expect(html).toContain('<footer class="pg-ucard-foot">');
  });

  it("draws no dot when it is given no tone", () => {
    expect(renderToStaticMarkup(<Card title="Files" />)).not.toContain("pg-dot");
  });
});

describe("a stat card", () => {
  it("shows the figure as given, its label, and its tone as a colour bar and a word", () => {
    const html = renderToStaticMarkup(
      <StatCard icon="shield-check" figure="54" label="checks passed" tone="pass" />,
    );
    expect(html).toContain('class="pg-stat pg-stat-pass"');
    expect(html).toContain('<span class="pg-stat-figure">54</span>');
    expect(html).toContain('<span class="pg-stat-label">checks passed</span>');
    expect(html).toContain("(fine)");
  });

  it("is a link only when it is given one", () => {
    expect(renderToStaticMarkup(<StatCard figure="7" label="design tasks" />)).toMatch(/^<div /);
    const linked = renderToStaticMarkup(
      <StatCard figure="7" label="design tasks" href="#/orchestration/run-timeline" />,
    );
    expect(linked).toMatch(
      /^<a class="pg-stat pg-stat-link" href="#\/orchestration\/run-timeline"/,
    );
  });

  it("draws a small line only from two values or more", () => {
    expect(renderToStaticMarkup(<StatCard figure="1" label="x" spark={[3]} />)).not.toContain(
      "<svg",
    );
    expect(renderToStaticMarkup(<StatCard figure="1" label="x" spark={[1, 2]} />)).toContain(
      "<polyline",
    );
  });

  it("spans the line's box from its lowest value to its highest, and a flat line sits mid-box", () => {
    expect(sparkPoints([0, 5, 10])).toBe("0.00,22.00 50.00,12.00 100.00,2.00");
    expect(sparkPoints([4, 4])).toBe("0.00,12.00 100.00,12.00");
  });
});
