"""Historical strong solvers distilled into idea-only strategy cards.

The Agent may read these records as research memory, but the default planner
does not copy their code into candidates. The source path is kept only for audit
and benchmark traceability.
"""

from __future__ import print_function

import copy
import os


REFERENCE_SOLVERS = {
    "teacher_v216_v177_anchor": {
        "teacher_id": "teacher_v216_v177_anchor",
        "source_relpath": "experiments/candidates/solver_v216_restore_v177_online_anchor.py",
        "reported_online_average": 705.79,
        "evidence_level": "aggregate_online_anchor",
        "evidence_note": "User-reported best observed v177/v216 aggregate average; no full 10-row table.",
        "submit_role": "primary_anchor",
        "pure_algorithm": True,
        "risk": "Aggregate-only signal may include online variance; keep v125 as confirmed backup.",
        "modules": [
            "portfolio_singleton_local_search",
            "scarce_beam",
            "weighted_acceptor",
            "pair_block_reoptimize",
            "destroy_repair",
            "alns_search",
            "highnoise_score_sd_gate",
            "price_subset_recombine",
        ],
        "lessons": [
            "Start from the v177 pure-algorithm trunk instead of weak greedy templates.",
            "Use case-shape gates before expensive local search.",
            "Treat high-noise and scarce-courier rows as separate branches.",
        ],
    },
    "teacher_v125_confirmed_best": {
        "teacher_id": "teacher_v125_confirmed_best",
        "source_relpath": "experiments/candidates/solver_v125_general_scarce_beam.py",
        "reported_online_average": 706.11,
        "evidence_level": "confirmed_10_rows",
        "evidence_note": "User-provided full online feedback; best confirmed 10-row baseline in local log.",
        "submit_role": "confirmed_backup",
        "pure_algorithm": False,
        "risk": "Contains a public large301 cache branch; use as evidence-backed fallback, not the cleanest anchor.",
        "modules": [
            "portfolio_singleton_local_search",
            "scarce_beam",
            "general_scarce_beam",
            "weighted_acceptor",
            "pair_block_reoptimize",
            "price_subset_recombine",
        ],
        "lessons": [
            "Confirmed online score beats local proxy-only candidates.",
            "Scarce generalization helped preserve coverage and score on hard shapes.",
            "Per-row online evidence should outrank local average-only proxy movement.",
        ],
    },
    "teacher_v255_current_trunk": {
        "teacher_id": "teacher_v255_current_trunk",
        "source_relpath": "experiments/candidates/solver_v255_strong_hn_price_stop120.py",
        "reported_online_average": None,
        "evidence_level": "current_root_candidate",
        "evidence_note": "Current root-family strong high-noise timing candidate; kept for exploration only.",
        "submit_role": "exploration_anchor",
        "pure_algorithm": True,
        "risk": "Unconfirmed online relative to v216/v125; should not displace confirmed anchors without feedback.",
        "modules": [
            "portfolio_singleton_local_search",
            "scarce_beam",
            "strong_highnoise_gate",
            "price_stop120",
            "pair_block_reoptimize",
        ],
        "lessons": [
            "Narrow timing changes can help one high-noise row but need full-row guardrails.",
            "Do not promote current-root variants solely on local hardcase proxy score.",
        ],
    },
}


def teacher_solver_ids():
    return list(REFERENCE_SOLVERS.keys())


def get_teacher_solver(teacher_id):
    teacher = REFERENCE_SOLVERS.get(teacher_id)
    if teacher is None:
        raise KeyError("unknown teacher solver: %s" % teacher_id)
    return copy.deepcopy(teacher)


def resolve_teacher_source(root, teacher_id):
    teacher = get_teacher_solver(teacher_id)
    return os.path.abspath(os.path.join(root, teacher["source_relpath"]))


def teacher_plans():
    """Return idea-guided plans derived from reference solvers.

    These plans use normal builders. They intentionally do not use
    builder_type=teacher_solver, so they cannot become direct code copies.
    """
    return teacher_idea_plans()


