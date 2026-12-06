# R-GEN-01: how to run it

The criteria are in `CRITERIA.md` (frozen from the commit that adds them). This file says how the
five planning-only runs are reproduced. It changes no criterion.

## Before any run

- **Checkout:** a clean checkout of the harness commit, the commit that adds `CRITERIA.md`
  (`git status --porcelain` prints nothing), then `uv sync --frozen`. The `physgate` the venv
  imports must be this checkout's `src/`.
- **Binary:** the Claude Code build `CRITERIA.md` section 1.2 names, given to the harness as
  `PHYSGATE_CLAUDE_BIN`.
- **Parameters:** a parameters file whose sha256 is the one in section 1.2. It is not in the
  repository, because it names places on the run machine; the operator supplies it. Each run gets
  its own copy of it.
- **Places:** a run folder `RUNS` and a review folder `REVIEWS`, both outside every checkout, with
  neither "physgate" nor "reviewer" in their paths. Every run gets fresh places in them.
- **One run at a time,** and no other model job on the account while one runs.

## The runs

Section 1.3 of `CRITERIA.md` holds the exact commands, in their order, and how each target
repository is made. Each call is `physgate decompose` on one brief in `briefs/`, with the seed,
run id, parameters copy, target, run directory, installation and review root it names. No
`physgate run` follows.

Before each call, a launch wrapper kept outside the repository checks every value section 1.3
lists against `CRITERIA.md` (commit, briefs, knowledge pins, binary, parameters, tool environment,
planner prompt, OS layer, fresh places) and starts nothing on a difference. Its logs are among
the records section 1.4 lists.

## Which run counts

Section 1.5 of `CRITERIA.md`: read the run's `decomposition/rounds.jsonl`. A run that is not
counted is made again as the next try (`t2`, `t3`, ...) in fresh places, and the lost try is kept
and reported.

## The result

The records are read against sections 2 to 4 into `RESULT.md`, which cites the harness commit
each run recorded (`harness.commit` in its configuration).
