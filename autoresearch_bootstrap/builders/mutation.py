"""Deterministic plan mutation helpers.

The Agent should not keep rendering the same parameter template after a family
has already plateaued. These helpers make later attempts in the same strategy
family produce behaviorally different solver candidates while staying auditable
and reproducible.
"""

from __future__ import print_function

import copy


MUTATION_SCHEDULE = [
    {"score_weight": 1.15, "expected_weight": 0.85, "bundle_bonus": 0.85, "will_weight": 0.90},
    {"score_weight": 0.90, "expected_weight": 1.20, "bundle_bonus": 1.10, "will_weight": 1.15},
    {"score_weight": 1.35, "expected_weight": 0.70, "bundle_bonus": 1.25, "coverage_weight": 1.05},
    {"score_weight": 0.75, "expected_weight": 1.35, "bundle_bonus": 0.75, "will_weight": 1.30},
    {"score_weight": 1.55, "expected_weight": 0.60, "bundle_bonus": 1.45, "single_offer_bias": 1.20},
    {"score_weight": 1.05, "expected_weight": 1.05, "bundle_bonus": 1.60, "max_bundle_size": -1},
]


NUMERIC_KEYS = set(
    [
        "backup_bonus",
        "bundle_bonus",
        "coverage_weight",
        "expected_weight",
        "score_weight",
        "single_offer_bias",
        "will_weight",
    ]
)


