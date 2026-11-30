"""One drawing made from one part, checked, and stale when the part changes (ARCH-110, ARCH-111).

A slice that is shown, not measured. From a part as the tool environment's geometry helper
records it (its ``<part>.result.json`` and the STEP file that record names), the CAD kernel's own
hidden-line projection gives the standard views; they are placed on one sheet as SVG with the
overall dimensions and a title block carrying the part's name, the units, the scale and the
part's ``geometry_hash``, and a record is written beside it. A checker with no kernel reads the
drawing, its record and projection, and the part's record, and gives a verdict per check; it
redraws nothing, and its help says what that leaves uncaught. When the part's hash
is no longer the one the drawing was made from, the drawing reads stale. A drawing is made again
from the part, never patched (ARCH-111).

- :mod:`.record`: the part's record as read here, the projection and the drawing's record in
  its two layouts. Layout 2 has the fields for the datum, the holes with their fits and position
  tolerances, the fit table and the STEP file with manufacturing information (ARCH-110).
- :mod:`.kernel`: how a script is run on the tool environment's interpreter, and the two
  scripts of the drawing made today.
- :mod:`.sheet`: the SVG and the record composed from the projection.
- :mod:`.check`: the five checks of every drawing, and for a record of layout 2 the check
  modules it lists by name (``check_features``, ``check_fits``, ``check_pmi``).
- :mod:`.cli`: ``physgate drawing example-part``, ``make`` and ``check``, and the commands
  ``run``, ``stale`` and ``release`` that each belong to a module it names.

Which layout a drawing's record is written in is the sheet's to say. A check module or a
command's module that is not in a version is answered there as not built: a line that fails, a
command that refuses. So a drawing lacks whatever of these its version has no module for: STEP
AP242 with product manufacturing information, ISO 286 fits, geometric tolerances and datums,
and the person's sign-off through the approval queue that ARCH-110 asks before a drawing is
released. The assembly manual and a PDF are not this package's. Nothing here claims a
drawing is fit to manufacture from, and no model is called.
"""
