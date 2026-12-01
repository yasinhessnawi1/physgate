"""What-if: a recorded simulation's own model run again by code, with changed parameters.

A person picks one sealed simulation record (:mod:`physgate.series`) and changes one or more of
the parameters the record itself states. Code in this package, never a model and never the
role's script, runs the model again and writes a new record of its own format, always labelled
a what-if: it is not a result of the design and not a record of the run, and it is never written
into a run directory or the design-state graph.

**What "the same model" rests on.** A series record names the script that produced it and has no
field that says which model that script computed. So a record is re-run only when both hold:
its axis, its traces and its inputs fit exactly one model of the closed register in
:mod:`.models`, and that model, run on the record's unchanged inputs, reproduces the recorded
samples within :data:`physgate.whatif.models.TOLERANCE`. The second is checked on every run,
before anything is written. Everything else is refused with its reason, never approximated.

**What it does not show.** That the script the record names produced the recorded curve: the
script is never run here. A what-if shows what a harness model that reproduces the recorded
curve gives for other parameters, and nothing about the design.

- :mod:`.exceptions`: the one refusal, with its kind.
- :mod:`.models`: the register of code models, each with its parameters, domain and solver.
- :mod:`.record`: the what-if record, ``whatif.v1``, its canonical bytes and its parser.
- :mod:`.runner`: the checked read of the source record, the changes, the base case, the run.
- :mod:`.cli`: ``python -m physgate.whatif run RECORD --sha256 HEX --set NAME=VALUE[UNIT] ...
  --out DIR``.

A finished run's exported design has a what-if model of its own, in the evaluation's package
(:mod:`physgate.evaluation.whole.whatif`), because it runs only on the evaluation's frozen
plant; it shares this package's label, refusal kinds and place rule.

No module here imports a model client, a network library or anything that starts a process.
"""

from __future__ import annotations