def teacher_code_anchor_plans(cfg=None):
    """Return auditable code-template anchors when explicitly enabled.

    This is different from the default idea-card path. A code anchor is a
    historical solver template copied into the candidate pool with metadata, so
    the Agent can benchmark against a known strong trunk and decide whether to
    keep, archive, or reject it. By default only pure-algorithm anchors are
    eligible; non-pure anchors such as public-cache experiments require an
    explicit config opt-in.
    """
    builder_cfg = (cfg or {}).get("builder") or {}
    if not builder_cfg.get("allow_teacher_code_anchors", False):
        return []
    allow_non_pure = bool(builder_cfg.get("allow_non_pure_teacher_code_anchors", False))
    ids = list(builder_cfg.get("teacher_code_anchor_ids") or [
        "teacher_v216_v177_anchor",
        "teacher_v255_current_trunk",
    ])
    plans = []
    for teacher_id in ids:
        teacher = get_teacher_solver(teacher_id)
        if not teacher.get("pure_algorithm") and not allow_non_pure:
            continue
        plans.append(
            {
                "name": "code_anchor_%s" % teacher_id,
                "strategy_family": "code_anchor_%s" % teacher_id,
                "builder_type": "teacher_solver",
                "hypothesis": (
                    "Use historical solver %s as an audited code-template anchor, then let the harness decide "
                    "whether it should beat generated candidates." % teacher_id
                ),
                "target_scenarios": ["all_online_rows", "audit"],
                "params": {
                    "teacher_id": teacher_id,
                    "allow_teacher_code_anchor": True,
                    "template_anchor_policy": "explicit_config_only",
                },
                "modules": teacher.get("modules", []),
                "expected_improvement": (
                    "Add a known strong pure-algorithm template to the AutoResearch candidate pool so the system "
                    "can bootstrap from demo toward the historical 706-class route instead of relying only on weak generated templates."
                ),
                "risk": teacher.get("risk", ""),
                "fallback": "Reject if safety or audit fails; otherwise keep metadata and compare with generated candidates.",
            }
        )
    return plans


def teacher_template_remix_plans(cfg=None):
    """Return generated solver candidates derived from historical templates.

    Unlike `teacher_code_anchor_plans`, these plans do not copy the source
    solver as-is. The builder applies exact, audited whitelist replacements to
    produce a new source file and hash.
    """
    builder_cfg = (cfg or {}).get("builder") or {}
    if not builder_cfg.get("allow_teacher_template_remix", False):
        return []
    teacher_id = builder_cfg.get("teacher_remix_teacher_id") or "teacher_v216_v177_anchor"
    teacher = get_teacher_solver(teacher_id)
    if not teacher.get("pure_algorithm") and not builder_cfg.get("allow_non_pure_teacher_remix", False):
        return []
    profiles = list(builder_cfg.get("teacher_remix_profiles") or ["fast_guard", "hn_reserve030", "price_iter520"])
    plans = []
    for profile in profiles:
        plans.append(
            {
                "name": "remix_%s_%s" % (teacher_id, profile),
                "strategy_family": "remix_%s_%s" % (teacher_id, profile),
                "builder_type": "teacher_remix",
                "hypothesis": (
                    "Generate a new solver by applying the %s whitelist remix to historical template %s." %
                    (profile, teacher_id)
                ),
                "target_scenarios": ["all_online_rows", "audit"],
                "params": {
                    "teacher_id": teacher_id,
                    "allow_teacher_template_remix": True,
                    "remix_profile": profile,
                    "remix_name": "remix_%s_%s" % (teacher_id, profile),
                },
                "modules": teacher.get("modules", []) + ["template_remix:%s" % profile],
                "expected_improvement": (
                    "Use the historical solver as a structural template, but produce a new auditable candidate "
                    "through exact parameter and branch-threshold transformations."
                ),
                "risk": "Small template changes can still regress online rows; keep source hash and transformation log.",
                "fallback": "Reject if safety/audit fails; compare with direct template anchor and generated candidates.",
            }
        )
    return plans


