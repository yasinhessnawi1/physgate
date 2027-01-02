# `physgate.evaluation.observe`: every number with its provenance

This package reads run directories and says what a run was made from, what it
did, what it cost, whether a rerun reproduced it, and how much repeated runs
vary (ARCH-145, ARCH-150). It writes into no run. The one file it writes is a
cost trend, which belongs to no single run.

**Every number the commands print carries the manifest id of the run it came
from.** The id is the sha256 of the run's `run.json` as written. Each reader
holds it to the digest on the run's first event line, so a number never names a
configuration the run did not start under.

## What it owns

| | |
|---|---|
| `manifest.py` | `read_manifest(run_dir)` → `RunManifest`: the resolved configuration, the request fields the pinned binary sends that no setting pins (thinking, context management, beta list, measured per version), the served catalog and flags the decomposition call observed, the policy-limits digest, the machine each driving process recorded, and every artefact by content hash. The artefacts are the brief, the specification commit and tree, each merged attempt's commit and merge with their trees, the run branch's head and tree, the journal's digest and head revision, the store's last commit and tree, each trajectory's seal, each sealed simulation record's seal (`series`, empty for a run that recorded none), and the installation manifests. A commit git cannot find is an error, never a blank |
| `trace.py` | `read_traces(run_dir)` → `RunTrace`: per stage of each attempt, in the log's order (by the sequence number of its line, never by its timestamp), when it began and how long it took; per session, how it ended, its tokens, whether any were partial, and its wall clock from the spawn line to its end line. That wall clock **includes the orchestrator's setup for the session**. It also gives decomposition, reviewer and routing tokens, and every gate check through the gate's own reader. Derived from the log, never written beside it |
| `calls.py` | `read_call(stream, session_id)` → `RecordedCall`, `run_calls(run_dir, attributions, review_roots, seals=stream_seals(events))`: each call's cache writes by time to live and the binary's own figure, from its result event, a stream held to the seal its session's end recorded (one that is not is not read, and its call is named in `seal_broken`). A review resumed to repair its verdict is read over every stream its resumes wrote. A plan call is read from the one stream that says it is its session's, wherever its round, its second call or its re-plan ran. `unnamed_plan_calls(run_dir, events, attributions)`: the plan calls, the first among them, that were started and are on no line of the log |
| `cost.py` | `load_price_sheet(date)`, `price_run(run_dir, sheet, review_roots=…)` → `CostLine`, `append_cost_line(trend, line)`, `append_ratio_line(trend, line)`, `read_trend_lines(trend)`, `read_trend(trend)`; and the two rules for a run that is over, `require_over(run_dir)` for the trend and `require_ended(run_dir)` for a comparison. See *Cost* below |
| `ratio.py` | `Ratio`, `ReviewCost`, `RatioLine`: the ratio and its trend line |
| `sequence.py` | What a rerun compares: the normalisation, the exact records, the decision sequence, `first_divergence`, `level_of`, `scored_steps` for the steps and the pauses of an ended run, and `parted_before_stop` for a rerun that stopped. See *Reproduction* below |
| `rerun.py` | `rerun(recorded, …)` makes the run again through `physgate decompose` and `physgate run`, and `compare_runs(a, b)` → `Comparison` |
| `on_disk.py` | `compare_on_disk(recorded, rerun)` → `Comparison`: the same for a rerun made before, with the inputs of the two held to each other from their records. It makes nothing and writes nothing |
| `variance.py` | Ordering and merge-decision variance (definitions in the module docstring): `measure_variance(run_dirs)` over recorded runs, and `repeat_run(recorded, n=…)` to make the repeats as reruns |
| `compare.py` | `compare(baseline, candidate)` → `SideBySide`, refused across drifted pins: a model string, the effort level, the output-token limit, the binary version, the endpoint |
| `cli.py` | The commands below |
| `prices/` | The dated price sheets, one JSON file per date, never edited |
| `exceptions.py` | The domain exceptions, each with a context mapping |

## Commands

```
physgate manifest --run-dir R
physgate trace    --run-dir R
physgate cost     --run-dir R --prices 2026-10-16 [--review-root RR …] [--append TREND]
physgate rerun    R --brief B --run-id NEW --run-dir NEWDIR --target T --install I --review-root RR
physgate rerun    R --compare-only RERUN
physgate variance --runs R1 R2 …
physgate variance --repeat R -n N --brief B --target T --install I --runs-dir D
physgate compare  BASELINE CANDIDATE
```

