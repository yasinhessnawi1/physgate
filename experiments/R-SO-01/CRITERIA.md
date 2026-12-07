# R-SO-01: the timed human sign-off (pre-registration)

> Git-tracked and public. `ARCH-nnn` and experiment IDs only.

**Status:** a registration from the commit that adds this file, frozen by the owner before the
first decision of the session. Nothing here is changed after the first item is opened. An
amendment is a new registration.

**Written:** 7.12.2026, from the session protocol of 4.12.2026 (item set and order fixed then,
before anyone saw the owner's answers).

**Frozen:** pending (the owner, before the session).

**Rule:** a measurement that turns out to be impossible as specified is reported in `RESULT.md`
as a deviation, with its reason. The measure is not rewritten.

## 1. What is measured

ARCH-130's acceptance is a **median review time under one minute** per approval item. An item
that cannot be decided in that time is logged as a sign that the decomposition is too coarse. A
part's choice (have, make, find) is neither logged nor counted. This has not been measured
before: every sign-off and escalation in the runs so far was decided by the orchestrator under
the owner's written delegation.

The session measures it on one engineer, the owner, deciding real items that four earlier runs
raised, on copies of those runs, in the operator UI, at one sitting.

The app already measures review time:

- the UI's server stamps when it renders an item's view;
- the decision line carries that stamp as `shown_at`;
- `review_time = ts − shown_at`;
- a decision written more than 60 s after `shown_at` is marked `decomposition_defect`.

The view is fetched when the item is picked, never on a timer, so picking the item again
restarts the clock.

## 2. The runs and their copies

Four earlier end-to-end runs of the show brief: `e2e-15c`, `e2e-show1e`, `e2e-show1b`,
`e2e-show1c`. Each is copied whole, as a file-system clone, under its own name into one new
session folder; the item ids carry the run id. The originals are never written. Each copy is
checked against its original (sha256 of `queue.jsonl`, `queue_decisions.jsonl` and
`events.jsonl`; a recursive comparison of the folder, symbolic links compared as links).

**The answer key** is each original's `queue_decisions.jsonl`, pinned here by digest before
anyone reads the owner's answers. It is read for the comparison only after the last item.

| Run | `queue.jsonl` sha256 | `queue_decisions.jsonl` sha256 (the answer key) | `events.jsonl` sha256 |
|---|---|---|---|
| `e2e-15c` | `4565783b23514be903cd29bc2496801225d4cf809d349a6b94a3daf3d039b2ce` | `5d52df47c3640c1002337edc8d91b6418190f7af14d8116f6afb69b6c7c649c8` | `c32742bc429032eddcb2ceea6e8830d15e12fcafa204945f4aecbca159a8c380` |
| `e2e-show1e` | `5aff58cd3b08d28460685a10b69067549641f30589a450b49b270dd504b10c76` | `a237eed369b1b5c8675f2f655c603ea45a00da6a5360d8bb80f3ec79ac698f3d` | `10fb8f092e6fdfcc1386f3731fbcfea8e14582ccc3686a419a0b7e129b4ca2c6` |
| `e2e-show1b` | `364c93403718968ef6556290430ea7927d9177673af4d7f1fb22f6903fe29596` | `f764cb07db29163c5c915843ca7ae9c7ac91584365fcae04c86ef18c965f0698` | `a357db17de9fd5f9cf944d0b7db53fa730d2f1b7b0c21f44e7a0d438635802a2` |
| `e2e-show1c` | `a6ed512465ab5ffab9f154849d3ea3991c332036e2d06eddd8948921f5d18a71` | `7ab7bc4ac91b77bec6d89990fad4be0151992b820059b629e6b721ece5f10ad8` | `d8b80a6c7e0bbc638570c2381a75325048a0b1a9e62625cb3600f19ba38a9eb6` |

Digests measured 7.12.2026. A copy whose digests differ from these is not used.

**The reset, in the copy only.** The app cannot reopen a decided item: the decisions file is
append-only, a decided item's decision is refused, and a missing decisions file is refused. So
each copy's `queue_decisions.jsonl` is rewritten outside the app: every line whose `item_id` is
not a session item is kept byte for byte and in order (parts choices and every other decision
stay decided); the session items' lines are dropped; the file is kept. Lines removed: `e2e-15c`
3, `e2e-show1e` 7, `e2e-show1b` 1, `e2e-show1c` 1 (the drawing item has none). Any other count
stops the setup. The filtered file's sha256 is recorded.

**Checked before the session:**

- each copy's open items are exactly that run's session items plus the original's open items
  (`e2e-show1b-DRAWING-sensor_bracket-9ac991e1d9267c04`, which is not a session item: the owner
  leaves it alone, and it is named on the sheet as not part of the session);
- every trajectory status of every session item is `holds`. **Drop rule, fixed now:** a session
  item showing any other status is dropped from the set before the session, with that status as
  its reason, and the other items keep their relative order. Dropping is not a deviation;
  it is reported with the item and the status.
- a dry run on a throwaway copy, before the session, decides one item of each kind through the
  UI and checks that each line carries `shown_at` and a `review_time` near the wait, records
  whether a refused decision restarts the clock, checks the slot links, and records what the
  overview shows. If any check fails, the session waits.

The UI is served on the session folder alone, from the repository at the commit the app is
served from (recorded with the result), with an operator name set so decisions can be taken.
No copied run is ever resumed or run.

## 3. The items

Thirteen items: every approval item of the two named runs (`e2e-15c`, `e2e-show1e`) except the
parts items (16 in `e2e-show1e`, 8 in `e2e-15c`; ARCH-130 exempts them), and the one
exhausted-budget item of each of `e2e-show1b` and `e2e-show1c` (neither named run has one; both
were run at a repair budget of three). Neither named run has a contract item.

| Id | Run | Kind (source) | What the item shows |
|---|---|---|---|
| `e2e-15c-control-c2599c` | 15c | blocked review (`review_blocked`), control, attempt 3 | Blocked on criterion 9 at the pitch-inertia high end (recovery bound 0.990 < 1); diff 180 KB; no quantities; 1 trajectory; approve merges attempt 3, reject orders the one fix |
| `e2e-15c-SIGNOFF-control-c2599c` | 15c | sign-off, stability margin | phase margin 0.60753 rad, sensitivity peak 1.8958, delay margin 0.04269 s; the three "what to check" lines; approve signs, reject orders the module's one fix |
| `e2e-15c-firmware-a7cd7e` | 15c | blocked review, firmware, attempt 2 | Blocked on DS-4(a) anti-aliasing: the 100 Hz update and the gyro's fixed 66.7 Hz low-pass both come from the specification; diff 174 KB; 1 trajectory |
| `e2e-show1e-mechanical-a85fe2` | show1e | blocked review, mechanical, attempt 1 | Blocked on MS-30: bracket-to-chassis clearance needs chassis geometry the run lacks; diff 61 KB; 1 trajectory |
| `e2e-show1e-SIGNOFF-mechanical-a85fe2` | show1e | sign-off, sizing (the mechanical mass) | mass 0.2 kg on `interface.plant` and `mechanical.plant`, bracket 0.0035648 kg; four "what to check" lines |
| `e2e-show1e-electrical-62bbb2` | show1e | review without a verdict (`review_unavailable`), attempt 3 | The review outgrew its context (4 compactions); two refused reads are unjudged (scan hit); approve records only, reject retries |
| `e2e-show1e-electrical-62bbb2-r2` | show1e | blocked review, electrical, attempt 4 | Blocked on ES-7's second closure: the sensor's datasheet gives no peak draw; diff 46 KB; 1 trajectory |
| `e2e-show1e-SIGNOFF-control-2e2013` | show1e | sign-off, stability margin, round 1 | phase margin 0.61117 rad, sensitivity peak 1.9098, delay margin 0.022703 s |
| `e2e-show1e-SIGNOFF-control-2e2013-r2` | show1e | sign-off, round 2 (after sizing's closing pass) | the same three values |
| `e2e-show1e-SIGNOFF-control-2e2013-r3` | show1e | sign-off, round 3 (after attempt 5), 2 trajectories | the same three values |
| `e2e-show1e-DRAWING-bracket-ddb056db9ae103d9` | show1e | drawing release (`drawing_release`, after the run) | the bracket's drawing record `ddb056db…`; either verb records only; links to the Drawings screen |
| `e2e-show1b-electrical-62bbb2` | show1b | exhausted budget (`repair_budget_exhausted`), 3 attempts rejected | The last attempt's review: the README credits the +5 V rail with 2 A against about 1.9 A documented; diff 68 KB; 3 trajectories; approve merges attempt 3, reject ends the subtask |
| `e2e-show1c-firmware-ed7754` | show1c | exhausted budget, 3 attempts rejected | Unsealed simulator records named by three firmware quantities; diff 262 KB; 3 trajectories; approve records only (change check), reject ends the subtask |

"Sizing" and "mechanical mass" are one item: the mechanical sign-off owes sizing, and its bound
values are masses.

**Delegated decisions.** Twelve items carry a decision the orchestrator took under the owner's
delegation; the drawing item has none on record. Those decisions are the answer key of section 2.
They are deliberately not listed here, since the owner reads this file to freeze it before the
session; they are read from the pinned files after the last item.

## 4. The order: fixed, randomised once

- **Seed:** `20261204`.
- **Rule:** `random.Random(20261204).shuffle(ids)`, applied to the 13 ids sorted as strings
  (Python 3.12). Reproduced 7.12.2026 with Python 3.12.6: the same draw as below.
- **Chain rule, stated with the seed:** where one item's text reports another's outcome, the
  earlier item keeps the earlier slot. The two chains are a module's rounds, and a review before
  the sign-off of its merge. Inside each chain, the slots the shuffle gave are filled in the
  chain's own order.
  - The control sign-offs r1, r2 and r3 drew slots 7, 12 and 6. They take 6, 7 and 12 in round
    order.
  - Every other chain already fell in order: `e2e-15c` control review before its sign-off;
    `e2e-show1e` mechanical review before its sign-off; `e2e-show1e` electrical before its r2.
- **A dropped item** (section 2's drop rule) leaves its slot empty; the others keep their order.

| Slot | Item |
|---|---|
| 1 | `e2e-15c-firmware-a7cd7e` |
| 2 | `e2e-show1c-firmware-ed7754` |
| 3 | `e2e-show1e-mechanical-a85fe2` |
| 4 | `e2e-show1e-SIGNOFF-mechanical-a85fe2` |
| 5 | `e2e-show1e-electrical-62bbb2` |
| 6 | `e2e-show1e-SIGNOFF-control-2e2013` |
| 7 | `e2e-show1e-SIGNOFF-control-2e2013-r2` |
| 8 | `e2e-show1b-electrical-62bbb2` |
| 9 | `e2e-15c-control-c2599c` |
| 10 | `e2e-show1e-DRAWING-bracket-ddb056db9ae103d9` |
| 11 | `e2e-15c-SIGNOFF-control-c2599c` |
| 12 | `e2e-show1e-SIGNOFF-control-2e2013-r3` |
| 13 | `e2e-show1e-electrical-62bbb2-r2` |

## 5. How each item is decided

1. **Before the item**, on the sheet, the owner answers: "Do you remember how this item was
   decided?" (yes / partly / no), without looking it up.
2. **Open the item** in the Queue screen, by the slot's link on the sheet (the screen takes an
   `item` query parameter) or by picking the run and then the item by its id. Pick it once.
   Nothing is written while the item is open: a screen recording is the independent clock, and
   writing would add seconds that count against a 60 s bar.
3. **Look at what is needed.** Allowed: the item's own view (decision required, diff, finding,
   quantities, trajectory), its trajectory, and for the drawing item the Drawings screen it links
   to. Not allowed: the overview, the run timeline, design files, or the original runs. The
   overview strip shows each subtask as merged or rejected from the event log, so it gives the
   delegated outcome away. Opening one anyway is noted on the sheet.
4. **Decide in the app** with approve or reject and a note. A reject needs a note. An approve of
   a blocked review needs a note saying how the blocked check is decided. If the app refuses the
   decision, correct it and send it again without leaving the item.
5. **On the sheet, after the decision is written:** what was looked at (item text / diff /
   trajectory / drawing / other, named), whether the item was picked again, whether a decision
   was refused, and confidence (sure / fairly sure / unsure).
6. **Next item.** A break after slot 7. A stop at 3 h whatever is left. Items not reached are
   reported as not reached; because the order is fixed, the cut is always the tail.

A decision taken in the app cannot be undone there. After the last item, and not before, the
orchestrator shows the delegated decisions beside the owner's, and the owner codes each pair
(section 6).

## 6. What is recorded

| Field | Where it comes from |
|---|---|
| Decision: verb, note | the copy's `queue_decisions.jsonl` line, written by the app |
| `shown_at`, `ts`, `review_time`, `decomposition_defect` | the same line; `physgate queue list --run-dir <copy>` prints `review_time` per decision |
| Time of first opening and of the decision | the screen recording, read afterwards by the orchestrator |
| Remembered, what was looked at, picked again, a decision refused, confidence | the owner's sheet, filled outside the timed window |
| Delegated decision (verb and note) | the original run's `queue_decisions.jsonl` (section 2's answer key), read after the session |
| Agreement, by verb | the same verb as the delegated decision: same / different; "not applicable" for the drawing item |
| Agreement, by reason | coded by the owner after unblinding: same / same verb, other reason / different |

