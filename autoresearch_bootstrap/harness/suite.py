"""Suite-level evaluation."""

from __future__ import print_function

import os

from autoresearch_bootstrap.cases.factory import load_manifest
from autoresearch_bootstrap.harness.metrics import aggregate_results, normalize_case_result
from autoresearch_bootstrap.harness.runner import run_case
from autoresearch_bootstrap.logging_utils import file_record
from autoresearch_bootstrap.schemas import write_json


def _case_items(run_dir, suite):
    manifest = load_manifest(run_dir)
    ids = set(manifest.get("suites", {}).get(suite, []))
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    items = []
    for item in manifest.get("cases", []):
        if item.get("case_id") not in ids:
            continue
        path = item.get("path")
        if not os.path.isabs(path):
            path = os.path.abspath(os.path.join(root, path))
        items.append((path, item.get("scenario", "unknown")))
    return items


def evaluate_solver(solver_path, run_dir, suite, objective_config, timeout_seconds=None, output_dir=None):
    timeout = float(timeout_seconds or objective_config.get("runtime_hard_limit_sec", 10.0))
    cases = _case_items(run_dir, suite)
    results = []
    for case_path, scenario in cases:
        raw = run_case(solver_path, case_path, timeout)
        results.append(normalize_case_result(raw, case_path, scenario))
    summary = aggregate_results(results)
    evaluation = {
        "solver": file_record(solver_path),
        "suite": suite,
        "valid_all": summary["valid_all"],
        "summary": summary,
        "cases": results,
    }
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
        write_json(os.path.join(output_dir, "%s.json" % suite), evaluation)
        write_per_case_csv(os.path.join(output_dir, "per_case_%s.csv" % suite), results)
    return evaluation


def write_per_case_csv(path, results):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("case_id,scenario,valid,covered_orders,expected_accepted_orders,score,runtime_sec,error\n")
        for row in results:
            handle.write(
                "%s,%s,%s,%s,%.6f,%.6f,%.6f,%s\n"
                % (
                    row["case_id"],
                    row["scenario"],
                    row["valid"],
                    row["covered_orders"],
                    row["expected_accepted_orders"],
                    row["score"],
                    row["runtime_sec"],
                    str(row.get("error") or "").replace(",", ";"),
                )
            )

