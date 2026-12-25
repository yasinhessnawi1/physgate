"""The quantity names the gate reads, spelled where a hook can read them.

A role session's proposal is refused at write time when a quantity's name shadows one a
relation reads (``stall_currnt``, ``currentlimit``): a misspelling that steps out of a
relation without saying so. Every other name the catalogue lacks is written, and the gate
records it as unchecked. The names are the gate's catalogue
(physgate.gate.catalogue.QUANTITIES and RELATION_NAMES); they are listed again here because
a hook may not load the gate (pint, sympy and the gate's own modules are not code a hook is
allowed to pull in), and the sentinel's record of what a hook may load covers this package.
A test holds both lists equal to the catalogue, so they cannot drift.
"""

from __future__ import annotations

#: Every quantity name the catalogue knows, sorted. Held equal to the catalogue by a test.
QUANTITY_NAMES: tuple[str, ...] = (
    "absolute_maximum_voltage",
    "ambient_temperature",
    "bore_diameter",
    "charge_capacity",
    "computation_delay",
    "computation_delay_budget",
    "counts_per_motor_revolution",
    "counts_per_wheel_revolution",
    "cpu_utilisation",
    "cpu_utilisation_limit",
    "current_draw",
    "current_limit",
    "delay_margin",
    "discharge_time",
    "duty_cycle",
    "efficiency",
    "energy_capacity",
    "external_gear_ratio",
    "gain_crossover_frequency",
    "gain_margin",
    "gear_ratio",
    "heat_dissipation",
    "heat_rejection_capacity",
    "input_power",
    "load_force",
    "loop_gain",
    "mass",
    "max_discharge_power",
    "max_temperature",
    "motor_resistance",
    "mount_position",
    "no_load_current",
    "no_load_speed",
    "no_load_speed_wheel",
    "output_data_rate",
    "output_power",
    "overall_gear_ratio",
    "peak_stall_current",
    "periodic_task_count",
    "phase_margin",
    "plant_mass",
    "power_draw",
    "power_supply",
    "rated_output_power",
    "rated_stall_current",
    "rated_voltage",
    "reaction_force",
    "reaction_moment",
    "sample_rate",
    "sensitivity_peak",
    "stall_current",
    "stall_torque",
    "stall_voltage",
    "step_peak",
    "supply_voltage",
    "support_position",
    "supported_mass",
    "thermal_margin",
    "thermal_resistance",
    "torque_constant",
    "torque_peak",
    "update_execution_time",
    "update_rate",
)


#: The names a relation, one of the equilibrium check's readings, the timing-budget check, or a
#: law reads by name. Held equal to the catalogue's RELATION_NAMES by a test.
RELATION_QUANTITY_NAMES: tuple[str, ...] = (
    "absolute_maximum_voltage",
    "ambient_temperature",
    "charge_capacity",
    "computation_delay",
    "computation_delay_budget",
    "counts_per_motor_revolution",
    "counts_per_wheel_revolution",
    "cpu_utilisation",
    "cpu_utilisation_limit",
    "current_draw",
    "current_limit",
    "discharge_time",
    "duty_cycle",
    "energy_capacity",
    "external_gear_ratio",
    "gear_ratio",
    "heat_dissipation",
    "heat_rejection_capacity",
    "input_power",
    "load_force",
    "mass",
    "max_discharge_power",
    "max_temperature",
    "mount_position",
    "no_load_current",
    "no_load_speed",
    "no_load_speed_wheel",
    "output_data_rate",
    "output_power",
    "overall_gear_ratio",
    "peak_stall_current",
    "periodic_task_count",
    "plant_mass",
    "power_draw",
    "power_supply",
    "rated_output_power",
    "rated_stall_current",
    "rated_voltage",
    "reaction_force",
    "reaction_moment",
    "sample_rate",
    "stall_current",
    "stall_voltage",
    "supply_voltage",
    "support_position",
    "supported_mass",
    "thermal_resistance",
    "torque_peak",
    "update_execution_time",
    "update_rate",
)


def _edits(a: str, b: str) -> int:
    """The insertions and deletions that turn a into b (a substitution counts two)."""
    rows = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i, ca in enumerate(a, 1):
        for j, cb in enumerate(b, 1):
            rows[i][j] = rows[i - 1][j - 1] + 1 if ca == cb else max(rows[i - 1][j], rows[i][j - 1])
    return len(a) + len(b) - 2 * rows[-1][-1]


def _levenshtein(a: str, b: str) -> int:
    """The insertions, deletions and substitutions that turn a into b."""
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


#: A relation quantity of this many characters or fewer, underscores aside, is a short word.
SHORT_WORD = 5


def _shadows(flat: str, quantity: str) -> int | None:
    """How far flat is from a relation quantity's flat spelling, if it shadows it.

    Two clauses, and a name shadows the quantity under either: within one insertion or
    deletion for a name of five characters or fewer, two for a longer one (a substitution
    counting two), the rule as it stood; or, for a short quantity only (mass), within one
    edit by Levenshtein, a substitution counting one. The second clause only adds to what
    the first refuses, so nothing once refused is written.
    """
    if abs(len(flat) - len(quantity)) > 2:
        return None
    edits = _edits(flat, quantity)
    if edits <= (1 if len(flat) <= SHORT_WORD else 2):
        return edits
    if len(quantity) <= SHORT_WORD and _levenshtein(flat, quantity) <= 1:
        return 1
    return None


def shadowing_quantity_names(names: object) -> tuple[tuple[str, str], ...]:
    """The unlisted names among names that shadow a relation's quantity, each once.

    A name shadows a relation's quantity when its spelling, underscores and case aside, is a
    misspelling of the quantity's by _shadows (stall_currnt, currentlimit, mas, mess, moss,
    mask); a different name (idle_current, max, dry_mass) is written. Each pair is the name
    and the nearest quantity it shadows, then the shortest, sorted by name; the catalogue's
    shadowing_names gives the same pairs.
    """
    if not isinstance(names, dict | list | tuple | set):
        return ()
    found: dict[str, str] = {}
    for name in sorted({str(n) for n in names}):
        if name in QUANTITY_NAMES:
            continue
        flat = name.replace("_", "")
        # In the case as written, and with the case folded: no catalogued name is told from
        # another by its case, so ``Stall_Current`` is ``stall_current`` misspelt.
        near = [
            (distance, len(r), r)
            for r in RELATION_QUANTITY_NAMES
            for spelt in dict.fromkeys((flat, flat.casefold()))
            if (distance := _shadows(spelt, r.replace("_", ""))) is not None
        ]
        if near:
            found[name] = min(near)[2]
    return tuple(found.items())


def unknown_quantity_names(names: object) -> tuple[str, ...]:
    """The names among names (a mapping's keys, or any iterable of strings) not listed here."""
    if not isinstance(names, dict | list | tuple | set):
        return ()
    return tuple(sorted({str(n) for n in names if str(n) not in QUANTITY_NAMES}))


def nearest_quantity_names(name: str, count: int = 3) -> tuple[str, ...]:
    """Listed names that share a word with name, the last word first; no library needed."""
    words = [w for w in name.casefold().split("_") if w]
    if not words:
        return ()
    last = words[-1]
    ranked = sorted(
        (n for n in QUANTITY_NAMES if any(w in n.split("_") for w in words)),
        key=lambda n: (0 if n.split("_")[-1] == last else 1, n),
    )
    return tuple(ranked[:count])
