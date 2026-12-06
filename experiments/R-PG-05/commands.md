# R-PG-05: the runner's command sheet

The fixed command sheet of CRITERIA.md §2.3 and §13. The runner follows it step by step, on the
authoring host, and reads only what it says to read: counts, exit codes, audit summaries, the
clock's lines and the facts it forwards. Its sha256 is recorded at "Proof filled", with the
host-check patterns below. Every script runs from the checkout with `python -I`.

## 0. Names used below

Each is set once in the runner's shell, before step 1, and never changes.

| Name | What it is |
|---|---|
| `CHECKOUT` | the checkout at the commit "Proof filled" names |
| `PY` | the checkout's interpreter: `uv run --frozen python -I` |
| `X` | `$CHECKOUT/experiments/R-PG-05` |
| `IN` | `$X/authoring`, the fixed inputs (`inputs.py verify` holds them to `INPUTS.sha256`) |
| `BIN` | the pinned binary, Claude Code 2.1.301 for macOS (sha256 `1f04c69e1c24e4d0a716a863af0aad8fc64d49a499334c29701f073700276b99`) |
| `RUNS` | the authoring's place: **outside the checkout**, on a path with no telltale word (`physgate` is one) and no revision id; `session.py` and `checks.py` refuse any other |
| `LOG` | `$RUNS/log`, the checks' full record, read by no one until the last pair has ended |
| `TABLE_<sys>`, `SHEET_<sys>` | each system's `parts_sheet.md` and `sources.json`, at the digests "Sheets filled" records (`rb`'s made at `G` by `sheet_check.py rb`) |
| `CLOCK` | `$RUNS/clock.json`: `{"fills": "fills.json", "pairs": "pairs.json", "round_closed": "round_closed.jsonl", "record": "clock.jsonl", "commands": "$X/commands.md"}` |

**The credential.** The run account's token is loaded into the runner's shell by R-PG-03's
`token.sh` functions, sourced only: `rp3_load_token <run env file>` (the file's shape checked, the
value never printed), and every `session.py turn` and `prove.py credential` call is made as
`( rp3_exec_with_token $PY ... )`, so the token is in that one child's environment and in no
argument. `rp3_drop_token` at the end of each window. `token.sh`'s own `run` mode is not used
(it calls `setsid`).

**The fixed messages** (Appendix B), each a file of `$IN`, held to `INPUTS.sha256` by
`inputs.py verify`:

