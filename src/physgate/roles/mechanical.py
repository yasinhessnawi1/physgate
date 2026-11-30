"""Mechanical (ARCH-050): structure, mechanisms, loads.

First slice: generated, with a person's sign-off on its sizing (ARCH-130). Its sessions are
dispatched as every domain role's are, with the run's recorded tool environment: the geometry
and structure helpers over the CAD kernel, beside what every role session finds there. The
sign-off is owed by this role, as the rule table in ``orchestrator/sign_off.py`` names it: code
raises an approval-queue item once a module of it merges, and the module is not complete until
a person's approve of the values it shows acts.
"""

from __future__ import annotations

from physgate.roles.role import Role

MECHANICAL = Role(name="mechanical", domain="mechanical", architecture="ARCH-050")
