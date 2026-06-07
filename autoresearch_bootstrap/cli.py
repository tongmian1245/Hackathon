"""Command line interface for the offline AutoResearch Agent."""

from __future__ import print_function

import argparse
import os
import shutil
import sys
import time
import zipfile

from autoresearch_bootstrap.builders.factory import build_candidates
from autoresearch_bootstrap.builders.safety import check_solver
from autoresearch_bootstrap.cases.factory import build_case_suites
from autoresearch_bootstrap.config import ROOT, load_config, resolve_path, workspace_root
from autoresearch_bootstrap.harness.comparator import ObjectiveComparator
from autoresearch_bootstrap.harness.suite import evaluate_solver
from autoresearch_bootstrap.logging_utils import copy_file, file_record, log_event, make_lock, release_lock, sha256_file
from autoresearch_bootstrap.official.seed import copy_seed_solver, locate_official_data, locate_seed_solver
from autoresearch_bootstrap.reports.generator import generate_report
from autoresearch_bootstrap.research.critic import planner_context_from_memory, summarize_candidate, write_critic
from autoresearch_bootstrap.research.memory import init_memory, load_memory, save_memory, update_after_decision
from autoresearch_bootstrap.research.planner import propose_rule_plans
from autoresearch_bootstrap.research.promotion import decide_candidate
from autoresearch_bootstrap.research.qwen_planner import propose_qwen_plans
from autoresearch_bootstrap.research.selector import select_plans
from autoresearch_bootstrap.schemas import read_json, write_json


EXIT_CONFIG = 1
EXIT_INPUT = 2
EXIT_CASES = 3
EXIT_BUILD = 4
EXIT_HARNESS = 5
EXIT_NO_SOLVER = 7


def _run_id(name):
    return "%s_%s" % (time.strftime("%Y%m%d_%H%M%S"), name)


def _run_dir(cfg, run_id=None):
    run_id = run_id or _run_id(cfg["run"].get("name", "run"))
    return os.path.join(workspace_root(cfg), run_id)


def init_run(cfg, run_dir):
    os.makedirs(run_dir, exist_ok=True)
    for name in ["seed", "memory", "rounds", "incumbents", "archive", "final", "reports"]:
        os.makedirs(os.path.join(run_dir, name), exist_ok=True)
    seed_src = locate_seed_solver(ROOT, cfg["official"].get("demo_candidates", []))
    data_path = locate_official_data(ROOT, cfg["official"].get("data_files", []))
    seed_copy = copy_seed_solver(seed_src, run_dir)
    manifest = build_case_suites(data_path, run_dir, cfg, ROOT)
    seed_eval = evaluate_solver(seed_copy, run_dir, "validation", cfg["objective"], output_dir=os.path.join(run_dir, "seed"))
    seed_eval["incumbent_id"] = "baseline_0000"
    baseline_dir = os.path.join(run_dir, "incumbents", "baseline_0000")
    os.makedirs(baseline_dir, exist_ok=True)
    shutil.copy2(seed_copy, os.path.join(baseline_dir, "solution.py"))
    write_json(os.path.join(baseline_dir, "evaluation.json"), seed_eval)
    memory = init_memory(run_dir, os.path.basename(run_dir), file_record(seed_src, ROOT))
    memory["next_planner_context"] = "baseline initialized from official demo"
    save_memory(run_dir, memory)
    state = {
        "run_id": os.path.basename(run_dir),
        "run_dir": run_dir,
        "seed_solver": file_record(seed_src, ROOT),
        "official_data": file_record(data_path, ROOT),
        "case_manifest": os.path.relpath(os.path.join(run_dir, "cases", "manifest.json"), ROOT),
        "current_incumbent_id": "baseline_0000",
        "current_incumbent_solver": os.path.relpath(os.path.join(baseline_dir, "solution.py"), ROOT),
        "current_incumbent_evaluation": os.path.relpath(os.path.join(baseline_dir, "evaluation.json"), ROOT),
        "rounds_completed": 0,
        "manifest": manifest,
    }
    write_json(os.path.join(run_dir, "state.json"), state)
    log_event(run_dir, "init", "initialized run from official demo", payload_path=state["case_manifest"])
    return state


def load_state(run_dir):
    state = read_json(os.path.join(run_dir, "state.json"), default={})
    if not state:
        raise RuntimeError("missing state.json in %s" % run_dir)
    return state


def command_init(args):
    cfg = load_config(args.config)
    run_dir = _run_dir(cfg, args.run_id)
    make_lock(run_dir, force=args.force)
    try:
        state = init_run(cfg, run_dir)
    finally:
        release_lock(run_dir)
    print("RUN_DIR\t%s" % run_dir)
    print("BASELINE\t%s" % state["current_incumbent_solver"])
    return 0


def command_run(args):
    cfg = load_config(args.config)
    _apply_cli_overrides(cfg, args)
    run_dir = args.run_dir or _run_dir(cfg, args.run_id)
    make_lock(run_dir, force=args.force)
    try:
        if not os.path.exists(os.path.join(run_dir, "state.json")):
            state = init_run(cfg, run_dir)
        else:
            state = load_state(run_dir)
        _research_loop(cfg, run_dir, state)
        _finalize(cfg, run_dir, promote_root=args.promote_root)
    finally:
        release_lock(run_dir)
    return 0


