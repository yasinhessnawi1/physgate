# R-OR-04 evidence

The driver's records, per arm its `<arm>.log` and its `results.json` (committed as
`<arm>_results.json`), copied from the laptop's output folders as `CRITERIA.md` §8b says.

| Folder | Phase | Run commit | Seeds |
|---|---|---|---|
| `registered/` | the registered cycles | `6621990a` | 43 to 52 |
| `shakedown/` | the shakedown that cleared the registered phase | `6621990a` | 991 and 992 |
| `shakedown-7c381020/` | the first shakedown, at the first run commit | `7c381020` | 991 and 992 |

**Redaction (§8b).** Before the commit, `scripts/experiment/r_or_04/redact_evidence.py`
replaced, in every file here, the absolute path of the home directory by `~` and the
machine's host name by `<host>`. No other byte was changed. Each folder's `SHA256SUMS` is
over the redacted files. A second listing over the raw files is kept privately, outside the
repository; the sha256 of each such listing is cited in `../RESULT.md`.

| Folder | Home paths replaced | Host names replaced |
|---|--:|--:|
| `registered/` | 350 | 175 |
| `shakedown/` | 106 | 63 |
| `shakedown-7c381020/` | 90 | 63 |

The run folders themselves (each cycle's run directory, target repository, session streams
and installation, about 6 GB) are kept privately on the laptop and are not committed.
