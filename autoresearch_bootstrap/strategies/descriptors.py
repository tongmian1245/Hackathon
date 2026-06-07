"""Strategy descriptor helpers."""


def strategy_descriptor(strategy_id, family, expected_cost, max_budget, feature_conditions=None, risk_tags=None):
    return {
        "strategy_id": strategy_id,
        "strategy_family": family,
        "expected_cost": expected_cost,
        "max_budget": max_budget,
        "feature_conditions": feature_conditions or [],
        "risk_tags": risk_tags or [],
    }

