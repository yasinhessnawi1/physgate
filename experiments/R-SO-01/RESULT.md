# R-SO-01: result

> Git-tracked and public. `ARCH-nnn` and experiment IDs only.

**Status:** result, written 9.12.2026 for the session of 8.12.2026. Read against `CRITERIA.md` as registered at
`7e396588e7c1231b734a80f1ff6dcec5c64a2807` (frozen 7.12.2026 16:51:09Z, before the first
item was opened). Nothing there is changed. The file as committed still reads "pending" and
"PROPOSED"; the owner froze it as written, at 7e396588 (its commit message says so), before
the session. Every PROPOSED value is read as frozen. **Measured under this registration,
n = 12 items decided of 13.**

**Session.** 8.12.2026, one sitting, the owner deciding in the operator UI served from
`cbf113f83c78522c83ecdf4c6ad1b573fa62e844` with operator name `owner`, on file-system copies
of the four runs. The first decision written was at 18:30:05Z, the last at 20:25:12Z. There was a
break after slot 7 (18:55:40Z to 20:08:47Z). The 3 h stop was not reached, and no item was
dropped: every trajectory of every session item read `holds` at setup, and of every item still
open at each check during the session.

**Inputs, by digest:**

| Run | Answer key: original `queue_decisions.jsonl` (pinned in §2, unchanged) | Copy filtered before the session (setup record) | Copy after the session (published here) |
|---|---|---|---|
| `e2e-15c` | `5d52df47c3640c1002337edc8d91b6418190f7af14d8116f6afb69b6c7c649c8` | `b982a88b32175a4554231d9508ebc4fd476e2c2b969ed5f8f9cbe1f5e0785ecd` | `3b309b6cde6a0554da86f026a7011490aca48e6e732f0ed6528d67317460e506` |
| `e2e-show1e` | `a237eed369b1b5c8675f2f655c603ea45a00da6a5360d8bb80f3ec79ac698f3d` | `3d13c366eb4a148d10f9ba90ca0ff89c09b83efe8bfc0f61dc62ff69dc5a44df` | `a4d423cfbeb4f2638145e0983c4a86cde11a1b49ed94508d169c8e66d74e89bd` |
| `e2e-show1b` | `f764cb07db29163c5c915843ca7ae9c7ac91584365fcae04c86ef18c965f0698` | `33897b45c872b58efa96fab6eb958e08205b59e66ecdf5c7dc94e184a332b195` | `2d888725450d61f556193531b9a5f34987986e3eddaaafc79c91a861d05a0860` |
| `e2e-show1c` | `7ab7bc4ac91b77bec6d89990fad4be0151992b820059b629e6b721ece5f10ad8` | `8ff1a9cd78489de6af55842bca55fa35103ee1ad7b2f7557a4c7c66008a1a1d4` | `fef38924b3aaf5d8da2fb2638a3ccaf6306f1360e11be175e4889d033c6a68fd` |

The originals were re-hashed when this result was written: all four equal the pinned digests.
Each session copy, with its lines carrying `shown_at` removed, hashes to the filtered digest in
the middle column. So the session appended exactly the 12 decision lines and changed nothing
else (8 + 2 in `e2e-15c`, 16 + 8 in `e2e-show1e`, 21 + 1 in `e2e-show1b`, 17 + 1 in
`e2e-show1c`).

Each of §2's checks passed before the session, as the setup record of 7.12.2026 shows: the
12 original digests equal the pinned ones, before and after the reset; each copy's
`queue.jsonl`, `queue_decisions.jsonl` and `events.jsonl` equal its original's; a recursive
comparison of each copy with its original found no difference; the reset removed 3, 7, 1 and
1 lines; each copy's open items are exactly its session items plus the original's open item;
every session item's trajectories read `holds`. The dry run on a throwaway copy passed the
same day (its record: `shown_at` on every line, a refusal does not restart the clock, a
re-pick does, the slot links open the right item, and what the overview shows). One part of
§2 is not on record: it asks that symbolic links be compared as links, and the record shows
only the comparison's result, not how it treated links. It is not claimed as passed.