def command_resume(args):
    cfg = load_config(args.config)
    _apply_cli_overrides(cfg, args)
    if not args.run_dir:
        raise RuntimeError("resume requires --run-dir")
    make_lock(args.run_dir, force=args.force)
    try:
        state = load_state(args.run_dir)
        _research_loop(cfg, args.run_dir, state)
        _finalize(cfg, args.run_dir, promote_root=args.promote_root)
    finally:
        release_lock(args.run_dir)
    return 0


def _research_loop(cfg, run_dir, state):
    memory = load_memory(run_dir)
    incumbent_solver, incumbent_eval = _current_incumbent(run_dir, state)
    start_round = int(state.get("rounds_completed", 0))
    max_rounds = int(cfg["run"].get("max_rounds", 0))
    loop_start = time.time()
    time_budget_sec = float(cfg["run"].get("time_budget_sec", 0.0) or 0.0)
    deadline_at = loop_start + time_budget_sec if time_budget_sec > 0.0 else None
    state["active_run_config"] = {
        "max_rounds": max_rounds,
        "max_candidates_per_round": int(cfg["run"].get("max_candidates_per_round", 0)),
        "time_budget_sec": time_budget_sec,
        "started_at": loop_start,
    }
    for index in range(start_round, max_rounds):
        if _time_budget_exhausted(deadline_at):
            state["stop_reason"] = "time_budget_exhausted_before_round"
            log_event(run_dir, "time_budget_exhausted", "stopped before next research round", round_index=index + 1)
            break
        round_id = "round_%04d" % (index + 1)
        round_dir = os.path.join(run_dir, "rounds", round_id)
        os.makedirs(round_dir, exist_ok=True)
        write_json(os.path.join(round_dir, "round_status.json"), {"round_id": round_id, "status": "started", "time": time.time()})
        rule_plans = propose_rule_plans(memory, incumbent_eval, cfg, round_id)
        qwen_plans, qwen_status = propose_qwen_plans(memory, incumbent_eval, cfg, round_id) if cfg["planner"].get("mode") in ("hybrid", "qwen") else ([], "disabled")
        plans = select_plans(rule_plans, qwen_plans, memory, cfg)
        if not plans:
            log_event(run_dir, "planner_empty", "no plans available", round_id=round_id)
            break
        promoted_this_round = False
        stopped_by_budget = False
        for plan_index, plan in enumerate(plans):
            if _time_budget_exhausted(deadline_at):
                stopped_by_budget = True
                state["stop_reason"] = "time_budget_exhausted_before_plan"
                log_event(run_dir, "time_budget_exhausted", "stopped before next plan", round_id=round_id, plan_index=plan_index)
                break
            plan["round_id"] = round_id
            plan["budget"]["plan_index"] = plan_index
            plan_dir = os.path.join(round_dir, "plans")
            os.makedirs(plan_dir, exist_ok=True)
            plan_path = os.path.join(plan_dir, "plan_%02d_%s.json" % (plan_index, plan.get("strategy_family", "strategy")))
            plan["plan_path"] = os.path.relpath(plan_path, ROOT)
            write_json(plan_path, plan)
            if plan_index == 0:
                write_json(os.path.join(round_dir, "plan.json"), plan)
            candidates = build_candidates(plan, round_dir, ROOT)
            for candidate in candidates:
                if _time_budget_exhausted(deadline_at):
                    stopped_by_budget = True
                    state["stop_reason"] = "time_budget_exhausted_before_candidate"
                    log_event(run_dir, "time_budget_exhausted", "stopped before next candidate", round_id=round_id, candidate_id=candidate.get("candidate_id"))
                    break
                eval_dir = os.path.join(round_dir, "evaluation", candidate["candidate_id"])
                smoke = evaluate_solver(candidate["solver_path"], run_dir, "smoke", cfg["objective"], output_dir=eval_dir)
                if not smoke["summary"].get("valid_all"):
                    validation = smoke
                else:
                    validation = evaluate_solver(candidate["solver_path"], run_dir, "validation", cfg["objective"], output_dir=eval_dir)
                validation["incumbent_id"] = candidate["candidate_id"]
                decision, comparison = decide_candidate(candidate, validation, incumbent_eval, cfg["objective"], run_dir, len(memory.get("incumbent_history", [])))
                decision["critic_summary_path"] = os.path.relpath(os.path.join(round_dir, "critic.md"), ROOT)
                decision["round_id"] = round_id
                decision["strategy_family"] = plan.get("strategy_family")
                decision["builder_type"] = plan.get("builder_type")
                decision_dir = os.path.join(round_dir, "decisions")
                os.makedirs(decision_dir, exist_ok=True)
                write_json(os.path.join(decision_dir, "%s.json" % candidate["candidate_id"]), decision)
                critic_text = summarize_candidate(plan, validation, decision, comparison)
                write_critic(os.path.join(round_dir, "critic.md"), critic_text)
                memory = update_after_decision(memory, plan, decision, comparison)
                memory["next_planner_context"] = planner_context_from_memory(memory, decision)
                save_memory(run_dir, memory)
                log_event(run_dir, "candidate_decided", decision["decision"], round_id=round_id, candidate_id=candidate["candidate_id"], payload_path=decision["critic_summary_path"])
                if decision["decision"] == "promote":
                    promoted_this_round = True
                    incumbent_id = decision["new_incumbent_id"]
                    incumbent_solver = os.path.join(run_dir, "incumbents", incumbent_id, "solution.py")
                    incumbent_eval = read_json(os.path.join(run_dir, "incumbents", incumbent_id, "evaluation.json"), default=validation)
                    incumbent_eval["incumbent_id"] = incumbent_id
                    state["current_incumbent_id"] = incumbent_id
                    state["current_incumbent_solver"] = os.path.relpath(incumbent_solver, ROOT)
                    state["current_incumbent_evaluation"] = os.path.relpath(os.path.join(run_dir, "incumbents", incumbent_id, "evaluation.json"), ROOT)
            if stopped_by_budget:
                break
        state["rounds_completed"] = index + 1
        memory["rounds_completed"] = index + 1
        save_memory(run_dir, memory)
        write_json(os.path.join(run_dir, "state.json"), state)
        write_json(os.path.join(round_dir, "round_status.json"), {"round_id": round_id, "status": "completed", "promoted": promoted_this_round, "time": time.time(), "qwen_status": qwen_status})
        if stopped_by_budget:
            break
    state["active_run_config"]["elapsed_sec"] = time.time() - loop_start
    write_json(os.path.join(run_dir, "state.json"), state)


