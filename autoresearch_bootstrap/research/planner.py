"""Rule-based research planner."""

from __future__ import print_function

from autoresearch_bootstrap.schemas import research_plan
from autoresearch_bootstrap.builders.mutation import mutate_strategy_plan
from autoresearch_bootstrap.research.prior_experience import experience_plans
from autoresearch_bootstrap.research.teacher_solvers import teacher_code_anchor_plans, teacher_plans, teacher_template_remix_plans
from autoresearch_bootstrap.strategies.registry import builtin_strategy_plans


def propose_rule_plans(memory, incumbent_eval, cfg, round_id):
    max_candidates = int(cfg["run"].get("max_candidates_per_round", 5))
    parent = memory.get("current_incumbent_id", "baseline_0000")
    tried = set((memory.get("strategy_stats") or {}).keys())
    stats = memory.get("strategy_stats") or {}
    plans = []

    worst = "official_full"
    if incumbent_eval:
        worst = (incumbent_eval.get("summary") or {}).get("worst_scenario") or worst

    for raw in teacher_template_remix_plans(cfg) + teacher_code_anchor_plans(cfg) + teacher_plans() + experience_plans() + builtin_strategy_plans():
        family = raw["strategy_family"]
        stat = stats.get(family, {})
        if stat.get("plateau_count", 0) >= int(cfg["planner"].get("plateau_threshold", 3)):
            continue
        if raw.get("builder_type") == "teacher_solver" and _skip_teacher_anchor(stat, cfg):
            continue
        if family in tried and stat.get("promote_count", 0) == 0 and stat.get("archive_count", 0) == 0:
            continue
        if raw.get("builder_type") == "teacher_solver":
            planned = raw
            action = "teacher_anchor" if family not in tried else "continue_teacher_anchor"
        else:
            planned = mutate_strategy_plan(raw, stat, round_id)
            action = "continue_family" if family in tried else "switch_family"
        plans.append(_make_plan(planned, round_id, parent, worst, action=action))
        if len(plans) >= max_candidates:
            break

    if incumbent_eval and len(plans) < max_candidates:
        best_family = _best_family(stats)
        if best_family:
            raw = {
                "name": "intensify_%s" % best_family,
                "strategy_family": best_family,
                "builder_type": "template_plus_params",
                "hypothesis": "当前成功方向仍可局部强化，尝试提高 expected 权重并保持 coverage。",
                "params": {"expected_weight": 780, "will_weight": 160, "backup_limit": 2},
                "modules": ["coverage_first", "willingness_rerank", "conflict_repair"],
            }
            plans.append(_make_plan(raw, round_id, parent, worst, action="intensify"))

    return plans[:max_candidates]


def _make_plan(raw, round_id, parent, worst, action):
    return research_plan(
        round_id=round_id,
        planner_source="rule",
        action=action,
        hypothesis=raw.get("hypothesis", "Try %s." % raw.get("strategy_family")),
        strategy_family=raw.get("strategy_family", "generic"),
        builder_type=raw.get("builder_type", "template_plus_params"),
        target_scenarios=raw.get("target_scenarios") or [worst],
        expected_improvement=raw.get("expected_improvement", "Improve validation objective."),
        risk=raw.get("risk", "May regress score or runtime."),
        fallback=raw.get("fallback", "Archive if local-only, reject if global regression."),
        parent_incumbent_id=parent,
        params=raw.get("params", {}),
        modules=raw.get("modules", []),
    )


def _best_family(stats):
    if not stats:
        return None
    ordered = sorted(stats.items(), key=lambda item: (item[1].get("promote_count", 0), item[1].get("archive_count", 0), -item[1].get("reject_count", 0)), reverse=True)
    return ordered[0][0]


def _skip_teacher_anchor(stat, cfg):
    if cfg.get("planner", {}).get("repeat_teacher_anchors", False):
        return False
    return int(stat.get("attempt_count", 0)) > 0
