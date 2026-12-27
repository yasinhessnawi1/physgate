# `physgate.state` — the design-state graph and the task ledger

This package owns the durable record of what has been designed. It is the
promotion of the store that won the pre-registered comparison in
`experiments/R-OP-01/` and was re-measured in `experiments/R-OP-02/`: one JSON
file per graph node, an append-only journal beside them, and the guards that
decide what may be written.

Read `experiments/R-OP-01/RESULT.md` before changing anything here. The numbers
in it describe this design, and they are the reason the alternative was not
adopted.

## What it owns

| | |
|---|---|
| `store.py` | The store itself: JSON per node over an append-only journal, the three guards, recovery at open, and the staleness detector. Also pure readers for code that must not open a store: `node_file_body`; `journal_records_after`, which reads the journal's newest records read-only, held to recovery's rules; `read_graph_journal`, `journal_lines_in`, `journal_fingerprint` and `require_fingerprint`, with which one read of the journal's bytes gives its records and is held to a sha256 taken up to an earlier revision; and over it `journal_diff` (the store's change list between two revisions, through the same selection `Store.diff` uses), `graph_at` (each node as it stood at a revision) and `node_history` (every record of one node) |
| `divergence.py` | The check that names a node changed during a step by a role that does not own it, and, given who owns each cross-cutting duty, a change that breaks one (a cross node by another role, a domain node by the owner of the cross nodes, an interface created in a step or a node turned into one, a node by the owner of completion). It reads no role register: the caller always passes the owners, or `OWNERSHIP_ONLY` to check ownership alone |
| `protocol.py` | The store interface, exactly as the comparison froze it: eight methods, and the closed set of rejection reasons the correctness score is counted in |
| `schema.py` | The node shape, the quantity, and the identifier rule. Every quantity carries a value, a unit, a source and the role that wrote it |
| `exceptions.py` | The domain exceptions. All of them carry a context mapping |
| `task_ledger.py` | One append-only line per dispatched subtask |
| `held_file.py` | What one writer of an append-only record has written to the file it holds (its identity, the size it found, the size it made it and a digest of its own bytes), and the check before every write that the path still names that file at that size: a record replaced or written beneath its writer is written no more |
| `write_account.py` | The run's write account: before every append to a held record, its writer names the record's file, the offset, the length and the digest of what it is about to write, and syncs that first; it also names each role session whose end its run settled before any git call on its attempt. A resume takes as an orchestrator's only the bytes the account names. The same-user limit is named there |

### One of them reads differently from the others

**The task ledger answers from a process-lifetime view, and that is a decision
rather than an oversight.** It holds every parsed line from its open and answers
from that list; it does not re-read the file and it has no staleness detector.
The ledger has one writer by architecture — the orchestrator — so there is no
second writer to disagree with, and a reader that wants current state opens its
own handle.

The graph store is the opposite and deliberately so: it re-reads its files, and
it refuses to answer when the journal has moved underneath it, because there a
second writer corrupts the record silently. The two files are not held to the
same rule because they do not have the same risk.

## The two append-only files, which are not the same file

They are easy to confuse and the confusion is expensive, so they have different
names.

**The journal** (`journal.jsonl`) belongs to the graph. It is the authority: a
mutation is durable once its journal line is synced, and the per-node JSON files
are a materialisation that recovery rebuilds from it. That ordering is what makes
a kill between the two harmless.

**The task ledger** (`ledger.jsonl`) belongs to the orchestrator. One line per
dispatched subtask. It knows nothing about nodes.

Both are append-only. Neither ever rewrites a line.

## A handle is a view as of open

**A store handle rebuilds its indexes when it opens and not afterwards.** One
process holds the store at a time. This is not a caution, it is a property the
code enforces: if the journal moves underneath a handle, that handle refuses to
answer rather than answering inconsistently.

The reason is worth knowing, because the failure it prevents is silent. A handle
whose indexes predate another writer's work answers some reads from the current
files and others from the stale indexes — measured, the change list said two
changes while the head revision said one — and, worse, it mints a revision number
the other writer has already used. Two handles opened on one directory both mint
revision one; the journal then holds two lines at that revision, a fresh open
reports the lower head, and one of the two nodes **never appears in any change
list again**. A node that never appears in a change list can never be named by
the divergence check, which is the whole mechanism for catching a role writing a
node it does not own.

So the handle refuses. There is no refresh method, deliberately: a refresh would
make the inconsistent window smaller rather than closing it, and it would not
help the write case at all, because two handles that both refresh still race. If
the orchestrator ever needs concurrent handles, that is a decision taken here,
not a convenience added at the call site.

## What it deliberately does not own

- **Committing anything to git.** The store writes files; the orchestrator
  commits them. The comparison declared this out of scope and it stays there.
- **Concurrency across worktrees.** Single writer, serialised by the
  orchestrator. See above for what the store does instead of pretending
  otherwise. Locking is a decision for the day a measurement shows contention.
- **Search over the graph.** The architecture does not ask for it, and the
  comparison is the record of why the store that offered it was not adopted.
- **Enforcing the guards before a write is attempted.** The store refuses a
  write and says why. Making that refusal reach an agent *before* it writes is
  the hook layer's job. Two of the exceptions here — the cross-role one and the
  interface one — exist for that layer and are raised by nothing in this package,
  because the store returns those refusals as reasons instead.
- **Reading the task ledger off disk.** Only the graph store does that. The
  ledger answers from a view taken at open, which is a decision and is explained
  in its own section above.
- **The propagation check.** Traversal of the `constrains` edges ships here; the
  check that fails when a constrained node was not rewritten belongs to the
  physics gate.
- **Anything to do with units beyond their presence.** That a quantity *has* a
  unit is checked here. That the units *balance* is the physics gate.