def _time_budget_exhausted(deadline_at):
    return deadline_at is not None and time.time() >= deadline_at


def _apply_cli_overrides(cfg, args):
    run_cfg = cfg.setdefault("run", {})
    max_rounds = getattr(args, "max_rounds", None)
    if max_rounds is not None:
        run_cfg["max_rounds"] = int(max_rounds)
    max_candidates = getattr(args, "max_candidates_per_round", None)
    if max_candidates is not None:
        run_cfg["max_candidates_per_round"] = int(max_candidates)
    time_budget_sec = getattr(args, "time_budget_sec", None)
    time_budget_minutes = getattr(args, "time_budget_minutes", None)
    if time_budget_minutes is not None:
        run_cfg["time_budget_sec"] = float(time_budget_minutes) * 60.0
    elif time_budget_sec is not None:
        run_cfg["time_budget_sec"] = float(time_budget_sec)


def _current_incumbent(run_dir, state):
    rel_solver = state.get("current_incumbent_solver")
    rel_eval = state.get("current_incumbent_evaluation")
    solver = rel_solver if os.path.isabs(rel_solver or "") else os.path.join(ROOT, rel_solver or "")
    eval_path = rel_eval if os.path.isabs(rel_eval or "") else os.path.join(ROOT, rel_eval or "")
    evaluation = read_json(eval_path, default={})
    evaluation["incumbent_id"] = state.get("current_incumbent_id", "baseline_0000")
    return solver, evaluation


