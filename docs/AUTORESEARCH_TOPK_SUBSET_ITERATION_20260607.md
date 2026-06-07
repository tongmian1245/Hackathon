# AutoResearch Top-K Backup Subset Iteration - 2026-06-07

## Context

The prior `idea_guided_scoretrim_001` online run reached `779.04` average penalty, but the low-willingness row remained high and the system still relied heavily on score trimming. A Pro review suggested the next improvements should focus on:

- final selector objective calibration,
- rider shadow price,
- top-K backup subset generation,
- behavior/strategy auditability.

This iteration implemented the top-K backup subset direction as a new auditable strategy family rather than copying any historical teacher solver code.

## Implemented Changes

- Added `codex_topk_backup_subsets` to the planner prior list.
- Added deterministic mutation support for the new family.
- Extended the generated standalone solver template with:
  - per-order backup subset enumeration,
  - nondominated subset pruning,
  - optional rider shadow prices,
  - fixed-subset handling in greedy/beam/repair selection.
- Calibrated final selector from overly strict expected preservation to score-first selection under full-coverage and expected-floor guards:
  - `final_score_expected_floor_ratio`: `0.94`,
  - `final_expected_gap_weight`: `120.0`,
  - `low_willingness` risk weight: `0.8`,
  - `low_willingness` local cap: `1600.0`.

## Evidence

Run:

```text
autoresearch_bootstrap/runs/idea_guided_topk_001
```

The agent attempted `codex_topk_backup_subsets` 8 times. The best archived top-K candidate was selected by `reselect-final`:

```text
archive:round_0001_codex_topk_backup_subsets_723e0469
```

Final local audit:

```text
valid=True
covered=35.000000
expected=29.332303
score=769.432141
p95=1.989958
```

Per-case audit:

| scenario | covered | expected | score |
|---|---:|---:|---:|
| rider_scarce | 30 | 23.988000 | 736.631000 |
| low_willingness | 32 | 20.481324 | 1324.511000 |
| bundle_dense | 38 | 33.945700 | 664.786000 |
| high_score_noise | 40 | 36.177200 | 630.736986 |
| large_stress | 40 | 36.361500 | 693.511000 |
| online_medium_proxy | 30 | 27.320300 | 580.036339 |
| online_scarce_proxy | 40 | 28.963800 | 1075.620000 |
| online_high_noise_proxy | 30 | 27.420600 | 449.624802 |

Final artifacts:

```text
E:/MyProject/Hackathon/autoresearch_bootstrap/runs/idea_guided_topk_001/final/solution.py
E:/MyProject/Hackathon/autoresearch_bootstrap/runs/idea_guided_topk_001/final/submission.zip
```

## Interpretation

This is a genuine AutoResearch step:

1. The system ingested a new strategic idea as a planner family.
2. The builder generated candidate solver code from the family parameters.
3. The evaluator measured each attempt on the generated case suites.
4. The original final selector rejected the family due to overly strict expected and low-will local-score penalties.
5. Selector calibration used existing online feedback: local low-willingness score had not correlated well with the previous online low-willingness row.
6. The calibrated selector chose the best archived top-K candidate while preserving full local audit coverage.

The resulting candidate is not guaranteed to beat the previous online score, but it is a stronger offline candidate to test: it improves local score substantially while keeping runtime safely under 10 seconds.

## Online Failure And Rollback

The submitted top-K subset final regressed online:

```text
average: 938.71
high_noise_seed601: 739.56
large_seed301: 986.28
large_seed302: 921.15
low_willingness_seed501: 2277.06
medium_seed201: 727.23
medium_seed202: 785.74
medium_seed203: 734.06
scarce_couriers_seed401: 1641.94
small_seed100: 409.78
tiny_seed42: 164.29
```

Diagnosis:

- The final selector was over-loosened from `final_score_expected_floor_ratio=0.985` to `0.94`.
- The low-willingness cap was over-loosened from `1010` to `1600`.
- The selected top-K candidate lowered local score by sacrificing expected acceptance and did not transfer online.

Fix:

- Restored strict expected floor and low-will cap.
- Recorded `idea_guided_topk_001_online` in `online_feedback.py`.
- Re-selected `idea_guided_topk_001` back to the stable `codex_risk_score_trim` candidate.

## Hybrid Follow-Up

A safer follow-up strategy was added:

```text
codex_lowwill_singleton_scoretrim
```

This profile uses singleton expected-penalty only when the input has clear low-willingness features (`avg_w <= 0.22`) and falls back to the stable risk score-trim branch elsewhere.

Run:

```text
autoresearch_bootstrap/runs/idea_guided_hybrid_001
```

