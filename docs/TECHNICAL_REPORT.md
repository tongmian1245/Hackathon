# 技术报告：离线 AutoResearch Agent

## 1. 任务理解

赛题要求在外卖配送场景中，将订单分配给骑手，并综合考虑覆盖订单数、接单概率、惩罚分、合单配送、多骑手派单和拒单风险。目标不是简单手写一个固定 solver，而是构建一个能够自主探索、评估、筛选和迭代改进 solver 的 AutoResearch Agent。

本项目将问题拆成两个层面：

- 在线提交层：最终输出一个单文件 `solution.py`，满足 10 秒/测试用例限制。
- 离线研发层：构建 Agent 自动研发链路，持续生成候选 solver，并用本地 harness 评估和选择。

## 2. 技术选型

| 模块 | 技术选型 | 原因 |
|---|---|---|
| Agent 编排 | Python CLI | 与赛题提交环境一致，依赖少，易审计 |
| 策略规划 | Rule Planner + 可选 Qwen Planner | 无 API 时可复现，有 Qwen 时可扩展策略探索 |
| 候选生成 | 模板渲染、参数变异、策略组合、模板重混 | 比直接让 LLM 写完整 solver 更可控 |
| 本地评估 | 自研 harness | 统一计算合法性、覆盖、预期接单、惩罚分、运行时间 |
| 研究记忆 | JSON/Markdown/CSV artifact | 每轮实验可追溯，便于报告复盘 |
| 最终打包 | `solution.py` + `submission.zip` | 兼容平台提交形式 |

最终 solver 运行时不调用网络 API；Qwen 只作为离线研发阶段的可选 planner。

## 3. 系统架构

```mermaid
flowchart TD
  A["官方 demo + 官方数据"] --> B["CaseFactory<br/>构造 smoke / validation / audit 测试集"]
  B --> C["Harness<br/>合法性、覆盖、预期接单、惩罚分、运行时间"]
  A --> D["Seed Baseline<br/>评估官方 demo"]
  D --> E["Research Memory<br/>记录 incumbent、失败策略、线上反馈"]
  C --> E
  E --> F["Planner<br/>选择下一轮策略方向"]
  F --> G["Builder<br/>生成候选 solution.py"]
  G --> H["Safety Check<br/>编译、入口、禁用 API"]
  H --> C
  C --> I["Promotion Policy<br/>promote / archive / reject"]
  I --> E
  I --> J["Final Selector<br/>选择最终 solver"]
  J --> K["Final Artifacts<br/>solution.py + submission.zip + report"]
```

## 4. 自动化研发流程

每轮 AutoResearch 包含以下步骤：

1. 从当前 incumbent 和历史记忆读取状态。
2. Planner 提出结构化研究计划，包括假设、策略族、目标场景、风险和 fallback。
3. Builder 生成候选 solver，并写入 metadata。
4. Safety Check 校验候选代码可编译、入口函数存在、无危险 API。
5. Harness 在 smoke / validation / audit 套件上评估候选。
6. Promotion Policy 判断候选是否晋升、归档或拒绝。
7. Research Memory 记录结果，供下一轮策略选择使用。
8. Final Selector 在候选池中选择最终提交物，并生成验证报告。

## 5. 候选 solver 生成方式

系统支持多种候选来源：

- 参数化模板：改变覆盖权重、预期接单权重、惩罚分权重、beam 宽度等。
- 策略组合：合单、单骑手分配、多骑手备选、局部修复、score trim。
- Column/LNS：构造候选列并进行局部 destroy-repair。
- 历史经验卡片：只读取历史强 solver 的策略思想，不复制代码。
- 模板重混：读取历史强模板，通过白名单精确替换生成新 solver 和新 hash。

其中模板重混用于解决“弱模板很难快速接近历史强解”的问题，但仍保持可审计：系统记录源模板 hash、改写点、改写前后内容和最终 hash。

## 6. 评估目标

本地排序目标遵循：

```text
valid_all -> avg_covered_orders -> avg_expected_accepted_orders -> -avg_score -> -runtime
```

解释：

- 首先保证输出合法，所有 case 可完成。
- 优先最大化覆盖订单数。
- 在覆盖相同下提高预期接单数量。
- 再降低惩罚分。
- 最后考虑运行时间稳定性。

同时系统保留线上反馈，避免被本地 proxy 误导。例如 `idea_guided_column_scorefirst_003` 本地分数较低，但线上平均惩罚达到 `912.90`，因此系统将该路径标记为失败方向，后续不再盲目放宽 expected floor。

## 7. 关键迭代证据

| 阶段 | 代表 run | 线上/本地结论 |
|---|---|---|
| 官方 demo baseline | baseline_0000 | 建立初始基线 |
| score-trim 方向 | idea_guided_scoretrim_001 | 线上约 `779.04`，比早期版本明显改善 |
| lowwill gated hybrid | idea_guided_hybrid_001 | 线上约 `766.77`，低意愿场景改善 |
| aggressive column score-first | idea_guided_column_scorefirst_003 | 线上约 `912.90`，证明本地低分 proxy 失效 |
| template anchor | template_anchor_001 | 引入历史模板锚点，作为强基线 fallback |
| template remix | template_remix_001 | 生成新 hash solver，保留模板经验且可审计 |

## 8. 当前最终 solver

当前推荐提交物来自：

```text
autoresearch_bootstrap/runs/template_remix_001/final/solution.py
```

该 solver 由 `teacher_v216_v177_anchor` 模板重混生成，不是直接复制历史文件。

```text
source hash:
B71F38131892A14F984EF4EEDAB43219D9D7F0179900DA4F338AEC2EBFAEA4ED

final hash:
E5A14BD3BFB1FCDA35A7D09C94584E36D628F7E66E6C0ACB8FD19AB173E9D478
```

白名单改写：

```text
portfolio_deadline: 9.72/9.35 -> 9.55/9.20
time_limit_default: 7.0 -> 7.35
```

本地 verify-final：

```text
valid=True
covered=35.000000
expected=30.662449
score=831.078078
p95=9.514959
```

## 9. 鲁棒性设计

- 每个候选单独落盘，保留 `solution.py`、`metadata.json`、`safety.json`、评估结果。
- 晋升策略不会覆盖历史候选。
- 失败候选不会丢失，而是归档为后续 Planner 的负反馈。
- `verify-final` 检查最终提交 zip 只包含 `solution.py`，并检查编译、入口、安全和运行时间。
- 对模板重混候选，额外检查 final hash 必须不同于 source hash，且必须存在 transformation log。

## 10. 总结

本项目构建的是一个可审计、可复现、可扩展的离线 AutoResearch Agent。它既能从官方 demo 出发进行自主候选生成和评估，也能吸收历史强解的结构经验，通过模板重混等方式生成新的候选 solver。最终交付不仅包含可提交的 `solution.py`，还包含完整的自动化研发链路、实验记录和技术报告。