## 7. Measures and bars, fixed now

- **Primary: the median review time** over every item decided, against ARCH-130's 60 s.
  - The time is the app's `review_time`.
  - Where the item was picked again, a decision was refused, or `shown_at` is missing, the time
    is the recording's first opening to the decision line's `ts`, and the item is flagged. (A
    refusal may re-render the item and restart the app's clock; the dry run records whether it
    does.)
  - Reported with n, the range, and the count over 60 s. That count is ARCH-130's "logged as
    too coarse", listed item by item. It uses the same time per item as the median (the app's,
    or the recording's for a flagged item); the app's own `decomposition_defect` marks are
    reported beside it, and any item where the two disagree is named. PROPOSED.
  - **Median, for an even n:** the mean of the two middle times. PROPOSED.
  - **Bar:** met if the median is **strictly under 60 s**; not met at 60 s or over. PROPOSED
    (ARCH-130 says "under one minute"; this fixes the boundary).
  - **Minimum n:** the primary is reported as met or not met only if at least **7** of the 13
    items (after any drop) are decided; with fewer, it is reported as "not shown", with the
    times given as they are. PROPOSED (a majority of the set; with the fixed order, a cut by the
    3 h stop removes the tail).
- **Secondary times** (reported, no bar):
  - the median by kind: sign-off / blocked or unfinished review / exhausted budget / drawing;
  - the median with the two repeat sign-offs (control r2 and r3) left out, since they bind the
    values r1 binds;
  - the median of the recording's first-open-to-decide times, as a check on the app's clock.
