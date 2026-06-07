"""Candidate builder factory."""

from __future__ import print_function

import hashlib
import json
import os
import shutil

from autoresearch_bootstrap.builders.render import render_solver, safe_name
from autoresearch_bootstrap.builders.safety import check_solver
from autoresearch_bootstrap.logging_utils import sha256_file
from autoresearch_bootstrap.research.teacher_solvers import get_teacher_solver, resolve_teacher_source
from autoresearch_bootstrap.schemas import candidate_solver, write_json


def build_candidates(plan, round_dir, root):
    key = json.dumps({"family": plan.get("strategy_family"), "params": plan.get("params")}, sort_keys=True)
    short = hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]
    candidate_dir = os.path.join(round_dir, "candidates", "%s_%s_%s" % (plan["round_id"], safe_name(plan.get("strategy_family")), short))
    if plan.get("builder_type") == "teacher_solver":
        if not (plan.get("params") or {}).get("allow_teacher_code_anchor"):
            raise RuntimeError("teacher_solver code copying is disabled; use idea-guided portfolio plans instead")
        solver_path, teacher_metadata = _copy_teacher_solver(plan, candidate_dir, root)
    elif plan.get("builder_type") == "teacher_remix":
        if not (plan.get("params") or {}).get("allow_teacher_template_remix"):
            raise RuntimeError("teacher_remix is disabled; set params.allow_teacher_template_remix=true")
        solver_path, teacher_metadata = _remix_teacher_solver(plan, candidate_dir, root)
    else:
        solver_path = render_solver(plan, candidate_dir)
        teacher_metadata = {}
    safety = check_solver(solver_path)
    metadata = {
        "candidate_id": os.path.basename(candidate_dir),
        "parent_incumbent_id": plan.get("parent_incumbent_id"),
        "strategy_family": plan.get("strategy_family"),
        "builder_type": plan.get("builder_type"),
        "change_summary": plan.get("hypothesis"),
        "generation_reason": plan.get("expected_improvement"),
        "qwen_used": plan.get("planner_source") == "qwen",
        "plan_path": plan.get("plan_path", ""),
        "candidate_hash": sha256_file(solver_path),
    }
    metadata.update(teacher_metadata)
    record = candidate_solver(
        candidate_id=metadata["candidate_id"],
        round_id=plan["round_id"],
        parent_incumbent_id=plan.get("parent_incumbent_id"),
        source=_candidate_source(plan),
        strategy_family=plan.get("strategy_family"),
        builder_type=plan.get("builder_type"),
        solver_path=solver_path,
        solver_sha256=metadata["candidate_hash"],
        params=plan.get("params"),
        modules=plan.get("modules"),
        generated_by_qwen=plan.get("planner_source") == "qwen",
        safety_status=safety,
        metadata=metadata,
    )
    write_json(os.path.join(candidate_dir, "metadata.json"), metadata)
    write_json(os.path.join(candidate_dir, "safety.json"), safety)
    write_json(os.path.join(candidate_dir, "candidate.json"), record)
    return [record]


def _candidate_source(plan):
    if plan.get("builder_type") == "teacher_solver":
        return "teacher_solver"
    if plan.get("planner_source") == "qwen":
        return "qwen_generated"
    return "template"


def _copy_teacher_solver(plan, candidate_dir, root):
    teacher_id = (plan.get("params") or {}).get("teacher_id")
    if not teacher_id:
        raise RuntimeError("teacher_solver plan missing params.teacher_id")
    teacher = get_teacher_solver(teacher_id)
    source_path = resolve_teacher_source(root, teacher_id)
    if not os.path.exists(source_path):
        raise RuntimeError("teacher solver source missing: %s" % source_path)
    os.makedirs(candidate_dir, exist_ok=True)
    solver_path = os.path.join(candidate_dir, "solution.py")
    shutil.copy2(source_path, solver_path)
    teacher_metadata = {
        "teacher_id": teacher_id,
        "teacher_source_relpath": teacher.get("source_relpath"),
        "teacher_source_path": source_path,
        "teacher_online_average": teacher.get("reported_online_average"),
        "teacher_evidence_level": teacher.get("evidence_level"),
        "teacher_evidence_note": teacher.get("evidence_note"),
        "teacher_submit_role": teacher.get("submit_role"),
        "teacher_pure_algorithm": teacher.get("pure_algorithm"),
        "teacher_risk": teacher.get("risk"),
        "teacher_lessons": teacher.get("lessons", []),
    }
    return solver_path, teacher_metadata


