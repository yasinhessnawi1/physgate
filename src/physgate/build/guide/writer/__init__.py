"""The guide writer: what a finished run recorded, collected by code, and the call an AI answers.

:mod:`.work` reads the committed bytes of a run's branch, :mod:`.netlist` its wiring,
:mod:`.status` how the run ended, :mod:`.shopping` what to buy, :mod:`.made` the pieces the run
made files of, and :mod:`.collect` puts them together as facts that each name the file, the line
and the digest they were read from. :mod:`.safety` says what a part is to the table of warnings.
:mod:`.call` is the one place an AI is asked, and :mod:`.record` what each call cost.

Nothing here runs a run's Python, and nothing a run did not record is filled in. The operator UI
does not import this package: it shows a guide and cannot write one.
"""
