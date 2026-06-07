# AutoResearch Final Summary

## Current Deliverable

The repository now contains a complete unattended offline AutoResearch Agent
system.  The platform still consumes only `solution.py`, but the repository now
contains the automation chain that researches, evaluates, promotes, audits, and
packages that solver without manual strategy selection.

Core capabilities:

- Qwen/DashScope or deterministic advisor based strategy proposal.
- Template-based candidate solver rendering plus screened LLM source support.
- Timed local judging for every candidate.
- Strict accept/reject logic under
  `valid_cases -> avg_covered -> avg_expected_orders -> -avg_score -> -avg_elapsed`.
- Multi-stage config-driven pipeline scheduling.
- Wall-clock budget control.
- Failure retry.
- Lock file to prevent concurrent promotion runs.
- Resume mode that skips completed stage keys.
- Eval-only final audit.
- Platform-entry snapshots before and after stages.
- Rollback guard to restore the best audited platform snapshot if needed.
- Immutable JSONL, manifest, report, log, and snapshot artifacts.
- Final `solution.py` and `submissions/latest/submission.zip` packaging.

## Main Entry Points

Standard unattended run:

```powershell
python agent/autoresearch_pipeline.py --profile standard --advisor auto --max-minutes 30 --timeout 10
```

Longer unattended run:

```powershell
python agent/autoresearch_pipeline.py --profile long --advisor qwen --max-minutes 120 --timeout 10
```

Resume the latest interrupted run:

```powershell
python agent/autoresearch_pipeline.py --profile standard --resume --max-minutes 30 --timeout 10
```

PowerShell wrapper:

```powershell
.\agent\run_autoresearch.ps1 -Profile standard -Advisor auto -MaxMinutes 30 -Timeout 10
```

Eval-only final audit for the current platform entry:

```powershell
python agent/auto_research_agent.py --case-suite full --eval-only --timeout 10 --promote-best
```

## Configuration

Pipeline configs:

```text
agent/configs/autoresearch_smoke.json
agent/configs/autoresearch_standard.json
agent/configs/autoresearch_long.json
```

The default `standard` config runs:

```text
preflight_full_eval -> quick_deterministic_baseline -> quick_qwen_explore -> full_qwen_validate_promote -> final_full_eval_only_audit
```

Only stages with `promote=true` can update `solution.py` and regenerate the
submission artifact.

## Verified Standard Automation Run

Command:

```powershell
python agent/autoresearch_pipeline.py --profile standard --cycles 1 --advisor auto --max-minutes 12 --timeout 10 --pipeline-id fullsystem_standard_guard_verify --force-lock
```

Pipeline report:

```text
experiments/results/autoresearch_pipeline_fullsystem_standard_guard_verify.md
```

Pipeline state snapshot:

```text
experiments/results/autoresearch_pipeline_fullsystem_standard_guard_verify.json
```

Stage results:

```text
preflight_full_eval             ok  accepted=0 rejected=0
quick_deterministic_baseline    ok  accepted=0 rejected=2
quick_qwen_explore              ok  accepted=0 rejected=3
full_qwen_validate_promote      ok  accepted=0 rejected=6
final_full_eval_only_audit      ok  accepted=0 rejected=0
```

Current-code interpretation:

```text
Qwen proposed full-suite candidates, all were evaluated, none beat the current
incumbent, and the pipeline kept solution.py unchanged.
```

Final full eval-only audit:

```text
experiments/results/autoresearch_report_20260604_200608.md
valid_cases      7/7
avg_covered      27.142857
avg_expected     19.810957
avg_score        731.020143
avg_elapsed      1.738172 seconds
```

Current platform artifacts:

```text
solution.py SHA256                       63CB6265A3FEEAED5A36744A2807ED7EC6BC46C31D11FFFC7705BC18248549EF
submissions/latest/solution.py SHA256    63CB6265A3FEEAED5A36744A2807ED7EC6BC46C31D11FFFC7705BC18248549EF
submissions/latest/submission.zip SHA256 07BBCA6348FADB9136BA1D30C4B488BD6763E90BE7E503547EC9CD54E99CA01D
```

Earlier positive full-suite promotion evidence:

```text
pipeline report  experiments/results/autoresearch_pipeline_fullsystem_standard_verify.md
stage report     experiments/results/autoresearch_report_20260604_195541.md
promoted solver  experiments/candidates/20260604_195541_r00_portfolio_adaptive_w480_cap3_beam680.py
decision         accepted_improvement
```

## Verified Safety Controls

Smoke pipeline with final audit:

```text
experiments/results/autoresearch_pipeline_fullsystem_smoke_guard.md
```

Resume check:

```text
PIPELINE_SKIP cycle00:smoke_quick_deterministic already completed
PIPELINE_SKIP cycle01:final_quick_eval_only_audit already completed
```

Lock check:

```text
experiments/results/autoresearch_pipeline.lock absent after run
```

Snapshot directory:

```text
experiments/results/platform_snapshots/
```

## Audit Artifacts

Rolling latest state:

```text
experiments/results/autoresearch_pipeline_state.json
experiments/results/autoresearch_state.json
```

Immutable run evidence:

```text
experiments/results/autoresearch_pipeline_<pipeline_id>.json
experiments/results/autoresearch_pipeline_<pipeline_id>.jsonl
experiments/results/autoresearch_pipeline_<pipeline_id>.md
experiments/results/autoresearch_run_<run_id>.json
experiments/results/autoresearch_report_<run_id>.md
experiments/results/autoresearch_pipeline_<pipeline_id>_*_attempt*.log
experiments/results/platform_snapshots/
```

Public leaderboard feedback should remain secondary validation evidence, not a
hard-coded target for the solver or the Agent.
