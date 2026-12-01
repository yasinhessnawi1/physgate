"""The what-if of a finished run's own design: its exported law stepped on the frozen plant.

A run's whole-design export states its control law as lines. :mod:`.whole_design` steps that
law in time on the evaluation's frozen plant, once as exported and once with parameters of a
closed list changed, and makes a record that is always labelled a what-if: not a result of the
design and not a record of the run. It lives in the evaluation's package because it runs only
on the evaluation's frozen plant, with the evaluation's own law and plant modules; it shares the
what-if package's label, refusal kinds and place rule (:mod:`physgate.whatif`).

- :mod:`.whole_design`: the reading of an export, the closed list, the time run, the record.
- :mod:`.cli`: ``python -m physgate.evaluation.whole.whatif ANSWER --set NAME=VALUE ...
  --out DIR [--plant FILE]``.

The README beside this file says how a person makes a run's whole-design export.
"""
