import {
  readableLabel,
  requireQuantity,
  roundedLabel,
  unitLabel,
  valueLabel,
} from "../../quantity";

export interface QuantityProps {
  /** As recorded; never rounded by the view. */
  readonly value: number | string;
  /** Required. "1" reads "dimensionless". */
  readonly unit: string;
  readonly size?: "md" | "lg";
  /** Drawn in the what-if hue. Pair it with a what-if marker. */
  readonly whatIf?: boolean;
  /**
   * Show a recorded decimal to this many places, for a cost a person reads to the sen. The exact
   * figure stays one hover away. Without it, a quantity is never rounded.
   */
  readonly decimals?: number;
  /** A running total of a run still in progress: "so far" follows as text. */
  readonly partial?: boolean;
  /**
   * Show the figure to read at a glance: three significant figures, with an SI prefix on a plain
   * SI unit (0.00022 F reads 220 µF). The exact figure stays one hover away. Opt-in: without it,
   * a quantity is never rounded. A decimal numeral as the record wrote it (a cost) is untouched.
   */
  readonly readable?: boolean;
}

/**
 * One unbreakable figure: the value in tabular mono, the unit beside it. There is no way to show
 * a bare number: the type needs the unit, and a value that arrives without one is refused.
 */
export function Quantity({
  value,
  unit,
  size = "md",
  whatIf = false,
  partial = false,
  decimals,
  readable = false,
}: QuantityProps) {
  const checked = requireQuantity({ value, unit });
  const className = [
    "pg-quantity",
    size === "lg" ? "pg-quantity-lg" : null,
    whatIf ? "pg-quantity-whatif" : null,
  ]
    .filter((c) => c !== null)
    .join(" ");
  const rounded = decimals === undefined ? null : roundedLabel(checked.value, decimals);
  const glance = readable && rounded === null ? readableLabel(checked.value, checked.unit) : null;
  return (
    <span
      className={className}
      {...(rounded === null && glance === null
        ? {}
        : { title: `${valueLabel(checked.value)} ${unitLabel(checked.unit)} as recorded` })}
    >
      <span className="pg-quantity-value">
        {rounded ?? glance?.value ?? valueLabel(checked.value)}
      </span>
      <span className="pg-quantity-unit">{glance?.unit ?? unitLabel(checked.unit)}</span>
      {partial && <span className="pg-so-far">so far</span>}
    </span>
  );
}
