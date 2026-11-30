"""Concept alternatives: several candidate decompositions of one brief, recorded side by side.

A slice that is shown, not measured. ``python -m physgate.concepts propose`` makes N
decomposition calls for one brief, each through the run's own call and judged by the run's own
plan validator, each asked for an architecture that differs from the ones before it, and writes
one set folder holding ``concepts.json``.

- :mod:`.record`: the record's closed, versioned schema and its reader.
- :mod:`.brief`: which brief a set may be made for: none of a tier store or a held-out set.
- :mod:`.settings`: the configuration the calls are made with, built as a run's is.
- :mod:`.propose`: the calls, the sentence each is sent after the run's prompt, the canary
  scan of every stream, and the record written after each call.
- :mod:`.cli`: the command.

Deliberately not here: choosing one alternative and starting a run from it. A set is not a run:
its folder holds no run configuration, so no run list and no register reads it as one.
"""