Output is JSON on standard output. A refusal, or a record that does not hold,
prints `{"error": …, <context>}` on standard error and exits 2. `rerun` prints
the comparison with `reproduced`, the `rule` that judged it, the `first`
divergence that decided, `rerun_ended`, and `notes` in plain words. Its exit codes are
0 for reproduced, 1 for not reproduced and 2 for no verdict.
`cost` exits 1 when a call's price disagrees with the binary's own figure for it,
or when the line is a lower bound (`lower_bound`: a call's cache lifetime was not
read, or its result was not reached, as a review's is when no `--review-root` names
where it ran); a lower bound is said on standard error too, with the calls it is
short by. The line, with what it found named, is printed and appended either way.
Only a run that is over is appended: one that waits, or halted where a resume or a person may
still take it on, is refused with `--append`, since a trend holds one line per run, and printed
without it. A run whose halt nothing can lift (a failed plan call, a full disk, an incident no
command resolves) is over, unless a session it started has no end on the log. A plan the
account's usage limit stopped is refused too: it is made again when the limit resets.

The trend knows a run by its configuration, not by its directory. So once a run whose plan
failed is on a trend, a run made again with the same `--run-id` and inputs is refused there as
the same run: give it a new run id. Whether a person may still take a halted run on is asked of
its log alone. So a run halted on an incident a person may resolve stays refused, even where
`physgate incident resolve` refuses it too, because its stream or its policy limits were changed
or lost since, or cannot be shown.

## Reproduction

The binary exposes no seed and no temperature. So what "reproduces" means is
set by what is controllable, at two levels, chosen from the recorded endpoint.

- **Exact**, when a scripted endpoint on this machine (a loopback address)
  answered the run, or nothing did.
  - These must match: the configuration, every event line field by field, the
    ledger, the queue and its decisions, the graph journal raw, and every tree
    on the run's branches and in its store.
  - Normalisation comes first, and it is exactly the list measured between two
    runs of one brief and seed:
    - *mapped:* the run id, the run directory, session ids (by order of first
      appearance), and commit ids (to their trees);
    - *dropped:* `ts`, the `seconds` of a worktree removal and of the
      installation check, a token line's `message_id` and a review's usage
      `message_id`s, a proposal check's
      scratch `graph_root`, trajectory seals, a spawned process's pid and
      start time and its role prompt's digest and length (the prompt can name
      the session's own directory, and a run recorded before them has none),
      when a proposed plan's call and that plan's review began and ended, the
      seal of the call's stream on the review's line,
      and the first line's configuration digest.
- **Decisions**, for a real model. Only the decision sequence is scored: the
  verdict of the plan's review and of the gate on the declared parts; each
  planned subtask; per attempt the gate verdict and failing check (or why it was
  skipped), the review verdict, and how the attempt ended; the integration gate;
  and a halt.
  - The exact records are still compared and reported, as measured differences.
  - The prompt itself differs between reruns: the binary's own context carries
    the branch, a short commit id and the date.
  - **A pause is no difference** between two ended runs, in either of them. Left out are the
    halt, the failed sessions right before it that it was written for, and the steps of the
    attempt that the resume took again from its checkpoint. A pause is a halt that a resume took
    on, and whose line on the log gives one of three reasons:
    - the account's usage limit;
    - a refused credential;
    - a failed machine: the OS layer would not start, or every try of a review ended on a full
      disk until its retries ran out.
  - Each pause left out is in `pauses_recorded` or `pauses_rerun` and in the notes, with its kind,
    whatever the verdict is.
  - **Every other stop is a difference**: an incident, and a halt whose retries ran out on an end
    that is the session's own (its turns, its time, its prompt, its refused calls) or that does
    not say whose it was (no result, an unexpected exit, an API error). The log calls it an API
    error alike when the service was down, when it refused a request for what was in it, and when
    an answer was cut at the output cap, so a run that halted on an outage is a difference too.
    A review's halt names the cause of its last try alone, so one whose tries did not all end
    alike is in doubt and a difference. So are the steps a resume took again
    after one of these or after a kill, and a failed session the loop tried again with no halt.
  - A queue item's id begins with the run's own id, which is replaced by a placeholder on both
    sides, here and in the decision sequence of the exact level. The rest of the id is compared,
    and another run's id in it is not replaced.

