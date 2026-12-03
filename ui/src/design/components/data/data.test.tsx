import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import tokens from "../../tokens.json";
import {
  BareNumberError,
  engineeringScale,
  readableLabel,
  requireQuantity,
  scaledLabel,
  unitSymbol,
  valueLabel,
} from "../../quantity";
import { DOMAIN_KINDS, DomainChip } from "./DomainChip";
import { Figure, WhatIfVerdictError } from "./Figure";
import { Quantity } from "./Quantity";
import { SourceChip } from "./SourceChip";

const SOURCE = { id: "run r-1", commit: "0123456789abcdef" };

describe("a quantity is always shown with its unit", () => {
  it("renders the value and its unit inside one unbreakable element", () => {
    const html = renderToStaticMarkup(<Quantity value={0.625} unit="rad" />);
    expect(html).toBe(
      '<span class="pg-quantity"><span class="pg-quantity-value">0.625</span><span class="pg-quantity-unit">rad</span></span>',
    );
  });

  it("says dimensionless rather than showing nothing", () => {
    expect(renderToStaticMarkup(<Quantity value={2.36} unit="1" />)).toContain("dimensionless");
  });

  it("shows a number with every digit the record holds, never rounded", () => {
    for (const value of [0.123456789, 14.7123, 1234.5678, -0.000123456, 6.02214076e23]) {
      expect(valueLabel(value)).toBe(String(value));
      expect(renderToStaticMarkup(<Quantity value={value} unit="m" />)).toContain(
        `<span class="pg-quantity-value">${String(value)}</span>`,
      );
    }
  });

  it("shows an exact decimal as the record wrote it", () => {
    expect(renderToStaticMarkup(<Quantity value="14.790000" unit="USD" />)).toContain("14.790000");
  });

  it("shows a negative zero with its sign, as the record holds it, and a positive zero without", () => {
    expect(valueLabel(-0)).toBe("-0");
    expect(valueLabel(JSON.parse("-0.0") as number)).toBe("-0");
    expect(valueLabel(0)).toBe("0");
    expect(renderToStaticMarkup(<Quantity value={-0} unit="m" />)).toContain(
      '<span class="pg-quantity-value">-0</span>',
    );
  });

  it("shows an integer larger than a number holds exactly as the numeral the record wrote", () => {
    const seed = "9223372036854775807";
    expect(requireQuantity({ value: seed, unit: "dimensionless" }).value).toBe(seed);
    expect(valueLabel(seed)).toBe(seed);
  });

  it("does not type a bare number", () => {
    // @ts-expect-error a bare number is not a quantity: if this line ever type-checks, the
    // directive is unused and the type check fails.
    const element = <Quantity value={2.4} />;
    expect(element).toBeTruthy();
    // @ts-expect-error a unit without its value is not a quantity either.
    expect(<Quantity unit="A" />).toBeTruthy();
  });

  it.each([
    2.4,
    { value: 2.4 },
    { value: 2.4, unit: "" },
    { value: Number.NaN, unit: "A" },
    { value: "2,4", unit: "A" },
    null,
  ])("refuses %j at run time, never showing the number", (bad) => {
    expect(() => requireQuantity(bad)).toThrow(BareNumberError);
    const props = (typeof bad === "object" && bad !== null ? bad : { value: bad }) as never;
    expect(() =>
      renderToStaticMarkup(<Quantity {...(props as { value: number; unit: string })} />),
    ).toThrow(BareNumberError);
  });

  it("adds 'so far' to a running total as text, not as decoration", () => {
    const html = renderToStaticMarkup(<Quantity value="3.20" unit="USD" partial />);
    expect(html).toContain('<span class="pg-so-far">so far</span>');
  });
});

describe("a what-if value is never given a verdict", () => {
  it("renders the value with the what-if marker and no verdict", () => {
    const html = renderToStaticMarkup(
      <Figure value={0.541} unit="rad" whatIf={{ draft: "wi-1" }} />,
    );
    expect(html).toContain("What-if");
    expect(html).not.toContain("verdict");
  });

  it("has no place for a verdict in its type, and refuses one at run time", () => {
    expect(() =>
      renderToStaticMarkup(
        // @ts-expect-error a what-if figure takes no verdict.
        <Figure value={0.541} unit="rad" whatIf={{ draft: "wi-1" }} verdict="pass" />,
      ),
    ).toThrow(WhatIfVerdictError);
  });

  it("a recorded figure carries its verdict and names its source", () => {
    const html = renderToStaticMarkup(
      <Figure value={0.625} unit="rad" source={SOURCE} verdict="pass" />,
    );
    expect(html).toContain("pg-verdict-pass");
    expect(html).toContain('data-source="run r-1@0123456"');
  });

  it("a recorded figure must name its source, and one with none shows the dashed chip", () => {
    // @ts-expect-error a recorded figure without a source is not a figure.
    expect(<Figure value={1} unit="A" />).toBeTruthy();
    const html = renderToStaticMarkup(<Figure value={1} unit="A" source={null} />);
    expect(html).toContain("pg-source-missing");
    expect(html).toContain("no source");
    expect(html).not.toContain("data-source");
  });
});

