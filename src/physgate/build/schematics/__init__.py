"""A picture of each schematic a finished run's modules committed, made after the run.

A circuit module commits its schematic as a KiCad file and three text exports, and no image: a
person who was not in the session cannot see the circuit. ``python -m physgate.build.schematics
RUN --kicad-root ROOT`` makes one, per schematic, with the provisioned KiCad's own command-line
program, from the bytes the module's merge committed, and writes it with a small record into the
run's folder of schematic pictures.

- :mod:`.record`: the record beside a picture, and the two places of KiCad's SVG that are set so
  the same schematic gives the same bytes. Starts no process.
- :mod:`.kicad`: how the provisioned program is found, wired and run, inside the containment the
  harness already runs it in when it makes a module's exports again.
- :mod:`.run`: the run's schematics, each held to its commit, pictured and written; the command.

The picture is a derived view. Nothing here writes into a module, the design-state graph or any
record of the run, judges a circuit, or changes what the run produced.
"""