- **Exact up to a resume**, at the exact level, when either run's log holds a
  `resumed` line: a second process took that run over. The two logs cannot match
  line for line, since only one holds what the resume wrote.
  - These must match exactly: the ledger, the queue and its decisions, the
    graph journal, every git tree, and the decision sequence.
  - The event log must match exactly up to the first `resumed` line, and its
    first divergence, if any, must be that line. Anything that parts earlier fails.

A divergence names its record, its position, the event line it stands for, the
first differing field, and the subtask, attempt and stage. A comparison says
which rule judged it (`exact`, `exact_to_resume`, `decisions`, or `decisions_to_stop` for a
rerun that has not ended).

**What is compared is changed by a dated decision**, kept in `sequence.py`. The
clock times and the seal of a reviewed plan's lines, and the two verdicts given
before any attempt, date from 31.12.2026. So does the verdict on a rerun that
stopped after it had decided otherwise. Two more date from 02.01.2027, approved by the project's
owner: a pause is no difference between two ended runs on a real model, and the run's own id at
the head of a queue item's id is replaced. A comparison reported before a change is not made
again. The variance of repeated runs is not made from the decision sequence, and
did not change.

**A run that has not ended is compared with no other** (`cost.require_ended`). One
that paused on the account's usage limit, waits for a person, halted where a
resume or a person may still take it on, or was stopped midway is refused by name,
with exit 2, and the refusal says what to do. The variance over repeats holds its
runs to the same rule. `physgate rerun` asks it of the recorded run before it
makes anything, and of the rerun before it compares. A rerun that stopped can be taken to
its end with `physgate resume`, and `physgate rerun R --compare-only RERUN` then gives its
verdict. A rerun that stopped where a person is needed is kept and is not replaced by
another try, since the stop can itself be where the two part.

**One exception: a rerun that stopped after it had decided otherwise is not reproduced**
(rule `decisions_to_stop`, exit 1). It holds for a rerun that wrote that it stopped: it
paused, halted, or waits for a person. It is judged at either level on the decision steps
that both runs hold, and the answer names the first that differs and says that the rerun
has not ended.

- Only whole steps count. Left out are the steps of an attempt still open, those a resume
  took again, and the stops themselves: a pause, a failed session, an incident, a halt.
- The steps are compared in their order, as in every other comparison. The loop takes one
  attempt at a time, so the order is itself decided by the plan and the steps before.
- From the first decision a person gave in either run on, what the loop does next depends on
  when it was given. From there each module's attempts are compared with the same module's
  alone, and no order among modules is a difference.
- From there on a contract's test, its rulings and the integration gate are compared only where
  both runs had merged the same attempts in the same order, since the result depends on them.
  **Not compared from there on** are the steps that follow from what the person answered and
  when: a module sent to a person, reopened, returned, held, released or completed, a follow-up
  ended, and a sign-off or a contract's item raised.
- What a person answered is given to a run and is no step. Where both runs' people answered one
  item otherwise, `answered_otherwise` and a note name it, here and for two ended runs. It
  decides nothing.
- Where nothing differs there is no verdict, and exit 2. So it is for a rerun killed or
  still going, for a plan the usage limit stopped, and where the recorded run has not ended.
- The variance over repeats keeps refusing every run that has not ended.

**A rerun already on disk** is compared with `--compare-only`. It is an option of `rerun`
because it gives the same verdict in the same form with the same exit codes, and its value is
the one thing it needs besides the recorded run. What a new rerun is made from (`--brief`,
`--run-id` and the rest) is refused beside it, since nothing is made.

- The two records are held to each other on what a new rerun is held to: the brief, the
  harness checkout, the target's head, the endpoint, the binary's version, the seed and the
  other parameters, and the tool environment, the role interpreter and the account's name.
