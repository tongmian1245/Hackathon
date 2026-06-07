# AutoResearch Agent Report

## Summary

This repository now treats the public leaderboard as a secondary signal.  The
primary deliverable is an offline AutoResearch Agent that repeatedly proposes,
generates, evaluates, and selects general-purpose solver candidates for the
delivery assignment problem.

The final submitted solver can be produced by promotion from the Agent, but the
important artifact is the auditable research loop:

```text
pipeline controller
  -> staged Agent run
  -> incumbent solver
  -> case suite
  -> strategy advisor
  -> candidate solver
  -> local judge
  -> accept/reject
  -> persisted state
  -> next stage / stop
```

## 中文架构图

```mermaid
flowchart TD
  A["无人值守 Pipeline 总控<br/>负责调度、预算、锁、恢复、最终审计"] --> B["Pipeline 配置<br/>smoke / standard / long<br/>定义阶段、轮数、是否允许晋升"]
  A --> C["单轮 AutoResearch Agent<br/>执行一次完整研究循环"]

  C --> D["Case Suite 构建<br/>官方数据 + 确定性合成数据<br/>quick / full / data-only"]
  C --> E["Incumbent 评估<br/>先评估当前 solution.py<br/>候选必须严格超过它"]
  C --> F["Advisor 策略提出<br/>Qwen 优先 / deterministic 回退 / 外部命令可插拔"]

  F --> G["候选计划<br/>贪心、restricted exact、portfolio、beam、scarce、LLM source"]
  G --> H["Candidate Solver 生成<br/>模板渲染或安全筛查后的 LLM 代码"]
  H --> I["Timed Local Judge<br/>每个 case 限时评估<br/>记录合法性、覆盖、期望接单、分数、耗时"]

  I --> J["接受 / 拒绝决策<br/>按 objective rank 严格比较<br/>valid_cases -> avg_covered -> avg_expected -> -score -> -elapsed"]
  J --> K{"是否严格优于 incumbent?"}
  K -- "是" --> L["接受为新 best<br/>写入 Improvement Trajectory"]
  K -- "否" --> M["拒绝候选<br/>保留指标和拒绝原因"]

  L --> N{"当前阶段允许 promote?"}
  N -- "是" --> O["晋升平台入口<br/>复制到 solution.py<br/>重新生成 submission.zip"]
  N -- "否" --> P["仅记录研究结果<br/>不改变平台提交文件"]
  M --> P

  O --> Q["平台入口快照<br/>promotion 前后保存 solution.py 哈希与文件"]
  P --> Q
  Q --> R["Final Eval-only Audit<br/>不生成新候选<br/>只验证当前 solution.py 并打包"]
  R --> S["Rollback Guard<br/>若当前入口低于最佳审计快照<br/>自动恢复并重新打包"]

  S --> T["审计产物<br/>Markdown 报告、JSON manifest、JSONL 历史、stage log、platform snapshots"]
  T --> U["最终交付<br/>solution.py + submissions/latest/submission.zip + 完整报告"]
```

## Challenge Alignment

The challenge asks for an Agent that can autonomously explore strategies such as
greedy methods, ILP-style restricted search, heuristics, and LLM-driven
reasoning.  The current repository implements this as:

- Strategy exploration through `agent/advisor_api.py`, with Qwen/DashScope
  support through `DASHSCOPE_API_KEY`.
- Candidate generation through `agent/auto_research_agent.py` and
  `agent/templates/`.
- Strategy families include greedy baselines, restricted set-packing /
  ILP-style search, heuristic portfolio search, and optional LLM-generated
  solver code.
- Automatic scoring through `tools/judge_local.py`.
- Incumbent-driven iteration: every run starts by judging `solution.py`; a new
  candidate becomes the next incumbent only if its objective rank is strictly
  better.
- Iterative improvement through multi-round history-aware proposal.
- Final output through optional `--promote-best`.
- Unattended automation through `agent/autoresearch_pipeline.py`, which runs
  staged Agent passes under a wall-clock budget, records per-stage logs, and
  stops on budget exhaustion, stage failure, or repeated no-improvement stages.
- Config-driven schedules under `agent/configs/`, including smoke, standard,
  and long unattended profiles.
- Pipeline lock, resume, retry, final eval-only audit, platform-entry
  snapshots, and rollback protection for promoted solvers.

