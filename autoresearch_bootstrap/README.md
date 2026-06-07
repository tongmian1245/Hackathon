# Offline AutoResearch Agent

This directory implements the competition-facing offline AutoResearch Agent.
It starts from `docs/example_solution.py` and official data, then runs an
auditable loop:

```text
plan -> build candidate solver -> safety check -> evaluate -> promote/archive/reject -> memory -> next plan
```

Common commands:

```powershell
python -m autoresearch_bootstrap.cli run --config autoresearch_bootstrap/configs/smoke.json
python -m autoresearch_bootstrap.cli run --config autoresearch_bootstrap/configs/standard.json
python -m autoresearch_bootstrap.cli run --config autoresearch_bootstrap/configs/idea_guided.json --run-id idea_guided_submit --force
python -m autoresearch_bootstrap.cli run --config autoresearch_bootstrap/configs/idea_guided.json --run-id idea_guided_submit --max-rounds 8 --max-candidates-per-round 13 --time-budget-minutes 30 --force
python -m autoresearch_bootstrap.cli resume --config autoresearch_bootstrap/configs/idea_guided.json --run-dir autoresearch_bootstrap/runs/idea_guided_submit --time-budget-minutes 10 --max-rounds 12 --force
python -m autoresearch_bootstrap.cli verify-final --config autoresearch_bootstrap/configs/idea_guided.json --run-dir autoresearch_bootstrap/runs/idea_guided_submit
python -m autoresearch_bootstrap.cli run --config autoresearch_bootstrap/configs/teacher_anchor.json --run-id teacher_anchor_submit --force
python -m autoresearch_bootstrap.cli verify-final --config autoresearch_bootstrap/configs/teacher_anchor.json --run-dir autoresearch_bootstrap/runs/teacher_anchor_submit
python -m autoresearch_bootstrap.cli report --run-dir autoresearch_bootstrap/runs/<run_id>
python -m autoresearch_bootstrap.cli eval --solver autoresearch_bootstrap/runs/<run_id>/final/solution.py --run-dir autoresearch_bootstrap/runs/<run_id> --suite audit
```

The `idea_guided` config is the default autonomous research story: historical
strong solvers are used only as strategy cards and benchmark references. The
candidate code is generated through the normal template/portfolio builders, so
the report can show a gradual improvement curve from the official demo.
Research budget can be controlled either in config (`run.max_rounds`,
`run.max_candidates_per_round`, `run.time_budget_sec`) or through the matching
CLI overrides shown above. When the time budget is exhausted, the loop stops
before starting the next round/plan/candidate and finalizes the current best
solver.

Current recommended autonomous run:

```text
autoresearch_bootstrap/runs/idea_guided_scoretrim_001/final/solution.py
autoresearch_bootstrap/runs/idea_guided_scoretrim_001/final/submission.zip
autoresearch_bootstrap/runs/idea_guided_scoretrim_001/final/verification.json
```

This run starts from the official demo and generates all candidate code through
the normal builders. The final audit is valid with full audit coverage,
`avg_expected_accepted_orders=30.251393`, `avg_score=885.737381`, and
`p95_runtime_sec=2.522808`.

The current generated portfolio template includes:

- utility-based promotion: coverage first, then expected-minus-score utility,
  then expected accepted orders and score;
- beam set-packing over generated bundle/courier columns;
- gated backup-courier augmentation for low-willingness/high-value rows;
- courier-polish enumeration to reduce cost while preserving acceptance utility.
- score-trim local search to reduce penalty after coverage and expected
  acceptance are already protected;
- risk-score-first final selection over full-coverage candidates with an
  expected floor and scenario caps for low-willingness/scarce rows.

The older `teacher_anchor` run is a score-oriented verification path. It imports
audited historical strong solvers as regular Agent candidates, then lets the
same safety checks, smoke tests, validation, final audit, and `verify-final`
gate decide whether they can be selected. It is useful as a benchmark anchor,
but it is not the preferred demonstration of idea-guided autonomous iteration.

The current high-score submit-ready artifact from the teacher-anchor benchmark is:

```text
autoresearch_bootstrap/runs/teacher_anchor_submit/final/solution.py
autoresearch_bootstrap/runs/teacher_anchor_submit/final/submission.zip
autoresearch_bootstrap/runs/teacher_anchor_submit/final/verification.json
```

`verify-final` checks that `submission.zip` contains only `solution.py`, the
final solver compiles, no forbidden API is used, the final audit is valid and
under the runtime limit, and teacher-anchor hashes match their registered source.

The final generated `solution.py` is standalone and does not call Qwen or any
network API at runtime. Qwen is only used offline for planning when
`DASHSCOPE_API_KEY` is available; the rule planner is the fallback.
