"""Plan selection between rule and Qwen proposals."""

from __future__ import print_function

import json


def select_plans(rule_plans, qwen_plans, memory, cfg):
    max_candidates = int(cfg["run"].get("max_candidates_per_round", 5))
    selected = []
    seen = set()
    for plan in list(rule_plans) + list(qwen_plans):
        key = json.dumps(
            {"family": plan.get("strategy_family"), "params": plan.get("params") or {}},
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        )
        if key in seen:
            continue
        seen.add(key)
        if _recently_rejected(plan, memory):
            continue
        selected.append(plan)
        if len(selected) >= max_candidates:
            break
    return selected


def _recently_rejected(plan, memory):
    family = plan.get("strategy_family")
    stats = (memory.get("strategy_stats") or {}).get(family, {})
    return stats.get("reject_count", 0) >= 3 and stats.get("promote_count", 0) == 0
