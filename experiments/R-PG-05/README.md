# R-PG-05: does the physics gate's behaviour on planted errors carry over to other designs?

A pre-registered experiment. [`CRITERIA.md`](CRITERIA.md) is frozen by the commit that adds it;
the commit it is made on is `G`, the gate under test. Nothing in `CRITERIA.md` changes after the
first metric is produced. An amendment is a new experiment that cites this one.

## What it measures

Every measured gate figure so far comes from one design: the self-balancing robot stand-in of
R-PG-01 and R-PG-02. R-PG-05 gates planted errors and their clean twins in four new designs, gate
only and with no model reading any record:

- a two-axis pan-tilt camera head (`pt`), a battery winch (`wi`) and a single-axis linear stage
  (`ls`), inside the gate's vocabulary of DC electromechanics;
- a heated enclosure (`he`), deliberately outside it;

against a robot control (`rb`) authored under the same protocol, and the robot's published sets
re-gated at `G`. Each system gets 20 injected items and 20 clean twins, written by one fresh
author pair. The scored criteria are twin failures in-class (G1), twin failures on the outsider
(G2) and propagation catches (G4); the other catches and coverage are descriptive under a reading
fixed in advance. `CRITERIA.md` §1 to §9 state the question, the set, the definitions, the
analysis and what each outcome may be called.

## What exists at the freeze

This commit holds only:

| File | What it is |
|---|---|
| `CRITERIA.md` | the frozen criteria, every freeze fill made by script at `G` |
| `sheet_inputs.md` | the parts of the criteria fixed when parts-sheet drafting started, extracted verbatim on 5.12.2026 (sha256 `9e10b1bcbc8e244aaf7e30119a271da8f5841eecf7d373f2dad95184a5893ada`); each of its four sections occurs in `CRITERIA.md` exactly once, byte for byte |
| `freeze/freeze_fills.py` | the script that read every freeze fill at `G` and checks them again |
| `README.md` | this file |

**No corpus file and no experiment script exists before this commit**, beyond the freeze fill
script above. The four new parts sheets were drafted from 5.12.2026, after the fixed parts were
hashed, as `CRITERIA.md` §2.4 and R7 item 9 disclose. They are not in this commit: they are
published with the set (§12).

### Re-making the fills

From a checkout whose gate, tables, converter and R-PG-02/R-PG-03 files are `G`'s (the freeze
commit itself qualifies: it changes only this directory):

```
python -I -B experiments/R-PG-05/freeze/freeze_fills.py facts  --g <G>
python -I -B experiments/R-PG-05/freeze/freeze_fills.py verify --g <G>
```

`facts` prints every value the freeze filled: the §3.1 hashes, the §3.2 diff, `rb`'s edited table
made by R-PG-03's own `sheet_check.py` `table` step and the fixed converter call on it (§2.4), and
every digest the text gives in full. `verify` holds the committed `CRITERIA.md` to a fresh reading:
each fill occurs once, the four sections of `sheet_inputs.md` occur once each, no marker is left,
and the Status date is the UTC date of the commit that added the file. Both print counts and
digests only.

## How the rest is built

Everything below is written after the freeze, under this directory, run with `python -I` and
tested on the instrument's own test corpus or synthetic fixtures only, never on a set of this
experiment (`CRITERIA.md` §13). The frozen files of R-PG-02 and R-PG-03 are adapted, never copied
or moved; R-PG-02's sandbox guard is the one exception, held byte for byte to its sha256.

1. **The sheet and rule checks.** `sheet_check.py` (the converter calls, the counts, the givens,
   the alternatives per role, the rule rows and the telltale scan) and `rules_check.py`. The owner
   says yes or no to each new sheet once its checks have passed.
2. **The authoring procedure.** R-PG-02's: a runner following a fixed command sheet
   (`commands.md`), `session.py` with the pinned binary and the guard, `prove.py` for the
   two-session sandbox proof and the credential check, `checks.py` for the checks between turns,
   the briefs built by script from R-PG-03's with Appendix A's substitutions, and the fixed
   messages of Appendix B.
3. **The clock.** `clock.py` (§2.6 as code), `hostcheck.py` (the host check) and
   `round_closed.py` (rule 7's reading).
4. **"Proof filled"**, then the first allowed launch (§2.6 rule 4), then the authoring, one pair at
   a time in the order `rb`, `pt`, `he`, `wi`, `ls`, under §2.6's windows and cut rules.
5. **The pass.** `gate_pass.py` and `tally5.py`, written and tested on fixtures, their sha256
   published at "Scripts filled"; then "Anchor filled" (the robot's published sets at `G`, counts
   only); then "Set filled" per system, the gate pass and its repeat, the tally and `RESULT.md`.

Each later fact ("Proof filled", "Sheets filled", "Set filled", "Scripts filled", "Anchor
filled") goes in its own dated commit, never a choice and never adjusted to a result. The corpora
and the new parts sheets are kept off `master` until a later full run of the pan-tilt head has
ended, so that run's sessions cannot read them.
