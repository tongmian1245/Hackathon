"""Promotion policy for candidates."""

from __future__ import print_function

import os
import shutil

from autoresearch_bootstrap.harness.comparator import ObjectiveComparator
from autoresearch_bootstrap.schemas import research_decision, write_json


def hard_gates(evaluation, safety_status, objective_config):
    summary = evaluation.get("summary", {})
    hard_limit = float(objective_config.get("runtime_hard_limit_sec", 10.0))
    soft_limit = float(objective_config.get("runtime_soft_limit_sec", 8.5))
    return {
        "compile_ok": bool(safety_status.get("compiled")),
        "safety_ok": not bool(safety_status.get("dangerous_api")),
        "entrypoint_ok": bool(safety_status.get("entrypoint_ok")),
        "valid_all": bool(summary.get("valid_all")),
        "runtime_ok": float(summary.get("p95_runtime_sec", 0.0)) <= hard_limit,
        "runtime_soft_ok": float(summary.get("p95_runtime_sec", 0.0)) <= soft_limit,
    }


def decide_candidate(candidate, evaluation, incumbent_eval, objective_config, run_dir, incumbent_counter):
    safety = candidate.get("safety_status") or {}
    gates = hard_gates(evaluation, safety, objective_config)
    comparator = ObjectiveComparator(objective_config)
    comparison = comparator.compare(evaluation, incumbent_eval)
    regressions = comparison.get("regressions") or []

    if not all([gates["compile_ok"], gates["safety_ok"], gates["entrypoint_ok"], gates["valid_all"], gates["runtime_ok"]]):
        kind = "reject"
        reason = "hard gate failed: " + ", ".join([k for k, v in gates.items() if not v])
        new_id = None
    elif comparison["is_better"] and comparison["primary_not_regressed"] and not _critical_regression(regressions):
        kind = "promote"
        new_id = "incumbent_%04d" % incumbent_counter
        reason = comparison["reason"]
        _copy_incumbent(candidate["solver_path"], evaluation, run_dir, new_id, reason)
    elif _portfolio_eligible(evaluation, incumbent_eval, regressions):
        kind = "archive"
        new_id = None
        reason = "locally useful or stable but not globally better; " + comparison["reason"]
        _copy_archive(candidate["solver_path"], run_dir, candidate["candidate_id"])
    else:
        kind = "reject"
        new_id = None
        reason = "not better than incumbent; " + comparison["reason"]

    decision = research_decision(
        candidate["candidate_id"],
        kind,
        (incumbent_eval or {}).get("incumbent_id", "baseline_0000"),
        reason,
        new_incumbent_id=new_id,
        hard_gates=gates,
        deltas=_deltas(evaluation, incumbent_eval),
        regressions=regressions,
        portfolio_eligible=(kind in ("promote", "archive")),
    )
    return decision, comparison


def _critical_regression(regressions):
    return any(r == "valid_all" or r.startswith("primary") or r.endswith("_covered") for r in regressions)


def _portfolio_eligible(evaluation, incumbent_eval, regressions):
    summary = evaluation.get("summary", {})
    if not summary.get("valid_all"):
        return False
    if _critical_regression(regressions):
        return False
    if not incumbent_eval:
        return False
    return float(summary.get("avg_expected_accepted_orders", 0.0)) > 0.0


def _deltas(evaluation, incumbent_eval):
    if not incumbent_eval:
        return {}
    c = evaluation.get("summary", {})
    i = incumbent_eval.get("summary", {})
    return {
        "avg_covered_orders": float(c.get("avg_covered_orders", 0.0)) - float(i.get("avg_covered_orders", 0.0)),
        "avg_expected_accepted_orders": float(c.get("avg_expected_accepted_orders", 0.0)) - float(i.get("avg_expected_accepted_orders", 0.0)),
        "avg_score": float(c.get("avg_score", 0.0)) - float(i.get("avg_score", 0.0)),
        "p95_runtime_sec": float(c.get("p95_runtime_sec", 0.0)) - float(i.get("p95_runtime_sec", 0.0)),
    }


def _copy_incumbent(solver_path, evaluation, run_dir, incumbent_id, reason):
    dest_dir = os.path.join(run_dir, "incumbents", incumbent_id)
    os.makedirs(dest_dir, exist_ok=True)
    shutil.copy2(solver_path, os.path.join(dest_dir, "solution.py"))
    _copy_candidate_metadata(solver_path, dest_dir)
    write_json(os.path.join(dest_dir, "evaluation.json"), evaluation)
    with open(os.path.join(dest_dir, "promote_reason.md"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(reason + "\n")


def _copy_archive(solver_path, run_dir, candidate_id):
    dest_dir = os.path.join(run_dir, "archive", "strategies", candidate_id)
    os.makedirs(dest_dir, exist_ok=True)
    shutil.copy2(solver_path, os.path.join(dest_dir, "solution.py"))
    _copy_candidate_metadata(solver_path, dest_dir)


def _copy_candidate_metadata(solver_path, dest_dir):
    source_dir = os.path.dirname(solver_path)
    for name in ("metadata.json", "candidate.json", "safety.json"):
        src = os.path.join(source_dir, name)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(dest_dir, name))
