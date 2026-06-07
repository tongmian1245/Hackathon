"""Metric normalization and aggregation."""

from __future__ import print_function

import math
import os


def normalize_case_result(raw, case_path, scenario):
    return {
        "case_id": os.path.splitext(os.path.basename(case_path))[0],
        "scenario": scenario,
        "valid": bool(raw.get("valid")),
        "covered_orders": int(raw.get("covered", 0)),
        "total_tasks": int(raw.get("total_tasks", 0)),
        "expected_accepted_orders": float(raw.get("expected_orders", 0.0)),
        "score": float(raw.get("score", 0.0)),
        "offers": int(raw.get("offers", 0)),
        "bundles": int(raw.get("bundles", 0)),
        "runtime_sec": float(raw.get("elapsed", 0.0)),
        "timeout": raw.get("error") == "timeout",
        "error": raw.get("error"),
        "errors": list(raw.get("errors") or []),
    }


def _avg(values):
    return sum(values) / float(len(values) or 1)


def _p95(values):
    if not values:
        return 0.0
    ordered = sorted(values)
    index = int(math.ceil(0.95 * len(ordered))) - 1
    return ordered[max(0, min(index, len(ordered) - 1))]


def aggregate_results(case_results):
    scenarios = {}
    for result in case_results:
        scenarios.setdefault(result["scenario"], []).append(result)
    per_scenario = {}
    for scenario, rows in scenarios.items():
        per_scenario[scenario] = {
            "case_count": len(rows),
            "valid_all": all(r["valid"] for r in rows),
            "avg_covered_orders": _avg([r["covered_orders"] for r in rows]),
            "avg_expected_accepted_orders": _avg([r["expected_accepted_orders"] for r in rows]),
            "avg_score": _avg([r["score"] for r in rows]),
            "avg_runtime_sec": _avg([r["runtime_sec"] for r in rows]),
        }
    worst = ""
    if per_scenario:
        worst = sorted(per_scenario.items(), key=lambda item: (item[1]["avg_covered_orders"], item[1]["avg_expected_accepted_orders"]))[0][0]
    return {
        "valid_all": all(r["valid"] for r in case_results),
        "case_count": len(case_results),
        "valid_cases": sum(1 for r in case_results if r["valid"]),
        "avg_covered_orders": _avg([r["covered_orders"] for r in case_results]),
        "avg_expected_accepted_orders": _avg([r["expected_accepted_orders"] for r in case_results]),
        "avg_score": _avg([r["score"] for r in case_results]),
        "avg_runtime_sec": _avg([r["runtime_sec"] for r in case_results]),
        "p95_runtime_sec": _p95([r["runtime_sec"] for r in case_results]),
        "worst_scenario": worst,
        "per_scenario": per_scenario,
    }

