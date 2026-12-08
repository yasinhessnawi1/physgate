# The risk-table row R-EV-01 answers, from the thesis's frozen pre-registered risk table (verbatim)

Caption: Pre-registered risks, early measurements and kill criteria. Week numbers count from the start of the semester. Thesis-phase rows carry no kill criterion this semester.

| Risk | Early test | Week | Kill criterion | Reasoning |
|---|---|---|---|---|
| Held-out scenarios do not compose | Implement one feature deliberately in isolation and check it fails the held-out tier. Report the visible-minus-held-out gap weekly. | 4, then weekly | Regenerate the tier if the isolation probe passes held-out, or if the gap is exactly zero in every week through week 8 on tasks above trivial size. | The gap scales with artefact size in the defining study, so a gap of zero on non-trivial tasks means the tier is not discriminating, not that hacking is absent. |