def _remix_teacher_solver(plan, candidate_dir, root):
    params = plan.get("params") or {}
    teacher_id = params.get("teacher_id")
    if not teacher_id:
        raise RuntimeError("teacher_remix plan missing params.teacher_id")
    teacher = get_teacher_solver(teacher_id)
    if not teacher.get("pure_algorithm") and not params.get("allow_non_pure_teacher_remix", False):
        raise RuntimeError("teacher_remix refuses non-pure teacher source: %s" % teacher_id)
    source_path = resolve_teacher_source(root, teacher_id)
    if not os.path.exists(source_path):
        raise RuntimeError("teacher source missing: %s" % source_path)
    with open(source_path, "r", encoding="utf-8") as handle:
        source = handle.read()
    remix_name = params.get("remix_name") or plan.get("strategy_family") or "teacher_remix"
    replacements = _teacher_remix_replacements(params)
    transformed = source
    applied = []
    for key, pair in replacements:
        old, new = pair
        if old not in transformed:
            raise RuntimeError("teacher_remix anchor missing for %s" % key)
        transformed = transformed.replace(old, new, 1)
        applied.append({"anchor": key, "old": old, "new": new})
    header = (
        "# AutoResearch teacher template remix\n"
        "# source_teacher: %s\n"
        "# remix_name: %s\n"
        "# This file is generated by exact whitelist transformations, not copied as-is.\n"
    ) % (teacher_id, remix_name)
    transformed = header + transformed
    if transformed == source:
        raise RuntimeError("teacher_remix produced identical source")
    os.makedirs(candidate_dir, exist_ok=True)
    solver_path = os.path.join(candidate_dir, "solution.py")
    with open(solver_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(transformed)
    teacher_metadata = {
        "teacher_id": teacher_id,
        "teacher_source_relpath": teacher.get("source_relpath"),
        "teacher_source_path": source_path,
        "teacher_online_average": teacher.get("reported_online_average"),
        "teacher_evidence_level": teacher.get("evidence_level"),
        "teacher_evidence_note": teacher.get("evidence_note"),
        "teacher_submit_role": teacher.get("submit_role"),
        "teacher_pure_algorithm": teacher.get("pure_algorithm"),
        "teacher_risk": teacher.get("risk"),
        "teacher_lessons": teacher.get("lessons", []),
        "teacher_remix": True,
        "teacher_remix_name": remix_name,
        "teacher_remix_source_hash": sha256_file(source_path),
        "teacher_remix_transformations": applied,
    }
    return solver_path, teacher_metadata


def _teacher_remix_replacements(params):
    profile = str(params.get("remix_profile") or "fast_guard")
    table = {
        "fast_guard": [
            (
                "portfolio_deadline",
                (
                    "portfolio_deadline = max(deadline, start_time + (9.72 if task_count == 40 else 9.35))",
                    "portfolio_deadline = max(deadline, start_time + (9.55 if task_count == 40 else 9.20))",
                ),
            ),
            (
                "time_limit_default",
                (
                    "\treturn 7.0\n",
                    "\treturn 7.35\n",
                ),
            ),
        ],
        "hn_reserve030": [
            (
                "strong_high_noise_threshold",
                (
                    "strong_high_noise_case = task_count == 30 and score_sd > 19.5 and not low_will_case",
                    "strong_high_noise_case = task_count == 30 and score_sd > 19.2 and not low_will_case",
                ),
            ),
            (
                "high_noise_reserve",
                (
                    "reserve = (0.35 if score_sd < 20.2 else 0.45) if strong_high_noise_case else 0.0",
                    "reserve = (0.30 if score_sd < 20.2 else 0.40) if strong_high_noise_case else 0.0",
                ),
            ),
        ],
        "hn_reserve045": [
            (
                "strong_high_noise_threshold",
                (
                    "strong_high_noise_case = task_count == 30 and score_sd > 19.5 and not low_will_case",
                    "strong_high_noise_case = task_count == 30 and score_sd > 20.0 and not low_will_case",
                ),
            ),
            (
                "high_noise_reserve",
                (
                    "reserve = (0.35 if score_sd < 20.2 else 0.45) if strong_high_noise_case else 0.0",
                    "reserve = (0.45 if score_sd < 20.2 else 0.55) if strong_high_noise_case else 0.0",
                ),
            ),
        ],
        "lowwill_gate044": [
            (
                "low_will_threshold",
                (
                    "low_will_case = avg_w < 0.46",
                    "low_will_case = avg_w < 0.44",
                ),
            ),
            (
                "portfolio_deadline",
                (
                    "portfolio_deadline = max(deadline, start_time + (9.72 if task_count == 40 else 9.35))",
                    "portfolio_deadline = max(deadline, start_time + (9.65 if task_count == 40 else 9.30))",
                ),
            ),
        ],
        "price_iter520": [
            (
                "price_iter_limit",
                (
                    "iter_limit = 640 if task_count == 30 else 1000000000",
                    "iter_limit = 520 if task_count == 30 else 1000000000",
                ),
            ),
            (
                "price_step_decay",
                (
                    "step = 1.0 / (1.0 + 0.035 * iteration)",
                    "step = 1.0 / (1.0 + 0.040 * iteration)",
                ),
            ),
        ],
    }
    if profile not in table:
        raise RuntimeError("unknown teacher_remix profile: %s" % profile)
    return table[profile]
