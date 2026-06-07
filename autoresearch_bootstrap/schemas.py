"""Shared JSON schemas for the offline AutoResearch loop.

The project deliberately uses plain dictionaries instead of runtime-heavy
models so run artifacts stay easy to inspect and replay.
"""

from __future__ import print_function

import copy
import json
import os
import time


def utc_timestamp():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def read_json(path, default=None):
    if not path or not os.path.exists(path):
        return copy.deepcopy(default)
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, value):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)


def research_plan(
    round_id,
    planner_source,
    action,
    hypothesis,
    strategy_family,
    builder_type,
    target_scenarios,
    parent_incumbent_id,
    expected_improvement="",
    risk="",
    fallback="",
    params=None,
    modules=None,
    avoid_repeating=None,
    budget=None,
):
    return {
        "round_id": round_id,
        "created_at": utc_timestamp(),
        "planner_source": planner_source,
        "action": action,
        "hypothesis": hypothesis,
        "strategy_family": strategy_family,
        "builder_type": builder_type,
        "target_scenarios": list(target_scenarios or []),
        "expected_improvement": expected_improvement,
        "risk": risk,
        "fallback": fallback,
        "parent_incumbent_id": parent_incumbent_id,
        "avoid_repeating": list(avoid_repeating or []),
        "params": dict(params or {}),
        "modules": list(modules or []),
        "budget": dict(budget or {}),
    }


def candidate_solver(
    candidate_id,
    round_id,
    parent_incumbent_id,
    source,
    strategy_family,
    builder_type,
    solver_path,
    solver_sha256,
    params=None,
    modules=None,
    generated_by_qwen=False,
    safety_status=None,
    metadata=None,
):
    return {
        "candidate_id": candidate_id,
        "round_id": round_id,
        "parent_incumbent_id": parent_incumbent_id,
        "source": source,
        "strategy_family": strategy_family,
        "builder_type": builder_type,
        "solver_path": solver_path,
        "solver_sha256": solver_sha256,
        "params": dict(params or {}),
        "modules": list(modules or []),
        "generated_by_qwen": bool(generated_by_qwen),
        "safety_status": dict(safety_status or {}),
        "metadata": dict(metadata or {}),
    }


def research_decision(
    candidate_id,
    decision,
    compared_to,
    reason,
    new_incumbent_id=None,
    hard_gates=None,
    deltas=None,
    regressions=None,
    portfolio_eligible=False,
    critic_summary_path="",
):
    return {
        "candidate_id": candidate_id,
        "decision": decision,
        "compared_to": compared_to,
        "new_incumbent_id": new_incumbent_id,
        "reason": reason,
        "hard_gates": dict(hard_gates or {}),
        "deltas": dict(deltas or {}),
        "regressions": list(regressions or []),
        "portfolio_eligible": bool(portfolio_eligible),
        "critic_summary_path": critic_summary_path,
        "created_at": utc_timestamp(),
    }


def empty_memory(run_id, seed_solver):
    return {
        "run_id": run_id,
        "seed_solver": seed_solver,
        "current_incumbent_id": "baseline_0000",
        "incumbent_history": ["baseline_0000"],
        "strategy_stats": {},
        "archived_strategies": [],
        "rejected_patterns": [],
        "open_questions": [],
        "next_planner_context": "",
        "rounds_completed": 0,
        "created_at": utc_timestamp(),
        "updated_at": utc_timestamp(),
    }


def ensure_strategy_stat(memory, family):
    stats = memory.setdefault("strategy_stats", {})
    if family not in stats:
        stats[family] = {
            "attempt_count": 0,
            "promote_count": 0,
            "archive_count": 0,
            "reject_count": 0,
            "plateau_count": 0,
            "last_failure_reason": "",
            "best_target_delta": 0.0,
        }
    return stats[family]

