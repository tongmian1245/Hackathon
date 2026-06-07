"""Local judge for candidate solver files.

This module evaluates any Python file that defines:

    solve(input_text) -> list

It is deliberately independent from solution.py so the offline Agent can test
many generated candidates safely.
"""

import argparse
import importlib.util
import json
import multiprocessing
import os
import sys
import time
import traceback


def parse_case(input_text):
    lines = input_text.strip().splitlines()
    start = 1 if lines and lines[0].lower().startswith("task_id_list") else 0
    rows = {}
    all_tasks = set()

    for line in lines[start:]:
        parts = line.split("\t")
        if len(parts) < 4:
            continue
        task_key = parts[0].strip()
        courier = parts[1].strip()
        if not task_key or not courier:
            continue
        try:
            score = float(parts[2])
            willingness = float(parts[3])
        except ValueError:
            continue
        rows[(task_key, courier)] = (score, willingness)
        for task in task_key.split(","):
            task = task.strip()
            if task:
                all_tasks.add(task)

    return rows, all_tasks


def evaluate_output(rows, all_tasks, output):
    valid = True
    errors = []
    used_couriers = set()
    task_owner = {}
    covered_tasks = set()
    bundle_wills = {}
    total_score = 0.0
    offers = 0

    if not isinstance(output, list):
        return {
            "valid": False,
            "errors": ["output is not a list"],
            "covered": 0,
            "total_tasks": len(all_tasks),
            "expected_orders": 0.0,
            "score": 0.0,
            "offers": 0,
            "bundles": 0,
        }

    for item_index, item in enumerate(output):
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            valid = False
            errors.append("item %d is not a pair" % item_index)
            continue
        task_key, couriers = item
        if not isinstance(task_key, str):
            valid = False
            errors.append("item %d task key is not str" % item_index)
            continue
        if not isinstance(couriers, list):
            valid = False
            errors.append("item %d couriers is not list" % item_index)
            continue

        tasks = []
        for task in task_key.split(","):
            task = task.strip()
            if task:
                tasks.append(task)
        if not tasks:
            valid = False
            errors.append("item %d has empty task key" % item_index)
            continue

        for task in tasks:
            owner = task_owner.get(task)
            if owner is not None and owner != task_key:
                valid = False
                errors.append("task %s assigned by two bundles" % task)
            task_owner[task] = task_key
            covered_tasks.add(task)

        for courier in couriers:
            if not isinstance(courier, str):
                valid = False
                errors.append("item %d courier is not str" % item_index)
                continue
            key = (task_key, courier)
            if key not in rows:
                valid = False
                errors.append("unknown candidate %s/%s" % (task_key, courier))
                continue
            if courier in used_couriers:
                valid = False
                errors.append("courier %s assigned twice" % courier)
                continue
            used_couriers.add(courier)
            total_score += rows[key][0]
            offers += 1
            bundle_wills.setdefault(task_key, []).append(rows[key][1])

    expected_orders = 0.0
    for task_key, wills in bundle_wills.items():
        reject = 1.0
        for willingness in wills:
            reject *= 1.0 - willingness
        task_count = len([t for t in task_key.split(",") if t.strip()])
        expected_orders += task_count * (1.0 - reject)

    return {
        "valid": valid,
        "errors": errors[:20],
        "covered": len(covered_tasks),
        "total_tasks": len(all_tasks),
        "expected_orders": expected_orders,
        "score": total_score,
        "offers": offers,
        "bundles": len(output),
    }


