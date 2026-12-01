"""The catalogue rows the firmware timing-budget check added, pinned for the tests.

Six names (01.12.2026), each the figure a firmware module declares for its periodic update or
the ceiling a plan sets for one, read by the timing-budget check and by nothing else. Each
keeps the kind its last word already read as, so cataloguing it refuses no value the gate let
through before: the three times stay times, the two utilisations stay moduli, and the count is
a pure number. ``computation_delay_budget`` is the one a real plan had already written, on the
interface node of the fourth slice run on the reference brief.

What the rows add is listed here once, so the catalogue's own tests, the prompt's and the hooks'
read the same pins.
"""

from __future__ import annotations

#: The six names and their kinds.
NAMES: dict[str, str] = {
    "update_execution_time": "time",
    "computation_delay": "time",
    "computation_delay_budget": "time",
    "cpu_utilisation": "modulus",
    "cpu_utilisation_limit": "modulus",
    "periodic_task_count": "dimensionless",
}

#: The five relations the check judges, each by the names it reads.
RELATIONS: dict[str, frozenset[str]] = {
    "update_fits_period": frozenset({"update_execution_time", "update_rate"}),
    "utilisation_covers_update": frozenset(
        {"update_execution_time", "update_rate", "cpu_utilisation"}
    ),
    "utilisation_within_limit": frozenset({"cpu_utilisation", "cpu_utilisation_limit"}),
    "delay_within_budget": frozenset({"computation_delay", "computation_delay_budget"}),
    "rate_monotonic_bound": frozenset({"cpu_utilisation", "periodic_task_count"}),
}
