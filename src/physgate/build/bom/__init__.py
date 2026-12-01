"""The parts a person left to find, checked offline against a price sheet (ARCH-120, ARCH-121).

A slice that is shown, not measured. It reads a recorded run's event log, takes as its lines the
plan's parts a person answered "find" (not a bill of materials a design produced), each with the
plan's count and maker's part number where the plan gives them, looks each up by its exact node
id in a price sheet committed beside this code and labelled as an example fixture, and gives
each line a verdict on the five facts ARCH-120 names and the two limits the frozen risk table
sets for sourcing in Norway. A line the plan gave no part number is marked so and never dropped.
Each line also carries an import VAT flag and a customs flag by the region its part ships from,
for a buyer in Norway: recorded, not priced, and never cleared where the region is not known.

- :mod:`.sheet`: the sheet's schema, where every number is a value with its unit, and its loader.
- :mod:`.check`: the lines of a run and the verdict rules.
- :mod:`.cli`: ``physgate bom check <run>``.

Deliberately not here: a live distributor (it needs credentials, and which distributor to
use is not chosen here), and the measurement the risk row asks for. Listing a failing line for
a person's decision writes a run's queue, so it is not here either: a command beside the queue
does it, after the run's end, from this package's verdicts. There is no way to order: the check
only reads (ARCH-121).
"""
