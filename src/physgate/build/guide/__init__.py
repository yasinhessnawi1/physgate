"""A run's build guide: how to buy, print, assemble, wire, program and test what a run designed.

:mod:`.schema` is the guide's closed layout, :mod:`.solids` the geometry the checks run on,
:mod:`.check` the rules a guide must pass before a screen shows it, :mod:`.folder` the one place
a guide's files are read from, and :mod:`.components` the command that adds the makers' own 3D
models a person has. A guide is written after the run, into the run's own ``build_guide`` folder
and never inside a module.
"""