- What a record does not hold is named in `not_recorded` and in the notes, also where a rerun
  only measures it again (the git program, the OS layer, whether a network limit is enforced, the
  binary's own bytes). Where both records hold one of those and differ, it is named in
  `measured_otherwise`: a rerun is not held to it.
- A run compared with itself or with a copy of itself is refused, a copy whose run id was
  changed among them (it holds the same sessions, or began at the same instant). So is a run
  in which a person restarted a module, on either side.
- A rerun that was resumed is judged by the rule above for its level. The exact level counts a
  pause as a difference, since it is a step only one run holds. The decisions level leaves it out.
  `same_beside_stops` says whether the two took the same decision steps with every stop left out,
  an incident among them, and at the exact level whether every record but the event log is the
  same too. It decides nothing, and its note is given only where the runs are not reproduced.
- A last log line with no newline is a write a kill cut short, and is left out. Any other record
  that cannot be read is refused with exit 2, and never read as a difference.

A new rerun is refused, before anything runs, when any of these differs from what the
run recorded: the brief, the harness checkout, the target's head, the endpoint,
or the binary's version. It is also refused when it would reuse the recorded
run id.

## Cost

- **Price sheets.** A sheet names the page its prices were read from, when, and
  that page's digest; the same for its USD to NOK rate. Prices are in USD per
  million tokens, per token class.
- **Cache writes, per call.** The five-minute and the one-hour cache have
  different write rates, and the account does not say which a write went to. The
  sheet of 2026-09-27 prices every write at the five-minute rate, on the premise
  that the binary sets no time to live; on the subscription it writes one-hour
  entries, so its lines are low. From 2026-10-16 a sheet prices per call
  (`cache_write_ttl: per_call`, both rates for every model): each call's writes are
  split by what its own result event records (`usage.cache_creation`), read by
  `calls.py` from the call's stream. A call whose result is not read is priced at
  the five-minute rate and named on the line (`reconciliation.ttl_unread`). So are a
  compaction's own writes, which the result's split leaves out, in both arms alike.
- **Reconciliation.** Every call whose result reports the binary's own
  `total_cost_usd` is held to it: the line's `calls` keep both figures, and its
  `reconciliation` names every call that disagrees (`differs`) and every call
  with no figure read (`unread`). A review's stream lies under its review root,
  which the run does not record: name it with `--review-root`.
- **A price change is a new dated sheet**, with its digest added to
  `KNOWN_SHEETS`. It is never an edit: an edited sheet does not load.
- **Pricing a token.** It is priced at the model that spent it. A model the
  sheet does not price is refused, never priced at zero.
- **The auth mode.** A line's `basis` is `list_price` on an API key. On the
  subscription it is `list_price_estimate`: the subscription is not billed per
  token, and the line's own schema ties the basis to the auth mode.
- **The trend file** is JSON Lines. A line is a run's `CostLine`, or the
  paired-versus-generalist `RatioLine` (`ratio.py`, `kind: "review_ratio"`). Each
  has one writer: `physgate cost --append` for a run's cost, and
  `physgate ratio --baseline <baseline.json> --append` for a ratio, read from an
  existing generalist review and held to the records beside it (its
  `generalist.json` and its own review line), with no model call. There is one
  reader, `read_trend_lines`; `read_trend` is its cost lines. The reader refuses:
  - a line cut short, or one that is neither line;
  - a ratio line whose ratios are not its two reviews' figures;
  - a sheet date cited with a second digest;
  - a run, or a ratio, repeated at one sheet's prices.

  The trend file lives outside every run directory, so the hooks' run-directory
  protection does not cover it. Each line can be recomputed from its run's own
  event log.

## Formats and their one reader each

For any consumer, a user interface included: read through these, never
the files.

| Format | Model | Reader |
|---|---|---|
| a run's manifest | `RunManifest` | `manifest.read_manifest` |
| a run's traces | `RunTrace` | `trace.read_traces` |
| a price sheet | `PriceSheet` in `DatedSheet` | `cost.load_price_sheet` |
| a cost line and the trend | `CostLine`, `RatioLine` | `cost.price_run`, `cost.read_trend_lines` |
| the paired-versus-generalist ratio | `Ratio` in `RatioLine` | `generalist.ratio_line_from` |
| a rerun's comparison | `Comparison` | `rerun.compare_runs`, `on_disk.compare_on_disk` |
| variance over runs | `VarianceReport` | `variance.measure_variance` |
| two runs side by side | `SideBySide` | `compare.compare` |

## What it deliberately does not own

- **How a run is made.** `rerun` and `repeat_run` go through the orchestrator's
  own commands. The observability layer never drives a loop itself.
- **What the gate checks mean.** Per-check records are read through
  `gate_events`, the gate records' one reader.
- **A model changing behind an unchanged string.** `compare` refuses a changed
  string, a changed effort level or output-token limit, a changed binary version
  and a changed endpoint, and reports a changed gate mode, auth mode or harness. It cannot see a
  provider serving a different model under the same string.
