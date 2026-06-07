"""Persistent research memory."""

from __future__ import print_function

import os
import time

from autoresearch_bootstrap.schemas import empty_memory, ensure_strategy_stat, read_json, write_json
from autoresearch_bootstrap.research.prior_experience import experience_context


def memory_path(run_dir):
    return os.path.join(run_dir, "memory", "research_memory.json")


def load_memory(run_dir):
    return read_json(memory_path(run_dir), default={})


def init_memory(run_dir, run_id, seed_solver):
    memory = empty_memory(run_id, seed_solver)
    memory["prior_experience"] = experience_context()
    save_memory(run_dir, memory)
    return memory


def save_memory(run_dir, memory):
    memory["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    write_json(memory_path(run_dir), memory)


def update_after_decision(memory, plan, decision, comparison=None):
    family = plan.get("strategy_family", "unknown")
    stat = ensure_strategy_stat(memory, family)
    stat["attempt_count"] += 1
    kind = decision.get("decision")
    if kind == "promote":
        stat["promote_count"] += 1
        stat["plateau_count"] = 0
        new_id = decision.get("new_incumbent_id")
        if new_id:
            memory["current_incumbent_id"] = new_id
            if new_id not in memory["incumbent_history"]:
                memory["incumbent_history"].append(new_id)
    elif kind == "archive":
        stat["archive_count"] += 1
        stat["plateau_count"] += 1
        sid = plan.get("strategy_family")
        if sid and sid not in memory["archived_strategies"]:
            memory["archived_strategies"].append(sid)
    else:
        stat["reject_count"] += 1
        stat["plateau_count"] += 1
        reason = decision.get("reason", "")
        stat["last_failure_reason"] = reason[:200]
        if family not in memory["rejected_patterns"]:
            memory["rejected_patterns"].append(family)
    if comparison:
        delta = _expected_delta(comparison)
        stat["best_target_delta"] = max(float(stat.get("best_target_delta", 0.0)), delta)
    memory["decisions_completed"] = int(memory.get("decisions_completed", 0)) + 1
    return memory


def _expected_delta(comparison):
    before = comparison.get("rank_before") or [0, 0, 0]
    after = comparison.get("rank_after") or [0, 0, 0]
    try:
        return float(after[3]) - float(before[3])
    except (TypeError, ValueError, IndexError):
        return 0.0
