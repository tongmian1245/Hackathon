"""Convert evaluation decisions into planner-ready lessons."""

from __future__ import print_function

import os


def summarize_candidate(plan, evaluation, decision, comparison=None):
    summary = evaluation.get("summary", {})
    lines = []
    lines.append("## Candidate Critic")
    lines.append("")
    lines.append("- Strategy family: `%s`" % plan.get("strategy_family"))
    lines.append("- Builder type: `%s`" % plan.get("builder_type"))
    lines.append("- Decision: `%s`" % decision.get("decision"))
    lines.append("- Reason: %s" % decision.get("reason"))
    lines.append("- Avg covered: %.6f" % float(summary.get("avg_covered_orders", 0.0)))
    lines.append("- Avg expected: %.6f" % float(summary.get("avg_expected_accepted_orders", 0.0)))
    lines.append("- Avg score: %.6f" % float(summary.get("avg_score", 0.0)))
    lines.append("- P95 runtime: %.6f" % float(summary.get("p95_runtime_sec", 0.0)))
    lines.append("- Worst scenario: `%s`" % summary.get("worst_scenario", ""))
    if comparison:
        lines.append("- Rank before: `%s`" % comparison.get("rank_before"))
        lines.append("- Rank after: `%s`" % comparison.get("rank_after"))
        if comparison.get("regressions"):
            lines.append("- Regressions: `%s`" % ", ".join(comparison.get("regressions")))
    lines.append("")
    lines.append("### Next Planner Hint")
    if decision.get("decision") == "promote":
        lines.append("继续围绕该策略族做局部强化，优先保持主目标不退化。")
    elif decision.get("decision") == "archive":
        lines.append("该策略局部有效但全局不稳，后续优先进入 portfolio 条件策略池。")
    else:
        lines.append("降低该策略族优先级，若失败来自代码生成则改用模板或更小变异。")
    return "\n".join(lines) + "\n"


def write_critic(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def planner_context_from_memory(memory, latest_decision=None):
    parts = []
    parts.append("current_incumbent=%s" % memory.get("current_incumbent_id"))
    stats = memory.get("strategy_stats") or {}
    if stats:
        worst = sorted(stats.items(), key=lambda item: (item[1].get("plateau_count", 0), item[1].get("reject_count", 0)), reverse=True)[0]
        parts.append("most_problematic_family=%s" % worst[0])
    if latest_decision:
        parts.append("latest_decision=%s:%s" % (latest_decision.get("decision"), latest_decision.get("reason", "")[:120]))
    return "; ".join(parts)

