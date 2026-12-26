"""The collaborator: a model that interviews one person and proposes a brief, and does nothing.

``physgate collaborate intake`` holds an interview at the terminal. Each turn is one call of
the model with no tool; its answer is one action from a closed list, which the harness checks
and then carries out or refuses. Every quote of the person is checked word for word against
the record, every write is a proposal the person confirms by its sha256, and nothing is
written outside the interview's own folder.

- :mod:`.record`: the interview's record, appended and chained by digest, and the quote check.
- :mod:`.actions`: the actions the model may answer with, each a closed, bounded form.
- :mod:`.schema`: the schema the binary holds an answer to, made from those forms.
- :mod:`.call`: one call of the model, what it is sent and what is taken from its stream.
- :mod:`.read_back`: a person's words shown with the numbers read in them, before they are sent.
- :mod:`.start`: a request to start a run on the frozen brief: checked, and refused for now.
- :mod:`.cli`: the command.

Deliberately not here: any reading of a run's records, any decision of the approval queue
(ARCH-133: nothing a person decides is carried out by a model), and any choice of what a run
is started with.
"""