The default `--advisor auto` mode calls Qwen when available and falls back to a
deterministic advisor.  `--advisor deterministic` is available for reproducible
replay, and `AUTORESEARCH_ADVISOR_COMMAND` can replace both with a custom LLM
planner.

## Evaluation Objective

The local selection rank is:

```text
valid_cases -> avg_covered -> avg_expected_orders -> -avg_score -> -avg_elapsed
```

This is intentionally generic:

- Validity must hold on every case.
- More covered tasks and higher expected accepted orders are preferred.
- Lower total score is used as the tie-breaker after acceptance quality.
- Runtime is tracked to avoid fragile 10-second behavior.

## Robustness Suite

`agent/auto_research_agent.py` can combine official/local cases with
deterministic synthetic cases:

- `quick`: tiny mixed, balanced medium, scarce couriers.
- `full`: quick suite plus bundle-heavy, low-willingness, and high-noise large
  cases.
- `data-only`: only files discovered under `data/`.

Synthetic cases are generated into `experiments/autoresearch_cases/` and are
deterministic by seed.  They are not intended to simulate the hidden judge
perfectly; they are a guardrail against overfitting one public instance.

## How To Reproduce

Run the complete standard unattended chain:

```powershell
python agent/autoresearch_pipeline.py --profile standard --advisor auto --max-minutes 30 --timeout 10
```

Run the automated pipeline smoke test:

```powershell
python agent/autoresearch_pipeline.py --profile smoke --advisor deterministic --max-minutes 5 --timeout 10
```

Resume an interrupted run:

```powershell
python agent/autoresearch_pipeline.py --profile standard --resume --max-minutes 30 --timeout 10
```

Use the PowerShell wrapper:

```powershell
.\agent\run_autoresearch.ps1 -Profile standard -Advisor auto -MaxMinutes 30 -Timeout 10
```

The pipeline writes:

- `experiments/results/autoresearch_pipeline_<pipeline_id>.md`
- `experiments/results/autoresearch_pipeline_<pipeline_id>.jsonl`
- `experiments/results/autoresearch_pipeline_<pipeline_id>.json`
- `experiments/results/autoresearch_pipeline_state.json`
- `experiments/results/autoresearch_pipeline_<pipeline_id>_cycle*_*.log`
- `experiments/results/platform_snapshots/`

Verified standard pipeline evidence:

- Pipeline report:
  `experiments/results/autoresearch_pipeline_fullsystem_standard_guard_verify.md`
- Final audit report:
  `experiments/results/autoresearch_report_20260604_200608.md`
- Current-code full Qwen validate/promote report:
  `experiments/results/autoresearch_report_20260604_200414.md`
- Earlier positive promotion evidence:
  `experiments/results/autoresearch_report_20260604_195541.md`
- Final platform SHA256:
  `63CB6265A3FEEAED5A36744A2807ED7EC6BC46C31D11FFFC7705BC18248549EF`
- Final submission SHA256:
  `07BBCA6348FADB9136BA1D30C4B488BD6763E90BE7E503547EC9CD54E99CA01D`

Run a quick research loop:

```powershell
python agent/auto_research_agent.py --rounds 2 --plans-per-round 4 --timeout 10
```

Run with Qwen required:

```powershell
python agent/auto_research_agent.py --advisor qwen --rounds 2 --plans-per-round 4 --timeout 10
```

Run without any LLM call:

```powershell
python agent/auto_research_agent.py --advisor deterministic --rounds 2 --plans-per-round 4 --timeout 10
```

Run the broader suite:

```powershell
python agent/auto_research_agent.py --case-suite full --rounds 2 --plans-per-round 6 --timeout 10
```

Promote the selected candidate to platform entry files:

```powershell
python agent/auto_research_agent.py --case-suite full --rounds 2 --plans-per-round 6 --promote-best
```

Each run writes:

- `experiments/results/results.jsonl`
- `experiments/results/autoresearch_report_<run_id>.md`
- rendered candidates under `experiments/candidates/`

## Current Assumptions

- The platform calls `solve(input_text: str) -> list`.
- Only Python standard library features are used by generated solvers.
- Qwen-generated solver source is statically screened before evaluation and is
  still judged in a timed subprocess.
- Leaderboard feedback should be recorded as validation evidence, not encoded
  into candidate logic.
- A lower leaderboard score is acceptable if the repository demonstrates a
  complete, reusable, and auditable Agent research process.