def import_solver(solver_path):
    module_name = "candidate_solver_%d" % abs(hash(os.path.abspath(solver_path)))
    spec = importlib.util.spec_from_file_location(module_name, solver_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not hasattr(module, "solve"):
        raise RuntimeError("solver has no solve(input_text) function")
    return module.solve


def _worker(solver_path, case_path, queue):
    start = time.perf_counter()
    try:
        with open(case_path, "r", encoding="utf-8") as f:
            input_text = f.read()
        rows, all_tasks = parse_case(input_text)
        solve = import_solver(solver_path)
        output = solve(input_text)
        elapsed = time.perf_counter() - start
        metrics = evaluate_output(rows, all_tasks, output)
        metrics["elapsed"] = elapsed
        metrics["error"] = None
        queue.put(metrics)
    except Exception as exc:
        queue.put(
            {
                "valid": False,
                "errors": [str(exc), traceback.format_exc()],
                "covered": 0,
                "total_tasks": 0,
                "expected_orders": 0.0,
                "score": 0.0,
                "offers": 0,
                "bundles": 0,
                "elapsed": time.perf_counter() - start,
                "error": str(exc),
            }
        )


def judge_case(solver_path, case_path, timeout_seconds):
    queue = multiprocessing.Queue()
    proc = multiprocessing.Process(target=_worker, args=(solver_path, case_path, queue))
    proc.daemon = True
    proc.start()
    proc.join(timeout_seconds)

    if proc.is_alive():
        proc.terminate()
        proc.join(1.0)
        return {
            "valid": False,
            "errors": ["timeout"],
            "covered": 0,
            "total_tasks": 0,
            "expected_orders": 0.0,
            "score": 0.0,
            "offers": 0,
            "bundles": 0,
            "elapsed": timeout_seconds,
            "error": "timeout",
        }

    if queue.empty():
        return {
            "valid": False,
            "errors": ["worker produced no result"],
            "covered": 0,
            "total_tasks": 0,
            "expected_orders": 0.0,
            "score": 0.0,
            "offers": 0,
            "bundles": 0,
            "elapsed": 0.0,
            "error": "no_result",
        }
    return queue.get()


def rank_tuple(metrics):
    valid = 1 if metrics.get("valid") else 0
    return (
        valid,
        metrics.get("covered", 0),
        round(metrics.get("expected_orders", 0.0), 6),
        -round(metrics.get("score", 0.0), 6),
        -round(metrics.get("elapsed", 0.0), 6),
    )


def judge_solver(solver_path, case_paths, timeout_seconds):
    case_results = []
    for case_path in case_paths:
        result = judge_case(solver_path, case_path, timeout_seconds)
        result["case"] = os.path.basename(case_path)
        case_results.append(result)

    valid_cases = [r for r in case_results if r.get("valid")]
    total_cases = len(case_results)
    summary = {
        "solver": solver_path,
        "cases": case_results,
        "valid_cases": len(valid_cases),
        "total_cases": total_cases,
        "avg_covered": sum(r.get("covered", 0) for r in case_results) / float(total_cases or 1),
        "avg_expected_orders": sum(r.get("expected_orders", 0.0) for r in case_results) / float(total_cases or 1),
        "avg_score": sum(r.get("score", 0.0) for r in case_results) / float(total_cases or 1),
        "avg_elapsed": sum(r.get("elapsed", 0.0) for r in case_results) / float(total_cases or 1),
    }
    summary["rank"] = [
        len(valid_cases),
        round(summary["avg_covered"], 6),
        round(summary["avg_expected_orders"], 6),
        -round(summary["avg_score"], 6),
        -round(summary["avg_elapsed"], 6),
    ]
    return summary


def discover_cases(data_dir):
    paths = []
    for name in os.listdir(data_dir):
        path = os.path.join(data_dir, name)
        if not os.path.isfile(path):
            continue
        if not name.lower().endswith((".txt", ".tsv", ".csv")):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                first = f.readline().lower()
        except IOError:
            continue
        if first.startswith("task_id_list"):
            paths.append(path)
    return sorted(paths)


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--solver", required=True)
    parser.add_argument("--case", action="append", dest="cases")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--timeout", type=float, default=10.0)
    args = parser.parse_args(argv)

    case_paths = args.cases or discover_cases(args.data_dir)
    if not case_paths:
        raise SystemExit("no case files found")

    summary = judge_solver(args.solver, case_paths, args.timeout)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
