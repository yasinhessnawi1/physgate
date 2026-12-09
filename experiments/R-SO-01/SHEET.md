# R-SO-01 sheet — fill outside the timed window

Open `operator_url` once; then for each slot paste its address into the **same tab**.
Address = `http://127.0.0.1:8765/#/collaboration/approval-queue?run=0%2F<run>&item=<id>`
(the setup script prints all 13 in full).

Before: **Rem** = remember how it was decided? Y / P / N.
After: **Looked** = T item text, D diff, R trajectory, W drawing, O other (name it); **Again** = picked again y/n; **Ref** = a decision refused y/n; **Conf** = S sure / F fairly sure / U unsure; **Forbidden** = opened Home/overview/timeline/files (name it).

| Slot | Run | Item id | Rem | Looked | Again | Ref | Conf | Forbidden |
|---|---|---|---|---|---|---|---|---|
| 1 | e2e-15c | `e2e-15c-firmware-a7cd7e` | N|TDR|N|N|S|-|
| 2 | e2e-show1c | `e2e-show1c-firmware-ed7754` |N|TR|N|N|F|-|
| 3 | e2e-show1e | `e2e-show1e-mechanical-a85fe2` |N|TR|N|N|S|-|
| 4 | e2e-show1e | `e2e-show1e-SIGNOFF-mechanical-a85fe2` |N|TRD|N|N|U|-|
| 5 | e2e-show1e | `e2e-show1e-electrical-62bbb2` |P|TR|N|N|S|-|
| 6 | e2e-show1e | `e2e-show1e-SIGNOFF-control-2e2013` |N|TRD|Y|N|U|-|
| 7 | e2e-show1e | `e2e-show1e-SIGNOFF-control-2e2013-r2` |N|T|N|N|U|-|
| — | | **break** | | | | | | |
| 8 | e2e-show1b | `e2e-show1b-electrical-62bbb2` |N|TR|N|N|U|-|
| 9 | e2e-15c | `e2e-15c-control-c2599c` |N|TR|N|N|F|-|
| 10 | e2e-show1e | `e2e-show1e-DRAWING-bracket-ddb056db9ae103d9` |Y|TD|N|N|S|-|
| 11 | e2e-15c | `e2e-15c-SIGNOFF-control-c2599c` |N|TR|N|N|U|-|
| 12 | e2e-show1e | `e2e-show1e-SIGNOFF-control-2e2013-r3` |N|TR|N|N|F|-|
| 13 | e2e-show1e | `e2e-show1e-electrical-62bbb2-r2` |N|TR|N|N|F|-|

**Not part of the session — leave it alone:** `e2e-show1b-DRAWING-sensor_bracket-9ac991e1d9267c04`.

Stop at 3 h; unreached slots are "not reached".

**Added when the result was written (not by the owner during the session):** slot 1 was
**skipped**, not decided. Row 1 is the owner's entry from the attempt in a page that had lost its
action token; see `RESULT.md`, section "Deviations".