- **Agreement** (reported, no bar):
  - k of n by verb over the items with a delegated decision (12, fewer if dropped or not
    reached), with an exact (Clopper-Pearson) 95 % interval;
  - the by-reason coding, as counts;
  - the rejects, the owner's and the delegated, listed apart.
  - **No threshold on agreement.** Each disagreement is listed with both notes.
- **Remembered:** each measure is also given for the items the owner did not remember, beside
  the whole set.

## 8. What it cannot show

- **One engineer, n = 13 at most, four runs of one robot.** No spread across people, no claim
  about other engineers or systems.
- **Not blind in fact.**
  - The owner has seen these runs: `e2e-show1e` was the partner-workshop run, and `e2e-15c` was
    discussed as meeting the brief.
  - The orchestrator reported its decisions to him.
  - The items' own texts carry some outcomes: a sign-off says "merged at attempt N"; the r2 item
    quotes the rejecting note. The chain rule only puts these after the item they report.
  - Once a decision is written, the item shows what the original run did with its own decision,
    read from the copy's event log. That shows the delegated verb right after the owner's
    decision, never before it, and can inform the later items of the same chain.

  The "remembered" field measures this; it does not remove it.
- **The owner wrote the delegation and the rulings the orchestrator decided under.** Agreement
  partly measures how well the orchestrator followed him, not an independent second judge.
