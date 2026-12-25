"""A brief's limits as data, and a finished design's recorded numbers compared with them.

A **sheet** stands beside a brief and says, criterion by criterion, which numbers the criterion
sets, in which unit and direction, and which parts of it no number shows. A **values** file holds
the numbers a finished design recorded. Code compares the two and answers per criterion.

- :mod:`.sheet`: the formats, their strict loaders, and what holds a sheet to its brief and a
  values file to its sheet.
- :mod:`.judge`: the comparison, on data alone.
- :mod:`.cli`: ``physgate briefs check``, which reads and prints and writes nothing.

The best answer is "number within limit". It is never "met": a recorded number may rest on an
assumed value, and nothing is built or tested here. A sheet is for the person and this command;
nothing puts it in front of a model.
"""