describe("every figure names its source", () => {
  it("shows the id and the short commit, inline when asked", () => {
    const html = renderToStaticMarkup(<SourceChip {...SOURCE} compact={false} />);
    expect(html).toContain("run r-1");
    expect(html).toContain("0123456");
    expect(html).not.toContain("0123456789");
  });

  it("says when a record has no commit, dashed, never with a dash where the commit goes", () => {
    for (const compact of [true, false]) {
      const html = renderToStaticMarkup(
        <SourceChip id="run r-2" commit={null} compact={compact} />,
      );
      // The words are drawn on the chip itself, folded or not, not only carried in its name.
      const drawn = html.replace(/<[^>]*>/g, "");
      expect(drawn).toContain("no commit");
      expect(html).toContain("pg-source-missing");
      expect(html).not.toContain("—");
    }
    const compact = renderToStaticMarkup(<SourceChip id="run r-2" commit={null} compact />);
    expect(compact).toContain('data-full="run r-2 · no commit"');
  });

  it("is compact by default: the id and commit only on hover, on focus and in its name", () => {
    const html = renderToStaticMarkup(<SourceChip id="run e2e-show1b" commit="7b16333abc" />);
    expect(html).toContain("pg-source-compact");
    expect(html).toContain('aria-label="Source: run e2e-show1b at commit 7b16333"');
    expect(html).toContain('title="run e2e-show1b · 7b16333"');
    expect(html).not.toContain("pg-source-commit");
    // A figure's chip is the compact one too, and still names its source.
    const figure = renderToStaticMarkup(<Figure value={1} unit="A" source={SOURCE} />);
    expect(figure).toContain("pg-source-compact");
    expect(figure).toContain('data-source="run r-1@0123456"');
  });

  it("a figure whose chip is a control keeps the control's 44 px height, so stacked figures never cover each other's chip", () => {
    const figure = renderToStaticMarkup(<Figure value={1} unit="A" source={SOURCE} />);
    expect(figure).toMatch(
      /^<span class="pg-figure"[^>]*style="min-height:var\(--size-touch-min\)"/,
    );
    // With no source the chip is the dashed words, no control: nothing to make room for.
    const none = renderToStaticMarkup(<Figure value={1} unit="A" source={null} />);
    expect(none).not.toContain("min-height");
  });

  it("says when a figure has no source, dashed", () => {
    for (const id of [null, "", "  "]) {
      const html = renderToStaticMarkup(<SourceChip id={id} commit="abc" />);
      expect(html).toContain("no source");
      expect(html).toContain("pg-source-missing");
      expect(html).not.toContain("—");
    }
  });

  it("compact: an icon and a short name, the full id and commit on hover, focus and in its name", () => {
    const html = renderToStaticMarkup(<SourceChip id="0/run-on" commit="0123456789" compact />);
    expect(html).toContain('aria-label="Source: 0/run-on at commit 0123456"');
    expect(html).toContain('title="0/run-on · 0123456"');
    expect(html).toContain('tabindex="0"');
    expect(html).toContain('data-icon="git-commit-horizontal"');
    expect(html).toContain(">run-on<");
    expect(html).toContain('data-source="0/run-on@0123456"');
  });
});

describe("a domain is its word", () => {
  it("knows exactly the token file's domains", () => {
    expect([...DOMAIN_KINDS].sort()).toEqual([...tokens.domains].sort());
  });

  it("draws the word, outlined, never the colour alone", () => {
    expect(renderToStaticMarkup(<DomainChip domain="cross" />)).toBe(
      '<span class="pg-domain pg-domain-cross">Cross-domain</span>',
    );
  });
});

describe("a cost is shown to the sen, with the exact figure one hover away", () => {
  it("rounds a recorded decimal to two places and keeps the record in the hover", () => {
    const html = renderToStaticMarkup(<Quantity value="166.73217145592" unit="NOK" decimals={2} />);
    expect(html).toContain('<span class="pg-quantity-value">166.73</span>');
    expect(html).toContain("166.73217145592 NOK as recorded");
    expect(html).not.toContain(">166.73217145592<");
  });

  it("keeps the unit, and shows a figure that has no more places than asked as it is", () => {
    const html = renderToStaticMarkup(<Quantity value="14.5" unit="USD" decimals={2} />);
    expect(html).toContain('<span class="pg-quantity-value">14.50</span>');
    expect(html).toContain("pg-quantity-unit");
  });

  it("a Figure passes the places on, and still names its source", () => {
    const html = renderToStaticMarkup(
      <Figure value="166.73217145592" unit="NOK" decimals={2} source={SOURCE} partial />,
    );
    expect(html).toContain("166.73");
    expect(html).toContain("so far");
    expect(html).toContain("0123456");
  });

  it("without the places a quantity is never rounded, and never prefixed", () => {
    expect(renderToStaticMarkup(<Quantity value={0.00022} unit="F" />)).toContain(
      '<span class="pg-quantity-value">0.00022</span><span class="pg-quantity-unit">F</span>',
    );
  });

  it("without the places a decimal numeral is never rounded", () => {
    expect(renderToStaticMarkup(<Quantity value="166.73217145592" unit="NOK" />)).toContain(
      "166.73217145592",
    );
  });
});

