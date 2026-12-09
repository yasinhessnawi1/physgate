# R-SO-01: times read from the screen recordings

> Git-tracked and public. The recordings themselves stay private and are not published.

**Recordings.** Three screen recordings by the owner, of the operator page beside the sheet,
kept private:

| Recording | What it holds | Start (UTC, the file's `creation_time`) | Length |
|---|---|---|---|
| 1 | the failed attempt on slot 1 (page without its action token) | 2026-12-08 18:07:01 | 429.6 s |
| 2 | slots 2 to 7 | 2026-12-08 18:27:30 | 1728.0 s |
| 3 | slots 8 to 13 | 2026-12-08 20:08:32 | 1053.1 s |

**Method.** The browser half of each frame was extracted at one frame per second (frame *k*
shows the screen at *t* = *k* − 1 s after the recording's start) and read twice: by text
recognition over every frame (to find each item's header, its raised time, its id under
"Technical details", decision dialogs, the RESOLVED panel and any refusal), then by eye on
one-second contact sheets at every transition used below. An item is identified on screen by
its kind and raised time in the item header (for example "A STANDING SIGN-OFF 3 Dec, 02:27"
is slot 4), and where shown by its id under "Technical details" or in the decision dialog. The
queue list alone does not identify an item (the three control sign-offs all read
"A STANDING SIGN-OFF, Subtask 4"). Text recognition covered all of recording 2 and recording 3
up to *t* ≈ 780 s. Recording 3 from *t* = 822 s to slot 11's decision (*t* = 1000 s) was read
by eye on contact sheets at 1 to 4 s steps.

UTC = recording start + *t*. The start is stamped to the whole second and frames are one
second apart, so a reading is good to about ±2 s. **Clock check:** the RESOLVED panel appears
at *t* = 551 for slot 3 (decision line `ts` at *t* = 550.1) and at *t* = 826 for slot 12
(`ts` at *t* = 825.8); for the items opened once, the first frame showing the item is within
2 s of the app's `shown_at` (slots 3, 5, 8, 9).

## First opening and decision, per item

"First on screen" is the first frame in which the item's own view is the one shown. "How" says
how it got there: picked by the owner for its slot; shown by the app after the previous
decision (after a decision the queue shows the run's next waiting item); or opened while the
owner was searching for slot 4 between slots 3 and 5.

| Slot | Item | App `shown_at` (UTC) | First on screen: recording, *t* (s), UTC | How | Decision `ts` (UTC) | First on screen to `ts` (s) | App `review_time` (s) |
|---|---|---|---|---|---|---|---|
| 2 | `e2e-show1c-firmware-ed7754` | 18:26:58.2 | not on a recording (already shown at *t* = 0 of recording 2, which starts 31.8 s after `shown_at`) | picked | 18:30:05.5 | not read | 187.3 |
| 3 | `e2e-show1e-mechanical-a85fe2` | 18:31:46.3 | 2, 257, 18:31:47 | picked | 18:36:40.1 | 293.1 | 293.8 |
| 4 | `e2e-show1e-SIGNOFF-mechanical-a85fe2` | 18:50:15.0 | 2, 556, 18:36:46 | shown by the app after slot 3's decision | 18:50:30.2 | 824.2 | 15.2 |
| 5 | `e2e-show1e-electrical-62bbb2` | 18:41:03.1 | 2, 813, 18:41:03 | picked | 18:42:45.1 | 102.1 | 102.0 |
| 6 | `e2e-show1e-SIGNOFF-control-2e2013` | 18:47:49.3 | 2, 746, 18:39:56 | during the search | 18:50:01.0 | 605.0 | 131.7 |
| 7 | `e2e-show1e-SIGNOFF-control-2e2013-r2` | 18:54:17.2 | 2, 736, 18:39:46 | during the search | 18:55:39.8 | 953.8 | 82.6 |
| 8 | `e2e-show1b-electrical-62bbb2` | 20:08:47.3 | 3, 15, 20:08:47 | picked | 20:11:49.3 | 182.3 | 181.9 |
| 9 | `e2e-15c-control-c2599c` | 20:12:49.6 | 3, 259, 20:12:51 | picked (run chosen in the run picker; the queue shows its first waiting item) | 20:17:11.3 | 260.3 | 261.7 |
| 10 | `e2e-show1e-DRAWING-bracket-ddb056db9ae103d9` | 20:23:34.1 | 3, 828, 20:22:20 | shown by the app after slot 12's decision | 20:23:44.4 | 84.4 | 10.3 |
| 11 | `e2e-15c-SIGNOFF-control-c2599c` | 20:24:43.4 | 3, 520, 20:17:12 | shown by the app after slot 9's decision | 20:25:12.0 | 480.0 | 28.6 |
| 12 | `e2e-show1e-SIGNOFF-control-2e2013-r3` | 20:20:25.9 | 2, 665, 18:38:35 | during the search (first half) | 20:22:17.8 | 6222.8 (spans the break) | 111.9 |
| 13 | `e2e-show1e-electrical-62bbb2-r2` | 20:17:57.8 | 2, 1207, 18:47:37 | during the search for slot 6 (first half) | 20:20:21.3 | 5564.3 (spans the break) | 143.5 |

## Every opening read, in order

Recording 2 (slots 2 to 7):

| *t* (s) | UTC | On screen |
|---|---|---|
| 0–155 | 18:27:30–18:30:05 | slot 2; reject dialog *t* ≈ 122–153; RESOLVED read from *t* ≈ 158 |
| 257–551 | 18:31:47–18:36:41 | slot 3; RESOLVED at *t* = 551 |
| 556–664 | 18:36:46–18:38:34 | slot 4, shown by the app after slot 3's decision; finding expanded and read; an approve dialog opened at *t* ≈ 625–628 with an empty note and closed without sending (nothing written) |
| 665–716 | 18:38:35–18:39:26 | slot 12 (r3), its technical details opened |
| 717–735 | 18:39:27–18:39:45 | slot 4 |
| 736–745 | 18:39:46–18:39:55 | slot 7 (r2), its finding expanded and technical details opened |
| 746–764 | 18:39:56–18:40:14 | slot 6 (r1), its finding expanded |
| 765–810 | 18:40:15–18:41:00 | slot 4, technical details opened |
| 811–918 | 18:41:01–18:42:48 | the switch to slot 5; slot 5's own view from *t* = 813 (read at the transition, as in the table above); RESOLVED from *t* ≈ 916 |
| 919–977 | 18:42:49–18:43:47 | the run's Resolved list (parts) |
| 988–1200 | 18:43:58–18:47:30 | slot 4, read at length (finding, evidence, bound values) |
| 1207–1216 | 18:47:37–18:47:46 | slot 13 (electrical r2), its diff and technical details |
| 1219–1351 | 18:47:49–18:50:01 | slot 6, decided |
| 1364–1380 | 18:50:14–18:50:30 | slot 4, decided |
| ≈1440–1600 | 18:51:30–18:54:10 | between items: the sheet's columns explained; sheet rows 1 to 6 rewritten (see `RESULT.md`) |
| 1606–1690 | 18:54:16–18:55:40 | slot 7, decided |

Recording 3 (slots 8 to 13):

| *t* (s) | UTC | On screen |
|---|---|---|
| 0–14 | 20:08:32–20:08:46 | show1e's queue, slot 7's item already decided before the break still in view (3 waiting) |
| 15–197 | 20:08:47–20:11:49 | slot 8, decided |
| 201–241 | 20:11:53–20:12:33 | `e2e-show1b-DRAWING-sensor_bracket-9ac991e1d9267c04` (not a session item), shown by the app after slot 8's decision; read, not decided |
| 252–258 | 20:12:44–20:12:50 | run picker: run `e2e-15c` chosen |
| 259–519 | 20:12:51–20:17:11 | slot 9, decided |
| 520–556 | 20:17:12–20:17:48 | slot 11, shown by the app after slot 9's decision; finding expanded and read |
| 556–566 | 20:17:48–20:17:58 | run picker: run `e2e-show1e` chosen |
| 566–709 | 20:17:58–20:20:21 | slot 13, decided |
| 714–826 | 20:20:26–20:22:18 | slot 12, decided; RESOLVED at *t* = 826 |
| 828–880 | 20:22:20–20:23:12 | slot 10, shown by the app after slot 12's decision |
| 883–898 | 20:23:15–20:23:30 | the Drawings screen, by the item's "Look at the drawing" link |
| 901–912 | 20:23:33–20:23:44 | slot 10 again (re-stamped `shown_at` 20:23:34.1), decided |
| 914–956 | 20:23:46–20:24:28 | the run's Resolved list |
| 958–974 | 20:24:30–20:24:46 | run picker and side menu: run `e2e-15c` chosen, Queue clicked (Home hovered, not opened) |
| 975–1000 | 20:24:47–20:25:12 | slot 11, decided |

No refusal ("The decision was refused") appears on screen in recordings 2 and 3.
