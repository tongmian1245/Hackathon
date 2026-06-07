"""Configuration loading and validation."""

from __future__ import print_function

import copy
import json
import os

from autoresearch_bootstrap.research.online_feedback import ONLINE_GUARD

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


DEFAULT_CONFIG = {
    "run": {
        "name": "standard",
        "seed": 301,
        "max_rounds": 8,
        "max_candidates_per_round": 5,
        "workspace": "autoresearch_bootstrap/runs",
    },
    "official": {
        "demo_candidates": ["demo.py", "docs/example_solution.py"],
        "data_files": ["data/large_seed301.txt"],
    },
    "case_factory": {
        "enabled": True,
        "smoke_cases": 3,
        "validation_cases": 7,
        "audit_cases": 5,
        "holdout_seed": 9301,
    },
    "objective": {
        "primary_metric": "covered_orders",
        "secondary_metric": "expected_accepted_orders",
        "score_metric": "score",
        "score_direction": "minimize",
        "expected_score_scale": 450.0,
        "final_expected_floor_ratio": ONLINE_GUARD["final_expected_floor_ratio"],
        "final_expected_floor_abs": ONLINE_GUARD["final_expected_floor_abs"],
        "teacher_online_max_average": 720.0,
        "runtime_hard_limit_sec": 10.0,
        "runtime_soft_limit_sec": 8.5,
    },
    "planner": {
        "mode": "hybrid",
        "plateau_threshold": 3,
        "max_attempts_per_family": 6,
        "qwen_enabled": True,
        "repeat_teacher_anchors": False,
    },
    "builder": {
        "template_ratio": 0.65,
        "module_ratio": 0.25,
        "qwen_ratio": 0.10,
        "allow_full_rewrite": False,
        "allow_teacher_code_anchors": False,
    },
    "qwen": {
        "provider": "dashscope",
        "base_url_env": "QWEN_BASE_URL",
        "model_env": "QWEN_MODEL",
        "api_key_env": "DASHSCOPE_API_KEY",
        "timeout_sec": 60,
        "max_retries": 1,
    },
    "promotion": {
        "repeat_eval_on_small_delta": True,
        "small_delta_threshold": 0.002,
        "audit_on_qwen_candidate": True,
    },
    "portfolio": {
        "enabled": True,
        "hard_deadline_sec": 9.5,
        "soft_deadline_sec": 8.5,
        "output_reserve_sec": 0.3,
    },
    "report": {
        "write_markdown": True,
        "write_iteration_csv": True,
    },
}


def deep_merge(base, override):
    merged = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def resolve_path(path, root=ROOT):
    if not path:
        return path
    if os.path.isabs(path):
        return path
    return os.path.abspath(os.path.join(root, path))


def load_config(path=None):
    data = {}
    if path:
        cfg_path = resolve_path(path)
        with open(cfg_path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    cfg = deep_merge(DEFAULT_CONFIG, data)
    validate_config(cfg)
    return cfg


def validate_config(cfg):
    if cfg["objective"]["score_direction"] not in ("minimize", "maximize"):
        raise ValueError("objective.score_direction must be minimize or maximize")
    if cfg["run"]["max_rounds"] < 0:
        raise ValueError("run.max_rounds must be non-negative")
    if cfg["run"]["max_candidates_per_round"] <= 0:
        raise ValueError("run.max_candidates_per_round must be positive")
    if not cfg["official"]["data_files"]:
        raise ValueError("official.data_files cannot be empty")
    return True


def workspace_root(cfg):
    return resolve_path(cfg["run"].get("workspace") or "autoresearch_bootstrap/runs")