## Headline

| Measure | Value |
|---|---|
| **Primary: median review time** (§7 flag rule, flags as below) | **162.7 s**, n = 12 |
| Range | 10.3 s to 824.2 s |
| Over 60 s (ARCH-130's "logged as too coarse") | **10 of 12** |
| **Bar (median strictly under 60 s)** | **not met** |
| App's own `review_time`, no flag applied | median 121.8 s; 9 of 12 over 60 s |
| Recording's first opening to decision (§7 secondary) | median 480.0 s, n = 11 |
| Agreement by verb with the delegated decision | **8 of 11** (72.7 %, exact 95 % interval 39.0 % to 94.0 %) |
| Agreement by reason (owner's coding) | same 2, same verb other reason 6, different 3 |

**Verdict, in §7's words: not met.** The median review time, 162.7 s over the 12 items
decided, is at 60 s or over. At least 7 of the 13 items were decided, so the primary is
reported as met or not met, not as "not shown". The median is the mean of the two middle
times, since n is even: (143.5 + 181.9) / 2 = 162.7 s.

**The bar is not met under every reading of the times this result reports.** The median is
121.8 s on the app's clock alone, 162.7 s with the flagged items timed from the recording, and
386.9 s if every early opening the recordings show is counted. Minimum n (7) is met. On this
evidence the items the harness raised did not compress to one minute for this engineer. A
median of about two to three minutes per item is the measured figure.

## 1. The times, item by item

The app's `review_time` is `ts − shown_at` from each decision line. "Recording" is the first
frame showing the item's own view to the decision line's `ts`, read from the owner's screen
recordings (method, clock check and every opening in `recording_times.md`).

| Slot | Item | Kind | Rem | Sheet: Again / Ref | App `review_time` (s) | App `decomposition_defect` | Recording: first on screen (UTC) and how | Recording to `ts` (s) | **Primary time (s)** |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `e2e-15c-firmware-a7cd7e` | blocked review | N | N / N | not decided (skipped) | | | | not decided |
| 2 | `e2e-show1c-firmware-ed7754` | exhausted budget | N | N / N | 187.3 | true | before recording 2 started | not read | **187.3** |
| 3 | `e2e-show1e-mechanical-a85fe2` | blocked review | N | N / N | 293.8 | true | 18:31:47, picked | 293.1 | **293.8** |
| 4 | `e2e-show1e-SIGNOFF-mechanical-a85fe2` | sign-off (sizing) | N (carried) | N / N | 15.2 | absent | 18:36:46, shown by the app after slot 3's decision | 824.2 | **824.2** (flagged) |
| 5 | `e2e-show1e-electrical-62bbb2` | review without a verdict | P | N / N | 102.0 | true | 18:41:03, picked | 102.1 | **102.0** |
| 6 | `e2e-show1e-SIGNOFF-control-2e2013` | sign-off (margin, r1) | N | **Y** / N | 131.7 | true | 18:39:56, during the search | 605.0 | **605.0** (flagged) |
| 7 | `e2e-show1e-SIGNOFF-control-2e2013-r2` | sign-off (r2) | N | N / N | 82.6 | true | 18:39:46, during the search | 953.8 | **82.6** |
| 8 | `e2e-show1b-electrical-62bbb2` | exhausted budget | N | N / N | 181.9 | true | 20:08:47, picked | 182.3 | **181.9** |
| 9 | `e2e-15c-control-c2599c` | blocked review | N | N / N | 261.7 | true | 20:12:51, picked | 260.3 | **261.7** |
| 10 | `e2e-show1e-DRAWING-bracket-ddb056db9ae103d9` | drawing release | Y | N / N | 10.3 | absent | 20:22:20, shown by the app after slot 12's decision | 84.4 | **10.3** |
| 11 | `e2e-15c-SIGNOFF-control-c2599c` | sign-off (margin) | N | N / N | 28.6 | absent | 20:17:12, shown by the app after slot 9's decision | 480.0 | **28.6** |
| 12 | `e2e-show1e-SIGNOFF-control-2e2013-r3` | sign-off (r3) | N | N / N | 111.9 | true | 18:38:35, during the search (before the break) | 6222.8 | **111.9** |
| 13 | `e2e-show1e-electrical-62bbb2-r2` | blocked review | N | N / N | 143.5 | true | 18:47:37, during the search (before the break) | 5564.3 | **143.5** |

**Which items are flagged, and why.** §7 times an item from the recording's first opening
where it was picked again, a decision was refused or `shown_at` is missing. §6 names the
owner's sheet as the source of "picked again" and "refused". The primary flags:

- slot 6: the sheet's Again = Y (in the column's final meaning; see Deviations, D5);
- slot 4: ruled during the session (the owner may have opened it while searching), and the
  recording shows it was open from 18:36:46Z, 13 min 44 s before the decision (deviation D15);
- no refusal: the sheet's Ref column is N on every row, and no refusal shows on screen;
- no missing `shown_at`: every one of the 12 lines carries it.

**The recordings show five more items on screen before the opening the app timed** (slots 7,
10, 11, 12, 13), none marked on the sheet. They are not flagged in the primary, because the
registered source of "picked again" is the sheet and widening it is a ruling, not a reading.
They are reported here in full and as deviations D10 and D15. Counted, they give the
alternative below.
Two of them (12, 13) would then be timed across the 73-minute break, a span that measures
nothing about the item.

| Reading | Flags | n | Median (s) | Range (s) | Over 60 s | Bar |
|---|---|---|---|---|---|---|
| App `review_time` only | none | 12 | 121.8 | 10.3–293.8 | 9 | not met |
| Sheet only | slot 6 | 12 | 127.7 | 10.3–605.0 | 9 | not met |
| **Primary** | sheet (slot 6) + ruled (slot 4) | 12 | **162.7** | 10.3–824.2 | **10** | **not met** |
| Every early opening in the recordings, within its half of the session | + 7, 10, 11 (12 and 13 keep the app's time) | 12 | 224.5 | 84.4–953.8 | 12 | not met |
| Every early opening, literally | + 7, 10, 11, 12, 13 | 12 | 386.9 | 84.4–6222.8 | 12 | not met |

**The count over 60 s, item by item (primary):** slots 2, 3, 4, 5, 6, 7, 8, 9, 12 and 13 are
over 60 s. Slots 10 (10.3 s) and 11 (28.6 s) are under. The app marked `decomposition_defect`
on 9 items (2, 3, 5, 6, 7, 8, 9, 12, 13). **One item disagrees:** slot 4 is over 60 s on the
primary time (824.2 s) and unmarked by the app, whose own time for it (15.2 s) runs from the
last re-render.

Both items under 60 s had already been on screen before the opening the app timed. Slot 11
was read for about 36 s straight after slot 9's decision, then opened again by the run picker
8 minutes later. Slot 10's view was re-stamped when the owner came back from the drawing
(D12). No item was both opened once and decided in under a minute.

## 2. Secondary times (no bar)

Primary times unless stated.

| Measure | n | Median (s) |
|---|---|---|
| Sign-offs (slots 4, 6, 7, 11, 12) | 5 | 111.9 |
| Blocked or unfinished reviews (slots 3, 5, 9, 13) | 4 | 202.6 |
| Exhausted budgets (slots 2, 8) | 2 | 184.6 |
| Drawing release (slot 10) | 1 | 10.3 |
| Without the repeat sign-offs r2 and r3 (slots 7, 12) | 10 | 184.6 |
| Recording's first opening to decision, every item it shows (slot 2 opened before recording 2 began) | 11 | 480.0 |
| The same, on the app's clock (`review_time`), for comparison | 12 | 121.8 |

**As a check on the app's clock:** for the four items opened once and picked for their slot
(3, 5, 8, 9), the recording's time and the app's agree to within 1.4 s (293.1 / 293.8, 102.1 /
102.0, 182.3 / 181.9, 260.3 / 261.7). The clock itself is sound. The large gap in the recording
median comes entirely from the items that were on screen earlier than the opening the app
timed. The app restamps `shown_at` on each render, so its `review_time` measures only from
the last one.

## 3. Remembered

The owner answered "remember how it was decided?" before each item: N on 10 items, P on slot 5,
Y on slot 10. Slot 4's N was carried from a swapped row, not answered fresh (D6).

| Measure | Whole set | Items not remembered (Rem = N) |
|---|---|---|
| n | 12 | 10 (slots 2, 3, 4, 6, 7, 8, 9, 11, 12, 13) |
| Primary median | 162.7 s | 184.6 s |
| Range | 10.3 s to 824.2 s | 28.6 s to 824.2 s |
| Over 60 s | 10 | 9 |
| Bar (strictly under 60 s) | not met | not met |
| App `review_time` median | 121.8 s | 137.6 s |
| Sign-offs (slots 4, 6, 7, 11, 12) | 111.9 s, n = 5 | 111.9 s, n = 5 |
| Blocked or unfinished reviews | 202.6 s, n = 4 | 261.7 s, n = 3 (slot 5 is P) |
| Exhausted budgets (slots 2, 8) | 184.6 s, n = 2 | 184.6 s, n = 2 |
| Drawing release (slot 10) | 10.3 s, n = 1 | none (slot 10 is Y) |
| Without the repeat sign-offs r2 and r3 | 184.6 s, n = 10 | 224.5 s, n = 8 |
| Recording's first opening to decision | 480.0 s, n = 11 | 605.0 s, n = 9 (slot 2 not on a recording) |
| Agreement by verb | 8 of 11 | 7 of 10 (exact 95 %: 34.8 % to 93.3 %) |
| By reason: same / same verb, other reason / different | 2 / 6 / 3 | 1 / 6 / 3 |

## 4. Agreement with the delegated decisions

The answer key (each original's `queue_decisions.jsonl`, digests above) was read after the
last item. Slot 10 (drawing release) has no delegated decision on record and is "not
applicable"; slot 1 was not decided.

| Slot | Owner | Delegated | By verb | By reason (owner's coding) | Knowing the consequence (exploratory, **not pre-registered**) |
|---|---|---|---|---|---|
| 2 | reject | reject | same | same verb, other reason | same |
| 3 | approve | approve | same | same | same |
| 4 | approve | approve | same | same verb, other reason | other |
| 5 | reject | reject | same | same | same |
| 6 | approve | approve | same | same verb, other reason | other |
| 7 | approve | approve | same | same verb, other reason | other |
| 8 | **reject** | approve | **different** | different | other |
| 9 | **reject** | approve | **different** | different | other |
| 10 | approve | none on record | not applicable | | |
| 11 | approve | approve | same | same verb, other reason | other |
| 12 | approve | approve | same | same verb, other reason | other |
| 13 | **reject** | approve | **different** | different | other |

- **By verb: 8 of 11 same** (72.7 %, exact Clopper-Pearson 95 % interval 39.0 % to 94.0 %).
  There is no threshold.
- **By reason:** same 2 (slots 3, 5); same verb, other reason 6 (2, 4, 6, 7, 11, 12);
  different 3 (8, 9, 13). The orchestrator drafted the coding, and the owner confirmed it
  unchanged (D8).
- **Rejects, listed apart.** The owner rejected 5 items: slots 2, 5, 8, 9 and 13. The delegated
  decisions rejected 2: slots 2 and 5. Every disagreement is an owner's reject of a delegated
  approve.
- **Exploratory, not pre-registered:** after unblinding, the owner was asked, item by item,
  whether he would decide otherwise knowing what each verb does. Same on 3 (slots 2, 3, 5),
  other on 8. The reading of his answers as this column is the orchestrator's, put to him for
  confirmation. His statement before coding, verbatim: "i just figured i was considring approve
  and reject as 1 and 0 , i dodint consider the approve merge and the reject more attempt ,
  only mybee in the sighnoff values". See D9.

### The three disagreements, both notes verbatim

**Slot 8, `e2e-show1b-electrical-62bbb2`** (exhausted budget; approve merges attempt 3, reject
ends the subtask).

- Owner, **reject**: "rejected , antipatern !"
- Delegated, **approve**: "A person's decision for this run, with the defect kept on record:
  attempt 3 is accepted as it stands. The review's finding stands and is not overruled: the
  README credits the Balboa +5V rail with 2 A, where the board's documented,
  multiplexer-limited figure is about 1.9 A (ES-8, ES-3, EP-3), so acceptance criterion 6's
  budget is recorded as unmet in its wording. The load it carries (the sensor's 40 mA) is far
  below either figure, so no part of the circuit is over its rating. ES-9 could not be judged
  because the specification gave no regulator efficiency. Both are open findings for this run,
  to be corrected in the design's next revision; rejecting would end the subtask with no
  electrical module at all."

**Slot 9, `e2e-15c-control-c2599c`** (blocked review; approve merges attempt 3, reject orders
the one fix).

- Owner, **reject**: "requirment defect , this is on teh system not the implmenter"
- Delegated, **approve**: "The body's pitch inertia is not a quantity the brief gives. Its
  stated bounds (0 to 9.64e-4 kg·m², a point mass to the body's outline) are geometric limits,
  not a tolerance with a basis, and no design meets every criterion at both. Criteria 9 and 10
  are judged at the nominal plant and at the ends that have a basis (brief 8's ±10 % fall
  ratio, the rotor and wheel inertia bounds), where they are met: peak tilt 0.1614 rad, back
  inside 0.0175 rad within 1.20 s, steady speed 1.2000 m/s at a duty of 0.79. The body's pitch
  inertia stays to be measured on the robot before a build (the swing test in the record); the
  design holds from 1.41e-4 to 6.16e-4 kg·m², and a measurement outside that reopens the design
  and the command limit. Nothing in the brief is relaxed. Left open, not shown by control: the
  largest motor current in its cruise and push runs against the driver's 1.8 A (sizing's open
  point on the reversal current)."

**Slot 13, `e2e-show1e-electrical-62bbb2-r2`** (blocked review; approve merges attempt 4,
reject orders the one fix).

- Owner, **reject**: "recorded as a blocking specification defect "
- Delegated, **approve**: "A person's decision for this run: the review of attempt 4 found no
  rejecting finding (it also judged attempt 3's two refused reads as the hook working, not a
  weakened check) and was blocked only on ES-7's second closure, the coincident peak draw
  against the rail's peak rating, because the sensor maker's datasheet states only a 40 mA
  maximum average and no peak. That half of ES-7 is open and unjudged for this run, not passed.
  Also recorded open: which maker's three-pin connector is fitted on the sensor (the brief
  names J.S.T. S3B-PH; the maker's drawing names a JCTC part); the schematic keeps the brief's
  part as criterion 9 asks."

In slots 9 and 13 both parties name the same cause: an input the specification lacks. They
differ on the verb. The owner rejected to record a specification defect against the system.
The delegated decision approved the attempt and recorded the check as open and unjudged.

### The owner's other notes, verbatim

| Slot | Verb | Note |
|---|---|---|
| 2 | reject | "rejected since there is values were named that wasnt seald" |
| 3 | approve | "the chassis number was not given , the implmneter flagged that on its ownand review didnt find any other finding so this is actually a good work and accpeted for that" |
| 4 | approve | "approved without undertsnading " |
| 5 | reject | "limit should have been higher for such task so this is system error for rejection ." |
| 6 | approve | "approved without understanding " |
| 7 | approve | "approved " |
| 10 | approve | "looks correct" |
| 11 | approve | "approved " |
| 12 | approve | "approved , no understanding !" |

Three of the five sign-off approvals say, in the owner's words, that he signed values he did not
understand (slots 4, 6, 12). The other two read "approved " (slots 7, 11). His sheet confidence
was U (unsure) on four of the five sign-offs (slots 4, 6, 7, 11) and F (fairly sure) on slot 12.

## 5. Deviations (§9)

None changes a measure or a bar. Each was ruled or found as stated.

- **D1. The token loss; slot 1's attempt recorded nothing.** The operator page lost its action
  token before the session (the tab was lost and the page reopened). The first attempt at slot 1
  (recording 1, 18:07Z to 18:14Z) ran in a page that showed read-only from its first frame. The
  client goes read-only when the navigation is a reload and no token is held, so nothing could
  be decided. Item 1 stayed open (a check right after showed no `review_time` anywhere). A
  fresh operator page was opened, and the owner moved between items inside the app from then
  on, not by the address bar.
- **D2. Slot 1 not decided (skipped).** The owner saw slot 1 in full during the failed attempt,
  so a timed decision afterwards would be a second viewing and bias the time down. On his offer
  it was ruled skipped: not decided, outside the median and the agreement, n counted over the
  12 items decided. The literal flag route (timing from the earlier recording across the gap)
  was ruled to measure nothing. Sheet row 1 is the owner's entry from that attempt, first
  N|TDR|Y|Y|S|-, rewritten N|TDR|N|N|S|- with D5. The published sheet adds a note that slot 1
  was skipped.
- **D3. Slot 4 out of order, and the row swap.** The first half was decided in the order 2, 3,
  5, 6, 4, 7, not 2 to 7. Searching for slot 4, the owner took slot 3's already-decided item
  for slot 4. He wrote slot 3's after-values in row 4 (N|TR|Y|N|S|-) and "couldnt be found" in
  row 3 (recording 2, *t* ≈ 920–980 s, while the run's Resolved list was on screen). The rows
  were put right just after slot 4's decision, at *t* ≈ 1380–1440 s (between two listed rows
  of `recording_times.md`: slot 4 decided, then the columns explained) (row 3 N|TR|Y|N|S|-; row 4 N|TRD|Y|N|U|-, so Looked TR → TRD and Conf S → U),
  then rewritten again in D5.
- **D4. Second half out of order.** By the decision lines the second half ran 8, 9, 13, 12,
  10, 11, not 8 to 13. Each chain of §4 still kept its order: 15c's control review (9) before
  its sign-off (11); show1e's electrical (5) before its r2 (13); the control sign-offs r1 (6),
  r2 (7), r3 (12). This one was not ruled during the session and is found here from the
  decision lines and recording 3.
- **D5. The sheet's Again and Ref columns were first filled with another meaning.** They were
  rewritten during the session after the columns were explained (recording 2, *t* ≈ 1533 to
  1600 s, between slots 4 and 7). Rem values were never changed. First values, read from
  recording 2, beside the final ones:

  | Row | First (as read from recording 2) | Final |
  |---|---|---|
  | 1 | N\|TDR\|Y\|Y\|S\|- | N\|TDR\|N\|N\|S\|- |
  | 2 | N\|TR\|N\|Y\|F\|- | N\|TR\|N\|N\|F\|- |
  | 3 | (in row 4 first, see D3) N\|TR\|Y\|N\|S\|- | N\|TR\|N\|N\|S\|- |
  | 4 | N\|TRD\|Y\|N\|U\|- (after the swap) | N\|TRD\|N\|N\|U\|- |
  | 5 | P\|TR\|Y\|Y\|S\|- | P\|TR\|N\|N\|S\|- |
  | 6 | N\|TRD\|Y (partial; then N\|TRD\|N\|N during the rewrite) | N\|TRD\|Y\|N\|U\|-, written after the explanation |
  | 7 | N\|T\|N\|N\|U\|- (written after the explanation) | unchanged |

  So slot 6's Again = Y, the primary's one sheet flag, is in the column's final meaning.
- **D6. Slot 4's Rem was carried** from the swapped row, not answered fresh before the item.
- **D7. Row 11 filled after the session.** Slot 11 was decided in the app but its row was empty
  at the end. The owner filled it afterwards, outside the timed window, from memory:
  N|TR|N|N|U|-. The orchestrator's reading of recording 3 gave Looked = T: the trajectory panel
  was not seen opened in the frames read. Both are reported; the sheet's value stands as given.
- **D8. The by-reason coding was drafted by the orchestrator** (a party to every pair) and
  confirmed unchanged by the owner, who pasted the table back. §6 has the owner code each pair.
- **D9. The verbs were read as verdicts, not actions.** The owner stated after the session that
  he read approve and reject as 1 and 0 on the work, not as what each does. Each item's page
  states the consequence: approve merges the attempt; reject orders one more attempt, ends the
  subtask, or orders a sign-off's one fix. Decisions stay final; a redo would be a second
  viewing. The time measure is unaffected. The agreement measures are coded as registered,
  with this caveat beside them and the exploratory column above. As a finding in its own right
  (exploratory, not pre-registered): the page stated each verb's consequence, and the engineer
  still decided on the work, not on the action.
- **D10. Items open before the opening the app timed, not on the sheet** (found in the
  recordings). Between slots 3 and 5, searching for slot 4, the owner opened slot 4 (from
  18:36:46Z), slot 12 (18:38:35Z), slot 7 (18:39:46Z) and slot 6 (18:39:56Z), reading findings
  and technical details. In that search an approve dialog was opened on slot 4 with an empty
  note and closed unsent, so nothing was written and nothing refused. He opened slot 13 for
  about 10 s at 18:47:37Z while looking for slot 6. The sheet's Again is N for 4, 7, 12 and 13
  (Y for 6). Slot 4 is flagged in the primary by ruling, slot 6 by the sheet. Slots 7, 12 and
  13 are not flagged and are reported in section 1's alternative readings.
- **D11. The app shows the next item after a decision.** After each decision the queue showed
  the run's next waiting item, unasked. That is how slot 4 came on screen after slot 3, slot 11
  after slot 9, and slot 10 after slot 12. It is also how the item outside the session came up
  after slot 8 (D13). The owner read slots 4 and 11 then (findings expanded). The app's
  `shown_at` was later re-stamped when he picked them for their slots. The dry run's record
  does not mention this behaviour.
- **D12. Slot 10 picked again through the drawing.** The owner followed "Look at the drawing"
  to the Drawings screen and back (20:23:15Z to 20:23:33Z). The session instructions count that
  as picking again ("tick it on the sheet"); the sheet says Again = N and Looked = TD. The
  app's 10.3 s runs from the return; the item was first on screen at 20:22:20Z (84.4 s before
  the decision). Not flagged in the primary, as D10.
- **D13. The item outside the session was opened.**
  `e2e-show1b-DRAWING-sensor_bracket-9ac991e1d9267c04` was shown after slot 8's decision and read
  for about 40 s (20:11:53Z to 20:12:33Z), then left. It was not decided: show1b's copy holds
  exactly 21 + 1 lines.
- **D14. Slot 2 was opened before its recording began.** `shown_at` is 18:26:58Z; recording 2
  starts at 18:27:30Z with the item already on screen. Its first opening cannot be read from a
  recording, so slot 2 is outside the recording median (n = 11) and keeps the app's time. Nothing
  in the sheet or the app line flags it.
- **D15. Slot 4 flagged by a ruling during the session, not by the sheet.** §6 names the sheet
  as the source of "picked again", and the sheet's Again for slot 4 is N. During the session
  it was ruled that slot 4 may have been opened while the owner searched for it, and that, if
  the recording showed so, it is timed from the recording's first opening under §7's flag rule.
  The reason: the app's 15.2 s runs from the last re-render, after he had read the item at
  length (D10). The recording shows it, so slot 4 is flagged (824.2 s). No ruling was made for
  slots 7, 10, 11, 12 and 13, and their sheet rows say Again = N, so they keep the app's time
  in the primary. Widening the flag to them would be a further ruling made after the times were
  seen; they are reported in section 1's alternative readings instead. The sheet-only reading
  (slot 6 alone) gives a median of 127.7 s, also not met.

**No forbidden screen** (Home or overview, run timeline, design files, the original runs) was
opened in recordings 2 and 3. The side menu was open once (20:24:30Z to 20:24:46Z) with Home
hovered, and Queue was clicked. The run's Resolved list and the Drawings screen are allowed.
**No decision was refused**: none on screen, and Ref = N on every final row.

**Disclosed limits, not deviations.** After each decision the item shows "What the run did"
(the original run's handling, the delegated verb) and "Time to decide", for example "4 min
54 s … Over one minute: the record marks the item a decomposition defect". So the owner saw his
own app time, and the delegated outcome, after each item. The registration (§8) names the
first; the second is the same panel. The orchestrator did not tell him times during the session.

## 6. What this does and does not show

Within §8's limits (one engineer, 12 items from four runs of one robot, not blind in fact, not
live, fixed order):

- On the items this harness raised, one engineer's median review time was well over ARCH-130's
  one minute on every reading: 121.8 s on the app's clock, 162.7 s as registered. Ten of 12
  items took over a minute. Under ARCH-130 each of those is a sign the decomposition is too
  coarse; that is the registered reading, and this result does not argue it away.
- The app's clock agrees with the recording when an item is opened once. It under-reads when an
  item is seen, left and re-opened, which happened on 7 of the 12 items here, mostly while the
  owner searched among look-alike entries (three sign-offs listed identically as
  "A STANDING SIGN-OFF, Subtask 4").
- The owner agreed with the delegated verb on 8 of 11 items. All three differences are his
  rejects of delegated approves, and two of them name the same cause as the delegated note. By
  his own statement he read the verbs as verdicts, not actions, so the verb agreement is a weak
  measure of whether he would have taken the same action.
- On the sign-offs, the owner approved the bound values while writing that he did not
  understand them. The time to sign is therefore not the time to check the values.

## 7. Files and replacements (§10)

Published in this folder:

| File | What it is | sha256 |
|---|---|---|
| `decisions/e2e-15c/queue_decisions.jsonl` | copy after the session (filtered, then decided) | `3b309b6cde6a0554da86f026a7011490aca48e6e732f0ed6528d67317460e506` |
| `decisions/e2e-show1e/queue_decisions.jsonl` | the same | `a4d423cfbeb4f2638145e0983c4a86cde11a1b49ed94508d169c8e66d74e89bd` |
| `decisions/e2e-show1b/queue_decisions.jsonl` | the same | `2d888725450d61f556193531b9a5f34987986e3eddaaafc79c91a861d05a0860` |
| `decisions/e2e-show1c/queue_decisions.jsonl` | the same | `fef38924b3aaf5d8da2fb2638a3ccaf6306f1360e11be175e4889d033c6a68fd` |
| `SHEET.md` | the owner's sheet, final values, one replacement and one added note (see below) | see below |
| `recording_times.md` | the times read from the three recordings, method, clock check, every opening | |

**Role-label check.** Every line of the four decision files was checked for a person's name, a
local path, a host name or an account id, field by field. Fields present: `item_id`, `ts`,
`kind`, `decision`, `resolved_by`, `verb`, `note`, `position`, `parts`, `shown_sha256`,
`shown_at`, `decomposition_defect`. `resolved_by` already carries role labels only: `owner` on
the 12 session lines (the UI was served with operator name `owner`), and `orchestrator
(delegated by the owner 20.11.2026, renewed 21.11)` or `orchestrator (owner delegation
20.11.2026, renewed 21.11, 24.11)` on the kept lines. Nothing else matched. **No value was
replaced**, so the published decision files are byte for byte the private copies, and their
digests above are the digests of the unredacted files. The sheet holds no name, path, host or
account id. It has two changes, both in the sheet's printed text, none in the owner's
entries:

- **One replacement:** the instruction line named the private setup script by its file name;
  it now reads "the setup script".
- **One added note:** slot 1 was skipped.

The private sheet's sha256 is
`b5c47afa426ce210af610105b8af40dba5df9d31f35904d344b82a04219ebe28`.

The three screen recordings stay private and are not published.
