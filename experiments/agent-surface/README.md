# Agent surface measurements

`measure.py` reads Claude Code transcripts and reports how agents use docket: field-name failures in `docket record` batches, decision commands with a stated cost, `--cost none` or none, the new write-time refusals, `--help` lookups, and how often the read hook's injected records are followed by `docket show`.

Run it with `python3 experiments/agent-surface/measure.py [PROJECTS_DIR]`. It takes about five minutes over a large transcript directory. Rerun after each release of the agent surface redesign and add the output below with its date.

## 2026-12-05, before Phase 1

```
docket invocations: 6978; --help: 1098
record batches: 298; field-name failures: 44
decision commands: {'stated': 449, 'missing': 574}
--cost none share of stated costs: 0%
new refusals: {'scope': 0, 'cost': 0, 'headline': 0}
read-hook injections: 2; followed by docket show within 10: 0
```

The `--cost none` share reads 0% for transcripts from before Phase 1 ships, because the escape is new.

The default corpus includes docket's own development sessions, which use docket far more than other projects do.

The spec's evidence table (29 failures in 219 batches, about 45% of decisions without a cost) came from an earlier, smaller transcript set; this run covers 298 batches and 56% of decisions without a cost.
