"""Concept alternatives: several candidate decompositions of one brief, recorded side by side.

A slice that is shown, not measured. ``python -m physgate.concepts propose`` makes N
decomposition calls for one brief, each through the run's own call and judged by the run's own
plan validator, each asked for an architecture that differs from the ones before it, and writes
one set folder holding ``concepts.json``.

- :mod:`.record`: the record's closed, versioned schema and its reader.

Deliberately not here: choosing one alternative and starting a run from it. A set is not a run:
its folder holds no run configuration, so no run list and no register reads it as one.
"""
