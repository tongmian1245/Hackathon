"""Generate smoke, validation, and audit suites from official data."""

from __future__ import print_function

import os
import random

from autoresearch_bootstrap.cases.profiler import parse_rows, profile_rows, write_case
from autoresearch_bootstrap.cases.transforms import high_score_noise, low_willingness, subset_rows
from autoresearch_bootstrap.logging_utils import file_record, sha256_file
from autoresearch_bootstrap.schemas import write_json


def _case_spec(name, suite, scenario, seed, rows, case_root, root):
    case_dir = os.path.join(case_root, suite)
    meta_dir = os.path.join(case_root, "metadata")
    path = os.path.join(case_dir, "%s.txt" % name)
    write_case(path, rows)
    profile = profile_rows(rows, scenario=scenario, seed=seed)
    profile.update({"case_id": name, "suite": suite, "path": os.path.relpath(path, root)})
    write_json(os.path.join(meta_dir, "%s.json" % name), profile)
    return {"case_id": name, "suite": suite, "scenario": scenario, "path": path, "metadata": profile}


def build_case_suites(official_path, run_dir, cfg, root):
    rows = parse_rows(official_path)
    if not rows:
        raise RuntimeError("official data has no rows: %s" % official_path)
    case_root = os.path.join(run_dir, "cases")
    os.makedirs(case_root, exist_ok=True)
    seed = int(cfg.get("run", {}).get("seed", 301))
    holdout_seed = int(cfg.get("case_factory", {}).get("holdout_seed", seed + 9000))

    specs = []
    specs.append(_case_spec("small_smoke_01", "smoke", "small_smoke", seed + 1, subset_rows(rows, random.Random(seed + 1), 8, 12, True), case_root, root))
    specs.append(_case_spec("edge_format_01", "smoke", "edge_format", seed + 2, subset_rows(rows, random.Random(seed + 2), 3, 6, False), case_root, root))
    specs.append(_case_spec("official_mini_01", "smoke", "official_mini", seed + 3, subset_rows(rows, random.Random(seed + 3), 16, 24, True), case_root, root))

    specs.append(_case_spec("official_full", "validation", "official_full", seed, rows, case_root, root))
    specs.append(_case_spec("rider_scarce_01", "validation", "rider_scarce", seed + 101, subset_rows(rows, random.Random(seed + 101), 28, 18, True), case_root, root))
    specs.append(_case_spec("order_scarce_01", "validation", "order_scarce", seed + 102, subset_rows(rows, random.Random(seed + 102), 16, 45, True), case_root, root))
    specs.append(_case_spec("low_willingness_01", "validation", "low_willingness", seed + 103, low_willingness(subset_rows(rows, random.Random(seed + 103), 30, 50, True)), case_root, root))
    specs.append(_case_spec("bundle_dense_01", "validation", "bundle_dense", seed + 104, subset_rows(rows, random.Random(seed + 104), 36, 55, True, prefer_bundles=True), case_root, root))
    specs.append(_case_spec("high_score_noise_01", "validation", "high_score_noise", seed + 105, high_score_noise(subset_rows(rows, random.Random(seed + 105), 40, 70, True), random.Random(seed + 105)), case_root, root))
    specs.append(_case_spec("large_stress_01", "validation", "large_stress", seed + 106, subset_rows(rows, random.Random(seed + 106), 42, 75, True), case_root, root))

    specs.append(_case_spec("rider_scarce_holdout_01", "audit", "rider_scarce", holdout_seed + 1, subset_rows(rows, random.Random(holdout_seed + 1), 30, 20, True), case_root, root))
    specs.append(_case_spec("low_willingness_holdout_01", "audit", "low_willingness", holdout_seed + 2, low_willingness(subset_rows(rows, random.Random(holdout_seed + 2), 32, 52, True), 0.55), case_root, root))
    specs.append(_case_spec("bundle_dense_holdout_01", "audit", "bundle_dense", holdout_seed + 3, subset_rows(rows, random.Random(holdout_seed + 3), 38, 55, True, prefer_bundles=True), case_root, root))
    specs.append(_case_spec("high_score_noise_holdout_01", "audit", "high_score_noise", holdout_seed + 4, high_score_noise(subset_rows(rows, random.Random(holdout_seed + 4), 42, 72, True), random.Random(holdout_seed + 4), 0.50), case_root, root))
    specs.append(_case_spec("large_stress_holdout_01", "audit", "large_stress", holdout_seed + 5, subset_rows(rows, random.Random(holdout_seed + 5), 44, 78, True), case_root, root))

    if cfg.get("case_factory", {}).get("online_feedback_hard_cases", True):
        specs.extend(_online_feedback_cases(rows, seed, holdout_seed, case_root, root))

    manifest = {
        "case_factory_version": "1.0",
        "official_data": file_record(official_path, root),
        "official_data_hash": sha256_file(official_path),
        "seed": seed,
        "holdout_seed": holdout_seed,
        "suites": {
            "smoke": [s["case_id"] for s in specs if s["suite"] == "smoke"],
            "validation": [s["case_id"] for s in specs if s["suite"] == "validation"],
            "audit": [s["case_id"] for s in specs if s["suite"] == "audit"],
        },
        "cases": [
            {
                "case_id": s["case_id"],
                "suite": s["suite"],
                "scenario": s["scenario"],
                "path": os.path.relpath(s["path"], root),
                "metadata": s["metadata"],
            }
            for s in specs
        ],
    }
    write_json(os.path.join(case_root, "manifest.json"), manifest)
    return manifest