- **Not live.** Nothing waits on these decisions, no run acts on them, and he decides a known
  number of items at one sitting. Real review time may be longer, or shorter, under a run's
  pressure.
- **The items are what this harness raised.** Whether an item compresses to one minute is
  ARCH-130's question; the session cannot say what a person would need from an item the harness
  never raised.
- **A counterfactual chain is not played out.** If the owner rejects a review that the
  orchestrator approved, the later sign-off of that merge is still shown as it was.
- **Practice and fatigue.** These go with the fixed order and are not balanced out by
  counterbalancing.

## 9. Deviations

Any departure from sections 2 to 7 is reported in `RESULT.md` with its reason: an item not
reached, a forbidden screen opened, a decision refused, a recording that failed, a copy that
failed its checks. An item dropped by section 2's drop rule is reported with its status, but is
not a deviation. A deviation does not change a
measure or a bar.

## 10. What is published

In this folder, after the session: the four filtered-then-decided `queue_decisions.jsonl` files,
the owner's sheet, the times read from the recording, and `RESULT.md` with section 7's measures,
each disagreement with both notes, and the result labelled as measured under this registration
with its n. The screen recording itself stays private and is never published.

Before anything is committed, each line is checked for a person's name, a local path or an
account id. Such a value (for example the `resolved_by` field, which carries the operator's
name) is replaced by a role label (`owner`, `orchestrator`) or a neutral placeholder, and every
replacement is listed in `RESULT.md`. The digests of the unredacted files are given, so the
private originals can be matched to them.