def teacher_idea_plans():
    plans = []
    plans.append(_idea_plan(
        "idea_v216_feature_gated_portfolio",
        "teacher_v216_v177_anchor",
        "Rebuild the v216/v177 lesson as a generated feature-gated portfolio, not a copied solver.",
        {
            "portfolio": True,
            "allow_bundles": True,
            "backup_limit": 1,
            "augment_backups": True,
            "extra_backup_limit": 2,
            "search_mode": "beam",
            "beam_width": 180,
            "beam_pool_limit": 360,
            "coverage_weight": 1400,
            "expected_weight": 760,
            "backup_expected_weight": 760,
            "score_weight": 2.2,
            "backup_score_weight": 2.6,
            "selection_score_scale": 250,
            "beam_score_scale": 250,
            "bundle_bonus": 150,
            "codex_profile": "acceptance_beam",
            "idea_reference": "teacher_v216_v177_anchor",
        },
        ["portfolio", "beam_set_packing", "backup_augmentation", "score_sd_gate", "scarce_branch", "time_guard"],
        ["high_score_noise", "online_public_rows", "audit"],
    ))
    plans.append(_idea_plan(
        "idea_v125_scarce_bundle_rebuild",
        "teacher_v125_confirmed_best",
        "Use v125 as an idea card for scarce-courier bundle-first generation without copying its code.",
        {
            "portfolio": True,
            "allow_bundles": True,
            "backup_limit": 1,
            "search_mode": "beam",
            "beam_width": 150,
            "beam_pool_limit": 320,
            "coverage_weight": 1450,
            "expected_weight": 260,
            "score_weight": 2.6,
            "bundle_bonus": 340,
            "codex_profile": "scarce_bundle_single",
            "idea_reference": "teacher_v125_confirmed_best",
        },
        ["portfolio", "scarce_bundle_single", "score_aware"],
        ["rider_scarce", "scarce_couriers", "audit"],
    ))
    plans.append(_idea_plan(
        "idea_lowwill_guarded_backup",
        "teacher_v216_v177_anchor",
        "Apply the historical lesson that multi-rider backup must be narrowly gated by low willingness.",
        {
            "portfolio": True,
            "allow_bundles": True,
            "backup_limit": 1,
            "augment_backups": True,
            "extra_backup_limit": 2,
            "coverage_weight": 1350,
            "expected_weight": 760,
            "backup_expected_weight": 780,
            "score_weight": 2.0,
            "backup_score_weight": 2.8,
            "selection_score_scale": 260,
            "beam_score_scale": 260,
            "will_weight": 150,
            "codex_profile": "lowwill_gated_multi",
            "idea_reference": "teacher_v216_v177_anchor",
        },
        ["portfolio", "lowwill_gate", "backup_guard"],
        ["low_willingness", "audit"],
    ))
    plans.append(_idea_plan(
        "idea_large_score_first",
        "teacher_v255_current_trunk",
        "Use current-trunk timing lessons as a generated large-row score-first portfolio branch.",
        {
            "portfolio": True,
            "allow_bundles": True,
            "backup_limit": 1,
            "search_mode": "beam",
            "beam_width": 110,
            "beam_pool_limit": 280,
            "coverage_weight": 1320,
            "expected_weight": 220,
            "score_weight": 3.1,
            "bundle_bonus": 100,
            "codex_profile": "large_score_first",
            "idea_reference": "teacher_v255_current_trunk",
        },
        ["portfolio", "large_score_first", "time_guard"],
        ["large_stress", "audit"],
    ))
    return plans


def _idea_plan(name, reference_id, hypothesis, params, modules, target_scenarios):
    teacher = get_teacher_solver(reference_id)
    return {
        "name": name,
        "strategy_family": name,
        "builder_type": "portfolio",
        "hypothesis": hypothesis,
        "target_scenarios": target_scenarios,
        "params": params,
        "modules": modules,
        "expected_improvement": (
            "Use historical solver lessons as strategy guidance while generating candidate code through the normal builder."
        ),
        "risk": teacher.get("risk", ""),
        "fallback": "Archive if local-only; continue generated variants instead of copying the reference solver.",
    }


def teacher_context():
    return {
        "reference_solvers": [get_teacher_solver(teacher_id) for teacher_id in teacher_solver_ids()],
        "selection_policy": (
            "Use historical strong solvers as idea cards and benchmark references; "
            "default candidate generation must not copy reference solver code."
        ),
    }