def mutate_strategy_plan(raw_plan, stat, round_id):
    """Return a reproducible mutated copy for repeated family attempts."""
    attempt = int((stat or {}).get("attempt_count", 0))
    if attempt <= 0:
        return copy.deepcopy(raw_plan)
    plan = copy.deepcopy(raw_plan)
    params = dict(plan.get("params") or {})
    family = str(plan.get("strategy_family") or "")
    schedule = MUTATION_SCHEDULE[(attempt - 1) % len(MUTATION_SCHEDULE)]

    for key, factor in schedule.items():
        if key == "max_bundle_size":
            current = int(params.get(key, 4))
            params[key] = max(2, min(4, current + int(factor)))
        elif key in NUMERIC_KEYS and key in params:
            params[key] = _round_param(float(params.get(key, 0.0)) * float(factor))

    if "lowwill_singleton" in family or "singleton_scoretrim" in family:
        params["portfolio"] = True
        params.setdefault("codex_profile", "lowwill_singleton_scoretrim")
        params["backup_limit"] = 1
        params["search_mode"] = "beam"
        params["score_trim"] = True
        params["beam_width"] = int(params.get("beam_width", 170)) + 10 * (attempt % 4)
        params["beam_pool_limit"] = int(params.get("beam_pool_limit", 360)) + 20 * (attempt % 3)
        params["singleton_penalty_reject"] = _round_param(float(params.get("singleton_penalty_reject", 110.0)) + 5.0 * ((attempt % 5) - 2))
        params["singleton_penalty_max_group"] = 2 if attempt % 5 == 1 else 3
        params["singleton_penalty_improve_rounds"] = 4 + (attempt % 4)
        params["score_weight"] = _round_param(float(params.get("score_weight", 2.4)) * (0.96 + 0.04 * (attempt % 5)))
        params["expected_weight"] = _round_param(float(params.get("expected_weight", 720)) * (0.96 + 0.03 * (attempt % 5)))
        params["score_trim_expected_ratio"] = _round_param(max(0.982, min(0.994, float(params.get("score_trim_expected_ratio", 0.985)) - 0.002 * (attempt % 3))))
    elif "column" in family or "lns" in family or "recombine" in family:
        params["portfolio"] = True
        params.setdefault("codex_profile", "column_lns_recombine")
        params["search_mode"] = "column_lns"
        params["column_lns"] = True
        params["backup_limit"] = 1
        params["beam_width"] = int(params.get("beam_width", 220)) + 10 * (attempt % 5)
        params["beam_pool_limit"] = int(params.get("beam_pool_limit", 600)) + 30 * (attempt % 4)
        params["lns_rounds"] = 2 + (attempt % 3)
        params["lns_windows"] = int(params.get("lns_windows", 20)) + 2 * (attempt % 5)
        params["lns_pair_windows"] = int(params.get("lns_pair_windows", 8)) + (attempt % 4)
        params["lns_group_limit"] = int(params.get("lns_group_limit", 240)) + 20 * (attempt % 4)
        params["lns_beam_width"] = int(params.get("lns_beam_width", 85)) + 5 * (attempt % 5)
        params["score_weight"] = _round_param(float(params.get("score_weight", 2.5)) * (0.95 + 0.06 * (attempt % 5)))
        params["expected_weight"] = _round_param(float(params.get("expected_weight", 740)) * (0.96 + 0.03 * (attempt % 5)))
        params["bundle_bonus"] = _round_param(float(params.get("bundle_bonus", 180)) * (0.9 + 0.08 * (attempt % 5)))
        params["selection_score_scale"] = max(210, int(params.get("selection_score_scale", 235)) + 10 * ((attempt % 3) - 1))
        params["beam_score_scale"] = params["selection_score_scale"]
        params["lns_score_scale"] = max(200, int(params.get("lns_score_scale", 225)) + 10 * ((attempt % 3) - 1))
        params["score_trim"] = True
        params["score_trim_expected_ratio"] = _round_param(max(0.982, min(0.994, float(params.get("score_trim_expected_ratio", 0.988)) - 0.002 * (attempt % 3))))
        params["score_trim_expected_loss_weight"] = _round_param(float(params.get("score_trim_expected_loss_weight", 390)) * (0.95 + 0.05 * (attempt % 4)))
    elif "topk" in family or "subset" in family or "shadow" in family:
        params["portfolio"] = True
        params.setdefault("codex_profile", "topk_backup_subsets")
        params["backup_limit"] = 1
        params["backup_subset_search"] = False
        params["backup_subset_max_size"] = 2 + (1 if attempt % 4 in (0, 2) else 0)
        params["backup_subset_offer_top"] = int(params.get("backup_subset_offer_top", 10)) + (attempt % 4)
        params["backup_subset_keep"] = int(params.get("backup_subset_keep", 4)) + (attempt % 3)
        params["rider_shadow_price"] = False
        params["shadow_price_weight"] = _round_param(float(params.get("shadow_price_weight", 12.0)) * (0.85 + 0.10 * (attempt % 5)))
        params["beam_width"] = int(params.get("beam_width", 170)) + 10 * (attempt % 5)
        params["beam_pool_limit"] = int(params.get("beam_pool_limit", 380)) + 20 * (attempt % 4)
        params["score_weight"] = _round_param(float(params.get("score_weight", 2.3)) * (0.95 + 0.06 * (attempt % 5)))
        params["backup_subset_score_weight"] = _round_param(float(params.get("backup_subset_score_weight", 3.3)) * (0.9 + 0.08 * (attempt % 5)))
        params["backup_subset_expected_weight"] = _round_param(float(params.get("backup_subset_expected_weight", 760)) * (0.94 + 0.04 * (attempt % 5)))
        params["selection_score_scale"] = max(210, int(params.get("selection_score_scale", 245)) + 15 * ((attempt % 3) - 1))
        params["beam_score_scale"] = params["selection_score_scale"]
        params["score_trim"] = attempt % 5 != 1
    elif "lowwill" in family or "backup" in family or "willingness" in family:
        params["portfolio"] = True
        params.setdefault("codex_profile", "lowwill_gated_multi")
        params["backup_limit"] = 1
        params["augment_backups"] = True
        params["extra_backup_limit"] = 2 if attempt % 4 != 0 else 3
        params["score_weight"] = _round_param(float(params.get("score_weight", 2.2)) * (1.0 + 0.08 * (attempt % 4)))
        params["backup_score_weight"] = _round_param(float(params.get("backup_score_weight", 2.8)) * (0.9 + 0.1 * (attempt % 4)))
        params["expected_weight"] = _round_param(float(params.get("expected_weight", 360)) * (0.95 + 0.05 * (attempt % 5)))
    elif "singleton" in family or "expected_penalty" in family:
        params["portfolio"] = True
        params.setdefault("codex_profile", "singleton_expected_penalty")
        params["singleton_penalty_solver"] = True
        params["singleton_penalty_augment"] = True
        params["singleton_penalty_max_group"] = 2 if attempt % 5 == 1 else 3
        params["singleton_penalty_improve_rounds"] = 4 + (attempt % 4)
        params["singleton_penalty_reject"] = _round_param(float(params.get("singleton_penalty_reject", 100.0)) + 5.0 * ((attempt % 5) - 2))
        params["selection_score_scale"] = max(220, int(params.get("selection_score_scale", 260)) + 15 * ((attempt % 3) - 1))
        params["expected_weight"] = _round_param(float(params.get("expected_weight", 760)) * (0.96 + 0.03 * (attempt % 5)))
        params["score_weight"] = _round_param(float(params.get("score_weight", 2.2)) * (0.95 + 0.05 * (attempt % 5)))
    elif "trim" in family or "risk_score" in family:
        params["portfolio"] = True
        params.setdefault("codex_profile", "risk_score_trim")
        params["search_mode"] = "beam"
        params["backup_limit"] = 1
        params["augment_backups"] = True
        params["extra_backup_limit"] = 2 if attempt % 4 != 0 else 3
        params["score_trim"] = True
        params["beam_width"] = int(params.get("beam_width", 160)) + 10 * (attempt % 4)
        params["beam_pool_limit"] = int(params.get("beam_pool_limit", 320)) + 20 * (attempt % 3)
        params["score_weight"] = _round_param(float(params.get("score_weight", 2.4)) * (1.0 + 0.08 * (attempt % 5)))
        params["backup_score_weight"] = _round_param(float(params.get("backup_score_weight", 3.1)) * (0.95 + 0.08 * (attempt % 4)))
        params["expected_weight"] = _round_param(float(params.get("expected_weight", 720)) * (0.96 + 0.03 * (attempt % 5)))
        params["score_trim_expected_ratio"] = _round_param(max(0.965, min(0.995, float(params.get("score_trim_expected_ratio", 0.985)) - 0.005 * (attempt % 3))))
        params["score_trim_expected_loss_weight"] = _round_param(float(params.get("score_trim_expected_loss_weight", 320)) * (0.9 + 0.08 * (attempt % 5)))
        params["score_trim_top"] = int(params.get("score_trim_top", 18)) + 2 * (attempt % 3)
    elif "acceptance" in family or "v216" in family:
        params["portfolio"] = True
        params.setdefault("codex_profile", "acceptance_beam")
        params["search_mode"] = "beam"
        params["beam_width"] = int(params.get("beam_width", 160)) + 10 * (attempt % 4)
        params["beam_pool_limit"] = int(params.get("beam_pool_limit", 320)) + 20 * (attempt % 3)
        params["backup_limit"] = 1
        params["augment_backups"] = True
        params["extra_backup_limit"] = 2 if attempt % 5 != 0 else 3
        params["selection_score_scale"] = max(200, int(params.get("selection_score_scale", 250)) + 20 * ((attempt % 3) - 1))
        params["beam_score_scale"] = params["selection_score_scale"]
        params["expected_weight"] = _round_param(float(params.get("expected_weight", 760)) * (0.96 + 0.04 * (attempt % 4)))
        params["score_weight"] = _round_param(float(params.get("score_weight", 2.2)) * (0.95 + 0.03 * (attempt % 5)))
        params["backup_score_weight"] = _round_param(float(params.get("backup_score_weight", 2.6)) * (0.9 + 0.1 * (attempt % 5)))
    elif "scarce" in family:
        params["portfolio"] = True
        params.setdefault("codex_profile", "scarce_bundle_single")
        params["backup_limit"] = 1
        params["search_mode"] = "beam"
        if "coverage" in family:
            params["coverage_guard"] = True
            params["beam_width"] = int(params.get("beam_width", 160)) + 10 * (attempt % 5)
            params["beam_pool_limit"] = int(params.get("beam_pool_limit", 320)) + 20 * (attempt % 4)
            params["coverage_repair_weight"] = _round_param(float(params.get("coverage_repair_weight", 8000)) * (0.9 + 0.1 * (attempt % 4)))
            params["coverage_repair_score_scale"] = max(200, int(params.get("coverage_repair_score_scale", 260)) + 20 * ((attempt % 3) - 1))
        params["bundle_bonus"] = _round_param(float(params.get("bundle_bonus", 260)) * (1.0 + 0.10 * (attempt % 4)))
    elif "highnoise" in family or "score_aware" in family:
        params["portfolio"] = True
        params.setdefault("codex_profile", "highnoise_score_sd_gate")
        params["backup_limit"] = 1
        params["search_mode"] = "beam"
        params["score_weight"] = _round_param(float(params.get("score_weight", 2.4)) * (1.0 + 0.12 * (attempt % 5)))
    elif "large" in family or "score_first" in family:
        params["portfolio"] = True
        params.setdefault("codex_profile", "large_score_first")
        params["backup_limit"] = 1
        params["score_weight"] = _round_param(float(params.get("score_weight", 2.6)) * (1.0 + 0.10 * (attempt % 4)))

    params["variant_id"] = "attempt_%02d_%s" % (attempt + 1, str(round_id))
    plan["params"] = params
    plan["hypothesis"] = "%s Mutation variant after %d prior attempts." % (plan.get("hypothesis", ""), attempt)
    plan["expected_improvement"] = "%s Deterministic parameter mutation broadens the local search." % (
        plan.get("expected_improvement", "")
    )
    return plan


def _round_param(value):
    return round(float(value), 6)


def describe_mutation(plan):
    return {
        "type": "parameter_mutation",
        "strategy_family": plan.get("strategy_family"),
        "params": plan.get("params", {}),
    }