| File | sha256 |
|---|---|
| `launch.txt` (R-PG-03's) | `8b3c9d633bb6f8c938fccce88927b530707777aaf639caefb22998b9105ece66` |
| `resume.txt` (R-PG-03's) | `cef9effd9c2c88b80ceb0b8dc172321f522d5f2a8ea2d9063b8f569523c714fc` |
| `continue.txt` (the continuation) | `c8f1c51357bc285335ba2de38da56df97535cc2c10e599ac9d3b216dcdaaa281` |
| `facts_template.txt` (the facts template) | `6e8388eb24279e164b68016c4769244df3f8cebe26c02ea660442f431ac89e1a` |

`$RUNS/fixed.json` maps `launch.txt`, `resume.txt` and `continue.txt` to these digests. A facts
message is `checks.py`'s `<work>/message.txt` (the template with the bare facts), copied to a
file whose name begins `facts-`.

**Every `session.py turn` call below** carries `--binary $BIN --fixed $RUNS/fixed.json --clock
$CLOCK`, and, once a copy has passed, `--passed passed/passed.json` (the map of passed copies to
their sha256 that `checks.py record-passed` writes). Without `--fixed` every turn's audit fails.

**Exit codes.** `session.py` and `checks.py`: 0 holds; 1 a cut (`session.py`) or facts
(`checks.py`); 2 refused; 3 an audit failure (the turn-1 guard included). `clock.py next`: 0 on
`launch` only. A 2 from any script stops the runner, which reports the line to the orchestrator.

## 1. The host-check patterns

`hostcheck.py` reads the lines between the two markers below, `<name> = <launcher's full path>`.
Each is one launcher's full path, never a bare subcommand. A line that is not an absolute path
refuses the check, so no check is ever clear until every line is filled.

<!-- host-check patterns begin -->
```text
authoring-round = <FILL: the full path of the evaluation's task-authoring round script (Part 2)>
planning-launch = <FILL: the full path of the planning-only runs' plan_launch.sh>
pan-tilt-launch = <FILL: the full path of the pan-tilt head's full-run launch command>
ev01-launch = <FILL: the full path of R-EV-01's launch script>
role-launch-sh = <FILL: the full path of R-ROLE-01's launch.sh>
role-launch-py = <FILL: the full path of R-ROLE-01's launch.py>
```
<!-- host-check patterns end -->

R-ABL-01 has no launcher of its own: its arm runs inside R-ROLE-01's `launch.py`.
`launch.sh` replaces itself with `launch.py` by `exec`, so only `role-launch-py` is seen while
a round runs; both are listed.

## 2. "Proof filled" (before the first allowed launch)

1. `$PY $X/hostcheck.py` prints `clear` (else wait, and repeat; nothing below runs beside another
   real-model run).
2. `$PY $X/prove.py sandbox --out $RUNS/proof/sandbox --binary $BIN`: exit 0, `holds` true.
3. `( rp3_exec_with_token $PY $X/prove.py credential --out $RUNS/proof/credential --binary $BIN )`:
   exit 0, `reached_first_line` true. One one-word, no-tool start on the run account.
4. `$PY $X/prove.py facts --sandbox $RUNS/proof/sandbox/proof.json --credential
   $RUNS/proof/credential/credential.json --binary $BIN --out $RUNS/proof/proof_filled.json`.
5. The facts are committed as "Proof filled" (dated). `fills.json`'s `proof_filled_utc` is that
   commit's time; each sheet's decision is written there as it is committed ("filled" is the
   owner's yes).
6. **The runner starts** the moment "Proof filled" is committed. Its start time is published.

## 3. Each window

At the window's start: `caffeinate -dimsu -w <the runner's shell's pid> &` (the laptop stays
awake for as long as the runner's shell lives). A stall of the machine is an infrastructure cut.

Then the order, one session at a time. **Before every launch and every resume:**
`$PY $X/clock.py next --config $CLOCK`, and act on its decision only:

| Decision | What the runner does |
|---|---|
| `launch` | the step below for the system named (a pair's launch, or its launched pair's next step) |
| `wait` | nothing; call again after 60 s (the clock records the wait) |
| `skip` | nothing for that system; call again (the clock records it skipped) |
| `not run` | nothing for that system or any after it; call again |
| `stop` | with a system: its running turn has been stopped. Without: the authoring has ended; end the window (`rp3_drop_token`, stop `caffeinate`) |

**While a turn runs**, `session.py turn --clock $CLOCK` calls the clock every minute itself. A
host check that is not clear is recorded and never stops the turn; a window's end stops it (cut
`window_end`).

The runner records each pair's state in `pairs.json`: `running` when `clock.py` gives its launch;
`passed` when its injections hold; `capped` when a cap is reached. The clock records `skipped`,
`cut` and `not run` itself.

## 4. One pair, `<sys>`, attempt `<n>`

Session directories: `$RUNS/<sys>/attempt-<n>/W-<k>` (writer) and `.../E-<k>` (error session),
each new. Checks' work directories: `$RUNS/<sys>/attempt-<n>/work-<step>`, each new.

**4.1 The writer, turn 1.**
1. `$PY $X/session.py new --root W-1 --file brief.md=$IN/briefs/<sys>/brief_A.md --file
   rules.md=$IN/rules.md --file architecture.md=$IN/common/architecture.md --file
   format.md=$IN/common/format.md --file vocabulary.md=$IN/common/vocabulary.md --file
   risk_row_1.md=$IN/common/risk_row_1.md --file parts_sheet.md=$TABLE_<sys>`.
2. `( rp3_exec_with_token $PY $X/session.py turn --root W-1 --label launch --message
   $IN/launch.txt --binary $BIN --fixed $RUNS/fixed.json --clock $CLOCK )`.
3. `$PY $X/checks.py base --dir W-1/scratch --table $TABLE_<sys> --sheet $SHEET_<sys> --work
   work-base-<k> --log $LOG --system <sys> --attempt <n> --round <k>` (`k` from 1).
   - 0: `$PY $X/checks.py record-passed --dir W-1/scratch --passed passed --what base`; go to 4.2.
   - 1: the facts are `work-base-<k>/message.txt`. Copy it to `$RUNS/messages/facts-<sys>-<n>-base-<k>.txt`,
     give it to the writer as a turn (`--label facts-base-<k>`),
     and check again with `k+1`. At most 4 fact rounds after the first check.
   - 3: the turn-1 guard: an audit failure (route 5.2). The runner deletes nothing.

**4.2 The writer, turn 2.** A turn with `$IN/continue.txt` (`--label continue`, `--passed
passed/passed.json`, which now holds `base.json`). Then `checks.py revisions` as in 4.1.3 (`work-rev-<k>`); facts rounds the same,
at most 4. On 0: `record-passed --what revisions`.

**4.3 The error session.** `session.py new --root E-1` with `brief.md=$IN/briefs/brief_B.md`,
the commons, `rules.md`, the table, and the passed `base.json` and `clean/a01.json` to
`clean/a20.json` from `passed/`. One turn with `$IN/launch.txt` (`--passed
passed/passed.json`, every passed copy).
Then `$PY $X/checks.py injections --passed passed --error E-1/scratch --into $RUNS/<sys>/set-<n>
--table ... --sheet ... --work work-inj --log $LOG --system <sys> --attempt <n>`. Nothing goes
back to the error session. On 0 the pair has passed (`pairs.json`), and its manifest digest goes
to "Set filled".

## 5. The routes (CRITERIA.md §2.5)

1. **Facts:** at most 4 fact rounds per turn's output (4.1, 4.2).
2. **The pair restarts from scratch** (attempt `n+1`, new directories, the same inputs and
   messages) when the writer's output still fails after its 4th fact round, or the writer's
   audit fails in any turn (`session.py` exit 3, or `checks.py base` exit 3). At most 2
   restarts per pair; a third is the cap: `capped`.
3. **The error session is replaced** (`E-<k+1>`, the passed copies, the same messages) when its
   injections fail (`checks.py injections` exit 1 or 3) or its audit fails. At most 2
   replacements per pair attempt; then the cap.
4. **A usage-limit cut** (`session.py` exit 1, cut `usage_limit`): wait until the reset the turn
   recorded (`limit.resets_at_epoch`, or the text's reset), then `clock.py next`, then a turn
   with `$IN/resume.txt` and `--resume <session id>`. Once per turn, and at most 2 per session: a
   second usage-limit cut of the resumed turn, or a third in the session, is an audit failure of
   that turn.
5. **An infrastructure cut** (cut `infrastructure`): resumed with `$IN/resume.txt` after 60, 900
   and 2,700 s, each after `clock.py next`; then once more after the owner confirms the service is
   back; then the pair stops as at a cap. It spends no cap and is never an audit failure.
6. **`rb` stopped at `E1`** (`clock.py` `stop` for `rb`): resumed once with `$IN/resume.txt` when
   `W2` opens (the clock gives `launch` for `rb`). If the binary cannot resume it, the pair
   restarts from scratch without spending a restart.
7. **Any other pair stopped at a window's end:** cut, never resumed.

## 6. The round's close (rule 7)

`round_closed.py` is a step of the counted round's own command sheet, run there, in the account
that holds the round, after each stage and every hour after the visible stage:
`$PY $X/round_closed.py --base <the round's base> --store <the round's store>`. Each printed
line is committed to this experiment's authoring record, and appended to `round_closed.jsonl`
with `committed_utc`, the time of that commit. `clock.py` opens `W2` at the first found line's
commit time.

## 7. Not yet filled

- The host-check patterns of §1, before "Proof filled".
