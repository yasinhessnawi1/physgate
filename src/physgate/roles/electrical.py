"""Electrical (ARCH-050): power, the bus, protection.

First slice: automated. Its sessions are dispatched as every domain role's are, with the run's
recorded tool environment: the circuit helper and KiCad's command-line program, where the run
names the root that holds it, beside what every role session finds there. Its parts are the
lines a bill of materials is checked from.
"""

from __future__ import annotations

from physgate.roles.role import Role

ELECTRICAL = Role(name="electrical", domain="electrical", architecture="ARCH-050")
