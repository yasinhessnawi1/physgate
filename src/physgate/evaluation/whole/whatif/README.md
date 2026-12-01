# `physgate.evaluation.whole.whatif`: a what-if of a finished run's own design

A run's whole-design export states its control law as lines. This package steps that law in
time on the evaluation's frozen plant, once as exported and once with parameters of a closed
list changed, and makes a record that is always labelled a what-if: it is never a result of the
design and never a record of the run, and it is written only where its caller says, never into a
run or into the graph's store.

It lives in the evaluation's package because it runs only on the evaluation's frozen plant, with
the evaluation's own law and plant modules. It shares the what-if package's label, refusal kinds
and place rule (`physgate.whatif`, whose own model runs a recorded simulation again).

- The command: `python -m physgate.evaluation.whole.whatif ANSWER --set NAME=VALUE ... --out DIR`
  (`--plant FILE` takes a copy of a frozen plant's file; any other is refused).
- The operator UI's Simulation screen offers the same what-if for a run whose export lies beside
  it, computed in the server's process.

## Making a run's whole-design export

Nothing makes a run's whole-design export by itself, and the operator UI shows no command. A
person makes it at the terminal, once the run has finished, by calling the exporter
(`export_whole_run` in `physgate.evaluation.whole.export`) from a checkout of this repository:

```sh
uv run python -c '
from pathlib import Path
from physgate.evaluation.whole.export import export_whole_run

run_dir = Path("/path/to/runs/run-name")           # the finished run directory
repository = Path("/path/to/the/run/s/repository")  # the git repository the run merged into
folder = run_dir.parent / f"{run_dir.name}.whole-design"
folder.mkdir()
made = export_whole_run(run_dir, folder / "answer.json", repository=repository)
print(made.status)
'
```

- `run_dir` is the run's own directory. The exporter reads its graph and its event log and
  writes nothing inside it.
- `out` is `answer.json` in a folder beside the run, named after the run with `.whole-design`
  added. The exporter writes the record beside the answer (`answer.json.record.json`). These
  are the two files, in that folder, that the UI reads: nowhere else.
- `repository` is the git repository the run's modules were merged into. The exporter reads the
  control module's law file from the last merge the run's event log records. Without it, no law
  is exported, and the what-if has nothing to step.
- `supplied` (optional) is a mapping from a setting's name to `(value, unit)`, for a setting
  the graph does not hold. The record says it was supplied.

It prints `exported` when both files were written. Any other status (such as `unfinished` or
`law_unverified`) writes neither file, and the status names why. Once both files are there,
the what-if form shows the run's law, or the reason the export is refused, for example when
its law was read at a commit that is not the run's last merge.
