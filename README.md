# Hackathon AutoResearch Agent

本仓库提交的是一个面向外卖配送任务分配赛题的离线 AutoResearch Agent。
系统不是单个手写求解器，而是一条可审计的自动化研发链路：从官方 demo 和官方数据出发，自动提出策略、生成候选 solver、评估、筛选、晋升，并输出最终可提交的 `solution.py`。

## 目录结构

```text
.
├── solution.py                         # 当前推荐提交 solver
├── autoresearch_bootstrap/             # 新版离线 AutoResearch Agent 主系统
│   ├── cli.py                          # 命令行入口
│   ├── builders/                       # 候选 solver 生成器
│   ├── cases/                          # 测试集生成协议
│   ├── harness/                        # 本地评估与目标排序
│   ├── research/                       # Planner、记忆、经验、线上反馈
│   ├── configs/                        # smoke / idea_guided / template_remix 等配置
│   └── README.md                       # Agent 子系统说明
├── docs/
│   ├── TECHNICAL_REPORT.md             # 技术报告：技术选型、架构、迭代证据
│   ├── AUTORESEARCH_TOPK_SUBSET_ITERATION_20260607.md
│   └── AUTORESEARCH_FINAL_SUMMARY.md
└── data/
    └── large_seed301.txt               # 本地评估使用的官方样例数据
```

## 快速开始

安装依赖：本项目主要使用 Python 标准库，无需在线服务即可运行规则版 Agent。
如需启用 Qwen Planner，可在本地配置 `DASHSCOPE_API_KEY`，但最终 `solution.py` 运行时不依赖任何网络 API。

运行一次离线 AutoResearch：

```powershell
python -m autoresearch_bootstrap.cli run --config autoresearch_bootstrap/configs/idea_guided.json --run-id demo_run --force
```

启动时可以覆盖自动研究预算：

```powershell
python -m autoresearch_bootstrap.cli run --config autoresearch_bootstrap/configs/idea_guided.json --run-id demo_run --max-rounds 8 --max-candidates-per-round 13 --time-budget-minutes 30 --force
```

可配置项：

- `run.max_rounds` / `--max-rounds`：最多研究轮数。
- `run.max_candidates_per_round` / `--max-candidates-per-round`：每轮最多候选 solver 数。
- `run.time_budget_sec` / `--time-budget-sec` / `--time-budget-minutes`：整次 AutoResearch 的时间预算；到达预算后停止继续生成新候选，并输出当前最优解。

继续已有 run 时也可以追加预算：

```powershell
python -m autoresearch_bootstrap.cli resume --config autoresearch_bootstrap/configs/idea_guided.json --run-dir autoresearch_bootstrap/runs/demo_run --time-budget-minutes 10 --max-rounds 12 --force
```

验证某次 run 的最终提交物：

```powershell
python -m autoresearch_bootstrap.cli verify-final --config autoresearch_bootstrap/configs/idea_guided.json --run-dir autoresearch_bootstrap/runs/demo_run
```

运行模板重混版本：

```powershell
python -m autoresearch_bootstrap.cli run --config autoresearch_bootstrap/configs/template_remix.json --run-id template_remix_demo --force
```

## 当前推荐提交物

当前推荐的最终 solver 来自 `template_remix_001`，它不是直接复制历史 solver，而是把历史强模板作为结构参考，通过白名单改写生成新文件和新 hash。

```text
solution.py SHA256:
E5A14BD3BFB1FCDA35A7D09C94584E36D628F7E66E6C0ACB8FD19AB173E9D478
```

本地最终校验：

```text
valid=True
covered=35.000000
expected=30.662449
score=831.078078
p95=9.514959
```

## 核心机制

- Planner：根据历史实验、线上反馈和策略库选择下一轮研究方向。
- Builder：生成候选 solver，支持模板参数化、策略组合、历史模板重混。
- Harness：统一评估候选，校验合法性、覆盖、预期接单、惩罚分和运行时间。
- Promotion：只在候选严格优于 incumbent 或具备组合价值时晋升/归档。
- Final Selector：在候选池中选择最终提交物，并写入审计 metadata。
- Report：保留每轮计划、候选、评估、决策、失败原因和最终选择依据。

## 评分目标对应

赛题评分包含排行榜表现、Agent 自主迭代能力和技术报告。本仓库对应关系：

- 排行榜：输出独立 `solution.py`，满足 10 秒/测试用例约束。
- 自主迭代：`autoresearch_bootstrap/runs/` 中保留计划、候选、评估和晋升轨迹。
- 技术报告：见 `docs/TECHNICAL_REPORT.md`。
