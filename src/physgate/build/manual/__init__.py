"""The assembly manual, assembled by rule from a run's records (ARCH-112).

A slice that is shown, not measured. From one folder of a run's records it writes one Markdown
document and a record of its inputs: the parts list with the bill-of-materials check's verdicts,
each drawing by reference to its SVG with its release state, the wiring as a connection table
from each netlist, the assembly order the records state (or that they state none), and each
component's notes. The document says on its first page that it is assembled by rule and has not
been validated by a build: ARCH-112's validation is a build by people working from the manual
alone, and none has been made.

- :mod:`.closeout`: a component's close-out, the one layout this package defines.
- :mod:`.netlist`: the nets of a KiCad netlist.
- :mod:`.release_state`: whether a drawing is released, by the approval queue's answer.
- :mod:`.order`: the assembly order, from the steps the close-outs state.
- :mod:`.inputs`: the folder, read whole, every input named.
- :mod:`.compose`: the document's text.
- :mod:`.record`: the record of the inputs.
- :mod:`.cli`: ``python -m physgate.build.manual assemble <folder> --out DIR [--run RUN]``.

**How a run's records map to the folder.** The event log is the run's ``events.jsonl``, as it
is. The price sheet and the quantities are the ones the bill-of-materials check is given. A
drawing's folder is what ``physgate drawing`` writes for a part of the run (its record, its SVG
and, once signed, a copy of its release). A netlist is the electrical module's
``exports/<name>.net`` on the run's branch, as the circuit helper wrote it. A close-out has no
writer in a run: no role records the steps or the notes of a component, so a real run's folder
holds none, and the manual is assembled without them, saying of each component that no notes
and no place in the order are recorded. Nothing here copies a run's files into a folder;
``physgate drawing run bundle`` lays one out.

**Whether a drawing is released.** Only the approval queue of the run says so: the run's
directory is named with ``--run``, the command asks the queue for the bytes of each record in
the folder, and the answer is held to those bytes. A release file in the folder is a copy and
never the answer; with no run named, no drawing is marked released.

Deliberately not here: a PDF, pictures embedded in the document, a check that a drawing is not
stale against its part, any judgement of the design, and the validation itself. No model is
called and no process is started.
"""
