"""Built-in strategy plans and descriptors."""

from __future__ import print_function

import copy


BUILTIN_PLANS = [
    {
        "name": "score_first_single",
        "strategy_family": "score_first_single",
        "builder_type": "template_plus_params",
        "hypothesis": "Online feedback shows high expected acceptance can inflate penalty; try single-rider low-score pressure.",
        "target_scenarios": ["medium", "large_stress", "low_willingness"],
        "params": {
            "allow_bundles": True,
            "backup_limit": 1,
            "coverage_weight": 1350,
            "expected_weight": 260,
            "score_weight": 2.8,
            "will_weight": 70,
            "bundle_bonus": 80,
        },
        "modules": ["score_aware", "coverage_first"],
    },
    {
        "name": "coverage_first_single",
        "strategy_family": "coverage_first_greedy",
        "builder_type": "template_plus_params",
        "hypothesis": "Start from the official-demo shape, preserve coverage, and avoid broad bundle complexity.",
        "target_scenarios": ["official_full", "rider_scarce"],
        "params": {
            "allow_bundles": False,
            "backup_limit": 1,
            "coverage_weight": 1400,
            "expected_weight": 260,
            "score_weight": 1.0,
        },
        "modules": ["coverage_first"],
    },
    {
        "name": "willingness_backup2",
        "strategy_family": "willingness_aware_assignment",
        "builder_type": "template_plus_params",
        "hypothesis": "Probe whether two-rider backup improves low-willingness expected acceptance enough to justify score cost.",
        "target_scenarios": ["low_willingness", "official_full"],
        "params": {"backup_limit": 2, "expected_weight": 520, "will_weight": 120, "score_weight": 1.8},
        "modules": ["coverage_first", "willingness_rerank"],
    },
    {
        "name": "acceptance_beam_portfolio",
        "strategy_family": "acceptance_beam_portfolio",
        "builder_type": "portfolio",
        "hypothesis": "Use beam set-packing and gated backup augmentation to raise expected accepted orders before minimizing score.",
        "target_scenarios": ["low_willingness", "high_score_noise", "official_full"],
        "params": {
            "portfolio": True,
            "allow_bundles": True,
            "backup_limit": 1,
            "augment_backups": True,
            "extra_backup_limit": 2,
            "search_mode": "beam",
            "beam_width": 180,
            "beam_pool_limit": 360,
            "coverage_weight": 1500,
            "expected_weight": 760,
            "backup_expected_weight": 760,
            "score_weight": 2.2,
            "backup_score_weight": 2.6,
            "selection_score_scale": 250,
            "beam_score_scale": 250,
            "will_weight": 160,
            "codex_profile": "acceptance_beam",
        },
        "modules": ["beam_set_packing", "willingness_rerank", "backup_gate"],
    },
    {
        "name": "bundle_expected",
        "strategy_family": "bundle_aware_strategy",
        "builder_type": "module_composition",
        "hypothesis": "Bundle-dense cases may need explicit positive bundle pressure.",
        "target_scenarios": ["bundle_dense", "official_full"],
        "params": {
            "allow_bundles": True,
            "bundle_bonus": 220,
            "expected_weight": 620,
            "backup_limit": 1,
            "max_bundle_size": 3,
        },
        "modules": ["coverage_first", "bundle_merge"],
    },
    {
        "name": "score_aware_repair",
        "strategy_family": "score_aware_greedy",
        "builder_type": "template_plus_params",
        "hypothesis": "High score-noise cases need stronger score suppression after coverage is preserved.",
        "target_scenarios": ["high_score_noise"],
        "params": {"score_weight": 2.0, "expected_weight": 520, "will_weight": 100, "backup_limit": 1},
        "modules": ["score_aware", "conflict_repair"],
    },
    {
        "name": "low_will_backup3",
        "strategy_family": "backup_rider_strategy",
        "builder_type": "template_plus_params",
        "hypothesis": "Stress-test whether three backup couriers is ever worthwhile under very low willingness.",
        "target_scenarios": ["low_willingness"],
        "params": {"backup_limit": 3, "expected_weight": 560, "will_weight": 120, "backup_bonus": 10, "score_weight": 2.2},
        "modules": ["willingness_rerank", "backup_gate"],
    },
    {
        "name": "portfolio_adaptive",
        "strategy_family": "portfolio_solver",
        "builder_type": "portfolio",
        "hypothesis": "Use a compact feature-gated portfolio rather than a single global heuristic.",
        "target_scenarios": ["official_full", "low_willingness", "bundle_dense", "high_score_noise"],
        "params": {"portfolio": True, "backup_limit": 1, "expected_weight": 650, "score_weight": 1.2},
        "modules": ["portfolio", "coverage_first", "willingness_rerank", "bundle_merge", "score_aware"],
    },
]


def builtin_strategy_plans():
    return copy.deepcopy(BUILTIN_PLANS)