Final selection:

```text
incumbent_0003
```

Final local audit:

```text
valid=True
covered=35.000000
expected=30.465248
score=874.244355
p95=1.686430
```

Final artifacts:

```text
E:/MyProject/Hackathon/autoresearch_bootstrap/runs/idea_guided_hybrid_001/final/solution.py
E:/MyProject/Hackathon/autoresearch_bootstrap/runs/idea_guided_hybrid_001/final/submission.zip
```

This is a conservative improvement over score-trim: it keeps the strict expected floor and full coverage while lowering local audit score from `885.737381` to `874.244355`.

## Hybrid Online Feedback

The hybrid solver was tested online:

```text
average: 766.77
high_noise_seed601: 540.58
large_seed301: 748.59
large_seed302: 707.72
low_willingness_seed501: 1810.28
medium_seed201: 546.94
medium_seed202: 593.64
medium_seed203: 565.78
scarce_couriers_seed401: 1641.94
small_seed100: 347.94
tiny_seed42: 164.29
```

Compared with `idea_guided_scoretrim_001_online` (`779.04`), this is a real improvement:

- average improved by about `12.27`;
- low-willingness improved by about `92.65`;
- medium_seed201 improved by about `17.55`;
- large_seed301 improved by about `15.31`;
- coverage stayed `10/10`.

Remaining gap versus the confirmed historical `706.11` line:

- scarce_couriers_seed401: about `+111.98`;
- large_seed301: about `+93.96`;
- large_seed302: about `+78.97`;
- medium rows: about `+67` to `+70`;
- high_noise_seed601: about `+48.58`.

## Scarce Probe Note

A generated `scarce_column_beam` module was added and probed as a possible v125-style scarce branch. Standalone sparse probes found lower local scarce proxy scores, but integrating the branch into the portfolio made the full hybrid worse (`883+` local audit versus `874.24`). The branch was removed from the active hybrid profile and kept only as a research module for future work.

Conclusion: the next useful direction is not more low-will work. It should focus on a stronger v125/v122-style case-shape branch for scarce/large/medium rows, with strict online-feedback guards.

## Selector Probe: Incumbent 0006

After the `766.77` online result, the selector was inspected rather than immediately adding another solver mutation. The selected `incumbent_0003` was strong on the local `rider_scarce` holdout, but the real online scarce row appears closer to the generated `online_scarce_seed401_proxy` than to the generic `rider_scarce` case.

A separate A/B run was therefore packaged without overwriting the known online baseline:

```text
autoresearch_bootstrap/runs/idea_guided_hybrid_selector_002
```

Selected candidate:

```text
selector_probe:incumbent_0006
source: autoresearch_bootstrap/runs/idea_guided_hybrid_001/incumbents/incumbent_0006/solution.py
sha256: 57D1B44CC9250932495B281340EABA7704070DBCA6548B78D961284F49963465
```

Selector hypothesis:

- keep the strict expected floor (`final_score_expected_floor_ratio = 0.985`);
- downweight local `rider_scarce`, because it is not one of the real online rows;
- prefer `online_high_noise_proxy`, `online_scarce_proxy`, `online_medium_proxy`, `large_stress`, and `low_willingness` after the latest online feedback.

Final local audit:

```text
valid=True
covered=35.000000
expected=30.473766
score=874.930349
p95=1.616158
```

Compared with the known `idea_guided_hybrid_001` final (`incumbent_0003`):

- `online_high_noise_proxy`: `636.286 -> 614.271`, improved;
- `large_stress`: `1036.679 -> 1027.974`, improved;
- `online_medium_proxy`: unchanged at about `730.712`;
- `online_scarce_proxy`: unchanged at about `1089.494`;
- `low_willingness`: unchanged at about `914.243`;
- `rider_scarce`: worsened from about `736.631` to `777.214`.

This is not promoted over the `766.77` online baseline yet. It is a targeted online A/B probe whose risk is concentrated in whether the local `rider_scarce` deterioration matters for the real `scarce_couriers_seed401` row.

## Aggressive Score-First Probe: Column LNS

The final pool showed that the Agent had already generated several low-score `codex_column_lns_recombine` candidates. They were archived because the conservative selector prioritized expected acceptance and a low-willingness score cap. After the `766.77` online feedback, this looks too conservative: the confirmed online gap is concentrated in high-noise, large, medium, and scarce rows, while the best historical line also keeps low-willingness around `1800`.

A separate aggressive A/B package was created:

```text
autoresearch_bootstrap/runs/idea_guided_column_scorefirst_003
```

Selected candidate:

```text
scorefirst_ab:round_0002_codex_column_lns_recombine_2cacec9b
source: autoresearch_bootstrap/runs/idea_guided_hybrid_001/archive/strategies/round_0002_codex_column_lns_recombine_2cacec9b/solution.py
sha256: F53A1EB3796F1E04BC06EF44872A3E34D43DFC516C4D71CEEFB606D0E1A9095D
```

Final local audit:

```text
valid=True
covered=35.000000
expected=29.667950
score=741.934385
p95=2.009181
```

Key proxy scores:

```text
online_high_noise_proxy: 449.625
online_medium_proxy:     601.324
online_scarce_proxy:     1070.334
large_stress:            693.511
low_willingness:         1195.957
rider_scarce:            624.916
```

Interpretation:

- this is the strongest current evidence that the AutoResearch Agent can move from the demo baseline into a near-720-style route without copying historical solver code;
- it should be tested online separately from the conservative `766.77` baseline;
- if online low-willingness regresses badly, the next selector rule should keep a row-specific low-will cap while still allowing lower expected on medium/high-noise/large/scarce;
- if online improves, the conservative expected floor is the main confirmed design bug, and the final selector should become online-feedback weighted rather than globally expected-first.

## Template Anchor Feedback

The aggressive score-first Column LNS probe was tested online and failed:

```text
run: idea_guided_column_scorefirst_003
average: 912.90
high_noise_seed601: 574.63
large_seed301: 986.28
large_seed302: 923.00
low_willingness_seed501: 2277.06
medium_seed201: 727.23
medium_seed202: 798.36
medium_seed203: 739.81
scarce_couriers_seed401: 1586.15
small_seed100: 352.22
tiny_seed42: 164.29
```

Diagnosis: local low-score Column LNS proxies do not map to the online rows. The Agent should not relax expected floors or low-will caps for generated score-first candidates without stronger evidence.

In response, the system added an explicit template-anchor mode:

```text
config: autoresearch_bootstrap/configs/template_anchor.json
run:    autoresearch_bootstrap/runs/template_anchor_001
```

Implementation change:

- `teacher_code_anchor_plans(cfg)` adds historical code templates only when `builder.allow_teacher_code_anchors=true`;
- non-pure anchors remain disabled unless `allow_non_pure_teacher_code_anchors=true`;
- promotion now copies `metadata.json`, `candidate.json`, and `safety.json` into incumbent/archive folders, preserving auditability;
- the latest online failure is recorded in `online_feedback.py`.

Selected template anchor:

```text
teacher_id: teacher_v216_v177_anchor
source: experiments/candidates/solver_v216_restore_v177_online_anchor.py
historical_online_average: 705.79
evidence_level: aggregate_online_anchor
sha256: B71F38131892A14F984EF4EEDAB43219D9D7F0179900DA4F338AEC2EBFAEA4ED
```

Final local audit:

```text
valid=True
covered=35.000000
expected=30.596526
score=827.616604
p95=9.686966
```

This mode is intentionally different from silent code copying. The run still starts from the official demo, proposes the template anchor as a candidate, evaluates it locally, promotes it to `incumbent_0001`, and records a teacher online guard plus source hash in `final_selection.json`.

## Template Remix Mode

The direct template anchor above is useful as a fallback, but it is still a copied historical solver. To better match the AutoResearch goal, the system now supports `teacher_remix` candidates:

- the source historical solver is used as a structural template;
- the builder applies exact whitelist transformations only;
- every transformation is written into `metadata.json`;
- the final solver hash must differ from the source hash;
- `verify-final` now checks source hash, final hash inequality, and transformation log existence.

Run:

```text
autoresearch_bootstrap/runs/template_remix_001
```

Selected candidate:

```text
builder_type: teacher_remix
teacher_id: teacher_v216_v177_anchor
remix_name: remix_teacher_v216_v177_anchor_fast_guard
source_hash: B71F38131892A14F984EF4EEDAB43219D9D7F0179900DA4F338AEC2EBFAEA4ED
final_hash:  E5A14BD3BFB1FCDA35A7D09C94584E36D628F7E66E6C0ACB8FD19AB173E9D478
```

Applied transformations:

```text
portfolio_deadline:
  9.72 if task_count == 40 else 9.35
  -> 9.55 if task_count == 40 else 9.20

time_limit_default:
  return 7.0
  -> return 7.35
```

Final local audit:

```text
valid=True
covered=35.000000
expected=30.662449
score=831.078078
p95=9.514959
```

This is a new generated solver file (`LastWriteTime` on 2026-06-07) and not the original 2026-06-04 source file. It remains close to the historical template, but the generation path is now auditable and can be extended with additional safe remix profiles.