def _online_feedback_cases(rows, seed, holdout_seed, case_root, root):
    """Proxy cases derived from online row failures, not from hidden data."""
    specs = []
    specs.append(
        _case_spec(
            "online_lowwill_seed501_proxy",
            "validation",
            "online_low_willingness_proxy",
            seed + 501,
            low_willingness(subset_rows(rows, random.Random(seed + 501), 30, 55, True, prefer_bundles=True), 0.45),
            case_root,
            root,
        )
    )
    specs.append(
        _case_spec(
            "online_large_seed301_proxy",
            "validation",
            "online_large_proxy",
            seed + 301,
            high_score_noise(subset_rows(rows, random.Random(seed + 301), 42, 80, True, prefer_bundles=True), random.Random(seed + 301), 0.35),
            case_root,
            root,
        )
    )
    specs.append(
        _case_spec(
            "online_medium_seed202_proxy",
            "audit",
            "online_medium_proxy",
            holdout_seed + 202,
            high_score_noise(subset_rows(rows, random.Random(holdout_seed + 202), 30, 58, True, prefer_bundles=True), random.Random(holdout_seed + 202), 0.25),
            case_root,
            root,
        )
    )
    specs.append(
        _case_spec(
            "online_scarce_seed401_proxy",
            "audit",
            "online_scarce_proxy",
            holdout_seed + 401,
            subset_rows(rows, random.Random(holdout_seed + 401), 40, 22, True, prefer_bundles=True),
            case_root,
            root,
        )
    )
    specs.append(
        _case_spec(
            "online_highnoise_seed601_proxy",
            "audit",
            "online_high_noise_proxy",
            holdout_seed + 601,
            high_score_noise(subset_rows(rows, random.Random(holdout_seed + 601), 30, 65, True, prefer_bundles=True), random.Random(holdout_seed + 601), 0.60),
            case_root,
            root,
        )
    )
    return specs


def load_manifest(run_dir):
    from autoresearch_bootstrap.schemas import read_json

    return read_json(os.path.join(run_dir, "cases", "manifest.json"), default={})


def suite_case_paths(run_dir, suite):
    manifest = load_manifest(run_dir)
    ids = manifest.get("suites", {}).get(suite, [])
    paths = []
    for item in manifest.get("cases", []):
        if item.get("case_id") in ids:
            path = item.get("path")
            paths.append(path if os.path.isabs(path) else os.path.abspath(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), path)))
    return paths
