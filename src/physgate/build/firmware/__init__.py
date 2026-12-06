"""The image of each firmware module a finished run merged, built again after the run.

A firmware module commits its sources, its ``platformio.ini`` and its simulation record, and no
built program: a session builds outside its worktree and commits no ``.elf`` or ``.hex``. A
person who was not in the session has nothing to flash. ``python -m physgate.build.firmware
RUN`` builds one, per firmware module, with PlatformIO from the tool environment the run
recorded, from the bytes the module's merge committed, and writes the ELF, the HEX and a small
closed record into the run's folder of firmware images.

- :mod:`.record`: the record beside an image, and how a module's simulation record is told.
  Starts no process.
- :mod:`.run`: the run's firmware modules, each held to its commit, built contained and
  written; the command.

The image is built again; it is not the image the run simulated unless its sha256 says so, and
its record says whether it does. Nothing here writes into a module, the design-state graph or
any record of the run, judges a criterion, or changes what the run produced.
"""