describe("a figure to read at a glance, only where a screen asks for it", () => {
  it.each([
    [0.00022, "F", "220", "µF"],
    [0.002484, "H", "2.48", "mH"],
    [0.0283, "s", "28.3", "ms"],
    [1234.5, "Hz", "1.23", "kHz"],
    [999.7, "V", "1.00", "kV"],
    [12, "N", "12.0", "N"],
  ] as const)("%s %s reads %s %s", (value, unit, shown, prefixed) => {
    expect(readableLabel(value, unit)).toEqual({ value: shown, unit: prefixed });
  });

  it.each([
    [51.4462, "1", "51.4", "dimensionless"],
    [0.079332, "V*s/rad", "0.0793", "V·s/rad"],
    [1234.5, "rad/s", "1235", "rad/s"],
  ] as const)(
    "%s %s keeps its unit, unprefixed, to three figures: %s %s",
    (value, unit, shown, kept) => {
      expect(readableLabel(value, unit)).toEqual({ value: shown, unit: kept });
    },
  );

  it.each([
    [-0.00002690173408867507, "m", "-0.0269", "mm"],
    [0.023, "m", "23.0", "mm"],
    [2.5, "m", "2.50", "m"],
    [0.003937393885370021, "kg", "3.94", "g"],
    [0.0000005, "kg", "0.500", "mg"],
    [1.6071032941183117e-7, "kg*m**2", "161", "g·mm²"],
    [0.0000014582374405392607, "m**3", "1.46", "cm³"],
    [0.000002, "m**2", "2.00", "mm²"],
    [29955, "byte", "30.0", "kB"],
    [2700, "kg/m**3", "2700", "kg/m³"],
  ] as const)("%s %s reads as an engineer writes it: %s %s", (value, unit, shown, written) => {
    expect(readableLabel(value, unit)).toEqual({ value: shown, unit: written });
  });

  it("writes a unit's powers and products with symbols, never ** or *", () => {
    expect(unitSymbol("kg*m**2")).toBe("kg·m²");
    expect(unitSymbol("kg/m**3")).toBe("kg/m³");
    expect(unitSymbol("m/s**-2")).toBe("m/s⁻²");
    expect(unitSymbol("um")).toBe("µm");
    expect(renderToStaticMarkup(<Quantity value={2700} unit="kg/m**3" />)).toContain(
      '<span class="pg-quantity-unit">kg/m³</span>',
    );
  });

  it("reads a set of figures in one unit, chosen by the largest, and its noise as 0", () => {
    const inertia = [1.59e-7, 6.98e-10, -6.04e-25];
    const scale = engineeringScale(inertia, "kg*m**2");
    expect(scale).toEqual({ unit: "g·mm²", factor: 1e9 });
    if (scale === null) throw new Error("no scale");
    expect(inertia.map((v) => scaledLabel(v, scale, 1.59e-7).value)).toEqual(["159", "0.698", "0"]);
    // A centre of mass: every figure in mm, the smallest not dropped into µm.
    const centre = engineeringScale([0.0000271, 0.00075], "m");
    expect(centre?.unit).toBe("mm");
    expect(engineeringScale([1, 2], "N")).toBeNull();
    const html = renderToStaticMarkup(
      <Quantity value={-6.04e-25} unit="kg*m**2" readable scale={{ scale, largest: 1.59e-7 }} />,
    );
    expect(html).toContain('<span class="pg-quantity-value">0</span>');
    expect(html).toContain('title="-6.04e-25 kg·m² as recorded"');
  });

  it("leaves a decimal numeral the record wrote (a cost) untouched", () => {
    expect(readableLabel("140.80", "USD")).toBeNull();
    const html = renderToStaticMarkup(<Quantity value="140.80" unit="USD" readable />);
    expect(html).toContain('<span class="pg-quantity-value">140.80</span>');
    expect(html).not.toContain("title=");
  });

  it("keeps the exact recorded figure in the hover, and passes through a Figure", () => {
    const html = renderToStaticMarkup(<Quantity value={0.00022} unit="F" readable />);
    expect(html).toContain('<span class="pg-quantity-value">220</span>');
    expect(html).toContain('<span class="pg-quantity-unit">µF</span>');
    expect(html).toContain('title="0.00022 F as recorded"');
    const figure = renderToStaticMarkup(
      <Figure value={0.0283} unit="s" source={SOURCE} readable />,
    );
    expect(figure).toContain(">28.3<");
    expect(figure).toContain('title="0.0283 s as recorded"');
  });

  it("a zero stays as recorded, its sign kept", () => {
    expect(readableLabel(-0, "m")).toEqual({ value: "-0", unit: "m" });
    expect(readableLabel(0, "1")).toEqual({ value: "0", unit: "dimensionless" });
  });
});