def _finalize(cfg, run_dir, promote_root=False):
    state = load_state(run_dir)
    final_dir = os.path.join(run_dir, "final")
    os.makedirs(final_dir, exist_ok=True)
    selection = _select_final_solver(cfg, run_dir, state, final_dir)
    solver = selection["solver_path"]
    final_solution = os.path.join(final_dir, "solution.py")
    shutil.copy2(solver, final_solution)
    audit = evaluate_solver(final_solution, run_dir, "audit", cfg["objective"], output_dir=final_dir)
    write_json(os.path.join(final_dir, "final_audit.json"), audit)
    write_json(os.path.join(final_dir, "final_selection.json"), selection)
    zip_path = os.path.join(final_dir, "submission.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(final_solution, "solution.py")
    state.update(
        {
            "final_solution": file_record(final_solution, ROOT),
            "final_submission": file_record(zip_path, ROOT),
            "final_audit": os.path.relpath(os.path.join(final_dir, "final_audit.json"), ROOT),
            "final_selection": os.path.relpath(os.path.join(final_dir, "final_selection.json"), ROOT),
            "final_selected_id": selection.get("candidate_id"),
        }
    )
    write_json(os.path.join(run_dir, "state.json"), state)
    if promote_root:
        shutil.copy2(final_solution, os.path.join(ROOT, "solution.py"))
    report_path, timeline = generate_report(run_dir)
    state["report"] = os.path.relpath(report_path, ROOT)
    state["timeline"] = os.path.relpath(timeline, ROOT)
    write_json(os.path.join(run_dir, "state.json"), state)
    print("RUN_DIR\t%s" % run_dir)
    print("FINAL_SOLUTION\t%s" % state["final_solution"]["path"])
    print("FINAL_SUBMISSION\t%s" % state["final_submission"]["path"])
    print("REPORT\t%s" % state["report"])
    return state


def _select_final_solver(cfg, run_dir, state, final_dir):
    comparator = ObjectiveComparator(cfg["objective"])
    selector_dir = os.path.join(final_dir, "selector")
    os.makedirs(selector_dir, exist_ok=True)
    records = []
    for candidate_id, solver_path in _final_solver_pool(run_dir, state):
        out_dir = os.path.join(selector_dir, candidate_id.replace(":", "_"))
        audit = evaluate_solver(solver_path, run_dir, "audit", cfg["objective"], output_dir=out_dir)
        rank = comparator.rank(audit)
        record = {
            "candidate_id": candidate_id,
            "solver_path": solver_path,
            "solver_relpath": os.path.relpath(solver_path, ROOT),
            "audit_summary": audit.get("summary", {}),
            "rank": rank,
            "metadata": _candidate_metadata(solver_path),
        }
        records.append(record)
    best, guard = _choose_final_record(records, cfg, comparator)
    if best is None:
        solver, _eval = _current_incumbent(run_dir, state)
        best = {
            "candidate_id": state.get("current_incumbent_id", "current_incumbent"),
            "solver_path": solver,
            "solver_relpath": os.path.relpath(solver, ROOT),
            "audit_summary": {},
            "rank": [],
        }
    return {
        "candidate_id": best["candidate_id"],
        "solver_path": best["solver_path"],
        "solver_relpath": best["solver_relpath"],
        "rank": best["rank"],
        "audit_summary": best["audit_summary"],
        "metadata": best.get("metadata", {}),
        "pool_size": len(records),
        "pool": records,
        "online_guard": guard,
        "selection_rule": guard.get(
            "selection_rule",
            "audit ObjectiveComparator over incumbent history, archived strategies, and teacher anchors; teacher online guard before expected floor guard",
        ),
    }


def _choose_final_record(records, cfg, comparator):
    if not records:
        return None, {"enabled": False, "reason": "empty pool"}
    objective = cfg.get("objective") or {}
    valid = [r for r in records if (r.get("audit_summary") or {}).get("valid_all")]
    if not valid:
        return max(records, key=lambda r: tuple(r.get("rank") or [])), {"enabled": False, "reason": "no valid record"}
    max_covered = max(float((r.get("audit_summary") or {}).get("avg_covered_orders", 0.0)) for r in valid)
    covered = [
        r
        for r in valid
        if float((r.get("audit_summary") or {}).get("avg_covered_orders", 0.0)) + 1e-9 >= max_covered
    ]
    teacher_records = _eligible_teacher_records(covered, objective)
    if teacher_records:
        best_teacher = min(
            teacher_records,
            key=lambda r: (
                float((r.get("metadata") or {}).get("teacher_online_average")),
                _teacher_evidence_penalty((r.get("metadata") or {}).get("teacher_evidence_level")),
                -float((r.get("audit_summary") or {}).get("avg_expected_accepted_orders", 0.0)),
                float((r.get("audit_summary") or {}).get("avg_score", 0.0)),
            ),
        )
        metadata = best_teacher.get("metadata") or {}
        return best_teacher, {
            "enabled": True,
            "teacher_online_guard": True,
            "reason": "selected valid teacher anchor with historical online evidence",
            "teacher_id": metadata.get("teacher_id"),
            "teacher_online_average": metadata.get("teacher_online_average"),
            "teacher_evidence_level": metadata.get("teacher_evidence_level"),
            "teacher_submit_role": metadata.get("teacher_submit_role"),
            "max_covered": max_covered,
            "eligible_teacher_count": len(teacher_records),
            "teacher_online_max_average": float(objective.get("teacher_online_max_average", 720.0)),
        }
    max_expected = max(float((r.get("audit_summary") or {}).get("avg_expected_accepted_orders", 0.0)) for r in covered)
    floor_ratio = float(objective.get("final_expected_floor_ratio", 0.94))
    floor_abs = float(objective.get("final_expected_floor_abs", 0.0))
    expected_floor = max(floor_abs, max_expected * floor_ratio)
    guarded = [
        r
        for r in covered
        if float((r.get("audit_summary") or {}).get("avg_expected_accepted_orders", 0.0)) + 1e-9 >= expected_floor
    ]
    pool = guarded or covered
    selector_mode = str(objective.get("final_selector_mode", "utility")).lower()
    score_first_record, score_first_guard = _choose_score_first_record(covered, objective, max_expected)
    if selector_mode in ("risk_score_first", "score_first") and score_first_record is not None:
        guard = {
            "enabled": True,
            "mode": selector_mode,
            "max_covered": max_covered,
            "max_expected": max_expected,
            "expected_floor": expected_floor,
            "floor_ratio": floor_ratio,
            "floor_abs": floor_abs,
            "eligible_after_guard": len(guarded),
            "eligible_before_guard": len(covered),
        }
        guard.update(score_first_guard)
        return score_first_record, guard
    best = max(pool, key=lambda r: tuple(r.get("rank") or comparator.rank({"summary": r.get("audit_summary") or {}})))
    return best, {
        "enabled": True,
        "mode": selector_mode,
        "max_covered": max_covered,
        "max_expected": max_expected,
        "expected_floor": expected_floor,
        "floor_ratio": floor_ratio,
        "floor_abs": floor_abs,
        "eligible_after_guard": len(guarded),
        "eligible_before_guard": len(covered),
    }


def _choose_score_first_record(records, objective, max_expected):
    if not records:
        return None, {"score_first_enabled": False, "reason": "empty covered pool"}
    floor_ratio = float(objective.get("final_score_expected_floor_ratio", objective.get("final_expected_floor_ratio", 0.94)))
    floor_abs = float(objective.get("final_score_expected_floor_abs", objective.get("final_expected_floor_abs", 0.0)))
    expected_floor = max(floor_abs, float(max_expected) * floor_ratio)
    floor_pool = [
        r
        for r in records
        if float((r.get("audit_summary") or {}).get("avg_expected_accepted_orders", 0.0)) + 1e-9 >= expected_floor
    ]
    if not floor_pool:
        return None, {
            "score_first_enabled": True,
            "reason": "no candidate satisfies score-first expected floor",
            "score_first_expected_floor": expected_floor,
            "score_first_floor_ratio": floor_ratio,
            "score_first_floor_abs": floor_abs,
        }

    caps = dict(objective.get("final_score_caps") or {})
    capped_pool = []
    for record in floor_pool:
        summary = record.get("audit_summary") or {}
        per_scenario = summary.get("per_scenario") or {}
        ok = True
        for scenario, cap in caps.items():
            row = per_scenario.get(scenario) or {}
            if float(row.get("avg_score", 0.0)) > float(cap):
                ok = False
                break
        if ok:
            capped_pool.append(record)
    pool = capped_pool or floor_pool

    weights = dict(objective.get("final_risk_score_weights") or {})
    avg_weight = float(objective.get("final_avg_score_weight", 1.0))
    expected_gap_weight = float(objective.get("final_expected_gap_weight", 250.0))
    runtime_weight = float(objective.get("final_runtime_weight", 0.0))

    def key(record):
        summary = record.get("audit_summary") or {}
        per_scenario = summary.get("per_scenario") or {}
        expected = float(summary.get("avg_expected_accepted_orders", 0.0))
        weighted_score = avg_weight * float(summary.get("avg_score", 0.0))
        for scenario, weight in weights.items():
            row = per_scenario.get(scenario) or {}
            weighted_score += float(weight) * float(row.get("avg_score", 0.0))
        weighted_score += expected_gap_weight * max(0.0, float(max_expected) - expected)
        weighted_score += runtime_weight * float(summary.get("p95_runtime_sec", summary.get("avg_runtime_sec", 0.0)))
        return (
            weighted_score,
            float(summary.get("avg_score", 0.0)),
            -expected,
            float(summary.get("avg_runtime_sec", 0.0)),
        )

    best = min(pool, key=key)
    return best, {
        "score_first_enabled": True,
        "score_first_expected_floor": expected_floor,
        "score_first_floor_ratio": floor_ratio,
        "score_first_floor_abs": floor_abs,
        "score_first_floor_count": len(floor_pool),
        "score_first_cap_count": len(capped_pool),
        "score_first_used_cap_pool": bool(capped_pool),
        "score_first_caps": caps,
        "score_first_weights": weights,
        "score_first_avg_weight": avg_weight,
        "score_first_expected_gap_weight": expected_gap_weight,
        "score_first_runtime_weight": runtime_weight,
        "score_first_key": key(best),
        "selection_rule": "score-first final selector over full-coverage pool with expected floor, scenario caps, and risk-row score weights",
    }


def _eligible_teacher_records(records, objective):
    hard_limit = float(objective.get("runtime_hard_limit_sec", 10.0))
    max_online_average = float(objective.get("teacher_online_max_average", 720.0))
    out = []
    for record in records:
        summary = record.get("audit_summary") or {}
        metadata = record.get("metadata") or {}
        online_average = metadata.get("teacher_online_average")
        if online_average is None:
            continue
        if float(online_average) > max_online_average:
            continue
        if float(summary.get("p95_runtime_sec", 0.0)) > hard_limit:
            continue
        out.append(record)
    return out


def _teacher_evidence_penalty(level):
    order = {
        "confirmed_10_rows": 0,
        "aggregate_online_anchor": 1,
        "current_root_candidate": 5,
    }
    return order.get(level or "", 9)


def _final_solver_pool(run_dir, state):
    seen = set()
    memory = load_memory(run_dir)
    ids = list(memory.get("incumbent_history") or [])
    current = state.get("current_incumbent_id")
    if current and current not in ids:
        ids.append(current)
    for incumbent_id in ids:
        path = os.path.join(run_dir, "incumbents", incumbent_id, "solution.py")
        if os.path.exists(path) and path not in seen:
            seen.add(path)
            yield incumbent_id, path
    archive_root = os.path.join(run_dir, "archive", "strategies")
    if os.path.isdir(archive_root):
        for name in sorted(os.listdir(archive_root)):
            path = os.path.join(archive_root, name, "solution.py")
            if os.path.exists(path) and path not in seen:
                seen.add(path)
                yield "archive:%s" % name, path
    rounds_root = os.path.join(run_dir, "rounds")
    if os.path.isdir(rounds_root):
        for round_name in sorted(os.listdir(rounds_root)):
            candidate_root = os.path.join(rounds_root, round_name, "candidates")
            if not os.path.isdir(candidate_root):
                continue
            for candidate_name in sorted(os.listdir(candidate_root)):
                candidate_dir = os.path.join(candidate_root, candidate_name)
                path = os.path.join(candidate_dir, "solution.py")
                metadata = read_json(os.path.join(candidate_dir, "metadata.json"), default={}) or {}
                if metadata.get("builder_type") != "teacher_solver":
                    continue
                if os.path.exists(path) and path not in seen:
                    seen.add(path)
                    yield "round_candidate:%s" % candidate_name, path


def _candidate_metadata(solver_path):
    candidate_dir = os.path.dirname(solver_path)
    metadata = read_json(os.path.join(candidate_dir, "metadata.json"), default={}) or {}
    if metadata:
        return metadata
    candidate = read_json(os.path.join(candidate_dir, "candidate.json"), default={}) or {}
    return candidate.get("metadata") or {}


def command_eval(args):
    cfg = load_config(args.config)
    run_dir = args.run_dir
    if not run_dir:
        run_dir = _run_dir(cfg, "eval_%s" % time.strftime("%Y%m%d_%H%M%S"))
        init_run(cfg, run_dir)
    solver = resolve_path(args.solver, ROOT)
    result = evaluate_solver(solver, run_dir, args.suite, cfg["objective"], output_dir=os.path.join(run_dir, "eval"))
    write_json(os.path.join(run_dir, "eval", "%s_result.json" % args.suite), result)
    print("EVAL\t%s\tvalid=%s\tcovered=%.6f\texpected=%.6f\tscore=%.6f" % (args.suite, result["summary"]["valid_all"], result["summary"]["avg_covered_orders"], result["summary"]["avg_expected_accepted_orders"], result["summary"]["avg_score"]))
    return 0


def command_audit(args):
    args.suite = "audit"
    return command_eval(args)


def command_report(args):
    if not args.run_dir:
        raise RuntimeError("report requires --run-dir")
    report, timeline = generate_report(args.run_dir)
    print("REPORT\t%s" % report)
    print("TIMELINE\t%s" % timeline)
    return 0


def command_package(args):
    cfg = load_config(args.config)
    if not args.run_dir:
        raise RuntimeError("package requires --run-dir")
    _finalize(cfg, args.run_dir, promote_root=args.promote_root)
    return 0


def command_reselect_final(args):
    cfg = load_config(args.config)
    if not args.run_dir:
        raise RuntimeError("reselect-final requires --run-dir")
    state = load_state(args.run_dir)
    final_dir = os.path.join(args.run_dir, "final")
    selection_path = os.path.join(final_dir, "final_selection.json")
    selection = read_json(selection_path, default={})
    records = selection.get("pool") or []
    best, guard = _choose_final_record(records, cfg, ObjectiveComparator(cfg["objective"]))
    if best is None:
        raise RuntimeError("final selection pool is empty")
    solver_rel = best.get("solver_relpath") or best.get("solver_path")
    solver = solver_rel if os.path.isabs(solver_rel or "") else os.path.join(ROOT, solver_rel or "")
    if not os.path.exists(solver):
        raise RuntimeError("selected solver missing: %s" % solver)
    final_solution = os.path.join(final_dir, "solution.py")
    shutil.copy2(solver, final_solution)
    audit = evaluate_solver(final_solution, args.run_dir, "audit", cfg["objective"], output_dir=final_dir)
    write_json(os.path.join(final_dir, "final_audit.json"), audit)
    zip_path = os.path.join(final_dir, "submission.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(final_solution, "solution.py")
    selection.update(
        {
            "candidate_id": best.get("candidate_id"),
            "solver_path": best.get("solver_path"),
            "solver_relpath": best.get("solver_relpath"),
            "rank": best.get("rank"),
            "audit_summary": best.get("audit_summary"),
            "metadata": best.get("metadata", {}),
            "online_guard": guard,
            "selection_rule": guard.get("selection_rule", "reuse audited pool; teacher online guard before expected floor guard"),
        }
    )
    write_json(selection_path, selection)
    state.update(
        {
            "final_solution": file_record(final_solution, ROOT),
            "final_submission": file_record(zip_path, ROOT),
            "final_audit": os.path.relpath(os.path.join(final_dir, "final_audit.json"), ROOT),
            "final_selection": os.path.relpath(selection_path, ROOT),
            "final_selected_id": best.get("candidate_id"),
        }
    )
    write_json(os.path.join(args.run_dir, "state.json"), state)
    report_path, timeline = generate_report(args.run_dir)
    state["report"] = os.path.relpath(report_path, ROOT)
    state["timeline"] = os.path.relpath(timeline, ROOT)
    write_json(os.path.join(args.run_dir, "state.json"), state)
    print("FINAL_SELECTED\t%s" % best.get("candidate_id"))
    print("FINAL_SOLUTION\t%s" % state["final_solution"]["path"])
    print("FINAL_SUBMISSION\t%s" % state["final_submission"]["path"])
    print(
        "FINAL_AUDIT\tvalid=%s\tcovered=%.6f\texpected=%.6f\tscore=%.6f"
        % (
            audit["summary"]["valid_all"],
            audit["summary"]["avg_covered_orders"],
            audit["summary"]["avg_expected_accepted_orders"],
            audit["summary"]["avg_score"],
        )
    )
    return 0


def command_inspect(args):
    if not args.run_dir:
        raise RuntimeError("inspect requires --run-dir")
    state = load_state(args.run_dir)
    memory = load_memory(args.run_dir)
    print("RUN_ID\t%s" % state.get("run_id"))
    print("CURRENT_INCUMBENT\t%s" % memory.get("current_incumbent_id"))
    print("HISTORY\t%s" % " -> ".join(memory.get("incumbent_history", [])))
    for family, stat in sorted((memory.get("strategy_stats") or {}).items()):
        print("STRATEGY\t%s\tattempt=%s\tpromote=%s\tarchive=%s\treject=%s" % (family, stat.get("attempt_count"), stat.get("promote_count"), stat.get("archive_count"), stat.get("reject_count")))
    return 0


def command_verify_final(args):
    cfg = load_config(args.config)
    if not args.run_dir:
        raise RuntimeError("verify-final requires --run-dir")
    run_dir = resolve_path(args.run_dir, ROOT)
    state = load_state(run_dir)
    final_solution = _state_path(state.get("final_solution", {}).get("path") or os.path.join(args.run_dir, "final", "solution.py"))
    final_submission = _state_path(state.get("final_submission", {}).get("path") or os.path.join(args.run_dir, "final", "submission.zip"))
    final_selection = read_json(_state_path(state.get("final_selection") or os.path.join(run_dir, "final", "final_selection.json")), default={}) or {}
    final_audit = read_json(_state_path(state.get("final_audit") or os.path.join(run_dir, "final", "final_audit.json")), default={}) or {}
    errors = []
    submission_names = []

    if not os.path.exists(final_solution):
        errors.append("missing final solution: %s" % final_solution)
    if not os.path.exists(final_submission):
        errors.append("missing final submission: %s" % final_submission)
    if not final_selection:
        errors.append("missing final selection")
    if not final_audit:
        errors.append("missing final audit")

    safety = {}
    if os.path.exists(final_solution):
        safety = check_solver(final_solution)
        if not safety.get("compiled"):
            errors.append("final solution does not compile")
        if safety.get("dangerous_api"):
            errors.append("final solution uses forbidden API: %s" % ",".join(safety.get("errors") or []))
        if not safety.get("entrypoint_ok"):
            errors.append("final solution missing solve entrypoint")

    if os.path.exists(final_submission):
        try:
            with zipfile.ZipFile(final_submission, "r") as zf:
                submission_names = zf.namelist()
            if submission_names != ["solution.py"]:
                errors.append("submission.zip must contain only solution.py, got %s" % submission_names)
        except zipfile.BadZipFile:
            errors.append("submission.zip is not a valid zip")

    summary = final_audit.get("summary") or {}
    hard_limit = float(cfg["objective"].get("runtime_hard_limit_sec", 10.0))
    if summary:
        if not summary.get("valid_all"):
            errors.append("final audit is not valid_all")
        if float(summary.get("p95_runtime_sec", 0.0)) > hard_limit:
            errors.append("final p95 runtime exceeds hard limit %.3f" % hard_limit)

    metadata = final_selection.get("metadata") or {}
    if metadata.get("builder_type") in ("teacher_solver", "teacher_remix"):
        source_path = metadata.get("teacher_source_path") or os.path.join(ROOT, metadata.get("teacher_source_relpath", ""))
        expected_hash = metadata.get("candidate_hash")
        if source_path and os.path.exists(source_path) and os.path.exists(final_solution):
            source_hash = sha256_file(source_path)
            final_hash = sha256_file(final_solution)
            if metadata.get("builder_type") == "teacher_solver" and source_hash != final_hash:
                errors.append("teacher source hash mismatch: source=%s final=%s" % (source_hash, final_hash))
            if metadata.get("builder_type") == "teacher_remix":
                source_expected = metadata.get("teacher_remix_source_hash")
                if source_expected and source_hash != str(source_expected).upper():
                    errors.append("teacher remix source hash mismatch: metadata=%s source=%s" % (source_expected, source_hash))
                if source_hash == final_hash:
                    errors.append("teacher remix final hash must differ from source hash")
                if not metadata.get("teacher_remix_transformations"):
                    errors.append("teacher remix missing transformation log")
            if expected_hash and final_hash != str(expected_hash).upper():
                errors.append("metadata candidate_hash mismatch: metadata=%s final=%s" % (expected_hash, final_hash))
        online_average = metadata.get("teacher_online_average")
        if online_average is not None and float(online_average) > float(cfg["objective"].get("teacher_online_max_average", 720.0)):
            errors.append("teacher online average exceeds configured ceiling")
        guard = final_selection.get("online_guard") or {}
        if online_average is not None and not guard.get("teacher_online_guard"):
            errors.append("teacher final selected without teacher_online_guard")

    verification = {
        "status": "fail" if errors else "ok",
        "errors": errors,
        "final_solution": file_record(final_solution, ROOT),
        "final_submission": file_record(final_submission, ROOT),
        "submission_names": submission_names,
        "safety": safety,
        "audit_summary": summary,
        "selection": {
            "candidate_id": final_selection.get("candidate_id"),
            "selection_rule": final_selection.get("selection_rule"),
            "online_guard": final_selection.get("online_guard") or {},
            "metadata": metadata,
        },
        "checks": {
            "solution_exists": os.path.exists(final_solution),
            "submission_exists": os.path.exists(final_submission),
            "submission_only_solution_py": submission_names == ["solution.py"],
            "audit_valid_all": bool(summary.get("valid_all")) if summary else False,
            "runtime_under_hard_limit": float(summary.get("p95_runtime_sec", 0.0)) <= hard_limit if summary else False,
            "safety_compiled": bool(safety.get("compiled")),
            "safety_entrypoint_ok": bool(safety.get("entrypoint_ok")),
            "safety_no_dangerous_api": not bool(safety.get("dangerous_api")),
        },
    }
    verification_path = os.path.join(run_dir, "final", "verification.json")
    write_json(verification_path, verification)
    state["final_verification"] = os.path.relpath(verification_path, ROOT)
    write_json(os.path.join(run_dir, "state.json"), state)

    if errors:
        for error in errors:
            print("VERIFY_FAIL\t%s" % error)
        print("VERIFY_ARTIFACT\t%s" % os.path.relpath(verification_path, ROOT))
        return EXIT_HARNESS

    print("VERIFY_OK\tfinal solution and submission are self-consistent")
    print("FINAL_SOLUTION\t%s" % os.path.relpath(final_solution, ROOT))
    print("FINAL_SUBMISSION\t%s" % os.path.relpath(final_submission, ROOT))
    print(
        "FINAL_AUDIT\tvalid=%s\tcovered=%.6f\texpected=%.6f\tscore=%.6f\tp95=%.6f"
        % (
            summary.get("valid_all"),
            float(summary.get("avg_covered_orders", 0.0)),
            float(summary.get("avg_expected_accepted_orders", 0.0)),
            float(summary.get("avg_score", 0.0)),
            float(summary.get("p95_runtime_sec", 0.0)),
        )
    )
    if metadata.get("builder_type") == "teacher_solver":
        print(
            "TEACHER\tid=%s\tonline_average=%s\tevidence=%s\thash=%s"
            % (
                metadata.get("teacher_id"),
                metadata.get("teacher_online_average"),
                metadata.get("teacher_evidence_level"),
                metadata.get("candidate_hash"),
            )
        )
    print("VERIFY_ARTIFACT\t%s" % os.path.relpath(verification_path, ROOT))
    return 0


def _state_path(path):
    if not path:
        return path
    if os.path.isabs(path):
        return path
    return os.path.join(ROOT, path)


def build_parser():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command")
    for name in ["init", "run", "resume", "eval", "audit", "report", "package", "reselect-final", "inspect", "verify-final"]:
        p = sub.add_parser(name)
        p.add_argument("--config", default=os.path.join("autoresearch_bootstrap", "configs", "standard.json"))
        p.add_argument("--run-dir", default="")
        p.add_argument("--run-id", default="")
        p.add_argument("--force", action="store_true")
        p.add_argument("--promote-root", action="store_true")
        if name in ("run", "resume"):
            p.add_argument("--max-rounds", type=int, default=None, help="override run.max_rounds for this AutoResearch invocation")
            p.add_argument("--max-candidates-per-round", type=int, default=None, help="override run.max_candidates_per_round for this invocation")
            p.add_argument("--time-budget-sec", type=float, default=None, help="stop research after this many seconds and finalize current best")
            p.add_argument("--time-budget-minutes", type=float, default=None, help="stop research after this many minutes and finalize current best")
        if name in ("eval", "audit"):
            p.add_argument("--solver", required=True)
            p.add_argument("--suite", default="validation")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        args.command = "run"
    try:
        if args.command == "init":
            return command_init(args)
        if args.command == "run":
            return command_run(args)
        if args.command == "resume":
            return command_resume(args)
        if args.command == "eval":
            return command_eval(args)
        if args.command == "audit":
            return command_audit(args)
        if args.command == "report":
            return command_report(args)
        if args.command == "package":
            return command_package(args)
        if args.command == "reselect-final":
            return command_reselect_final(args)
        if args.command == "inspect":
            return command_inspect(args)
        if args.command == "verify-final":
            return command_verify_final(args)
        raise RuntimeError("unknown command: %s" % args.command)
    except FileNotFoundError as exc:
        print("ERROR\t%s" % exc)
        return EXIT_INPUT
    except RuntimeError as exc:
        print("ERROR\t%s" % exc)
        return EXIT_CONFIG


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
