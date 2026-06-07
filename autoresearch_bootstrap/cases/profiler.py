"""Parse, profile, and write official-format case files."""

from __future__ import print_function

import math
import os

from autoresearch_bootstrap.official.problem import HEADER


def parse_rows(path):
    rows = []
    with open(path, "r", encoding="utf-8") as handle:
        for idx, line in enumerate(handle):
            line = line.rstrip("\n")
            if idx == 0 and line.lower().startswith("task_id_list"):
                continue
            parts = line.split("\t")
            if len(parts) < 4:
                continue
            task_key, courier, score, willingness = parts[:4]
            try:
                score_f = float(score)
                will_f = float(willingness)
            except ValueError:
                continue
            tasks = tuple(t.strip() for t in task_key.split(",") if t.strip())
            courier = courier.strip()
            if not tasks or not courier:
                continue
            rows.append(
                {
                    "task_key": ",".join(tasks),
                    "tasks": tasks,
                    "courier": courier,
                    "score": score_f,
                    "willingness": will_f,
                }
            )
    return rows


def _mean(values):
    return sum(values) / float(len(values) or 1)


def _std(values):
    if not values:
        return 0.0
    m = _mean(values)
    return math.sqrt(sum((x - m) * (x - m) for x in values) / float(len(values)))


def profile_rows(rows, scenario="unknown", seed=None):
    tasks = set()
    couriers = set()
    bundle_rows = 0
    scores = []
    wills = []
    max_bundle = 1
    for row in rows:
        tasks.update(row["tasks"])
        couriers.add(row["courier"])
        scores.append(row["score"])
        wills.append(row["willingness"])
        if len(row["tasks"]) > 1:
            bundle_rows += 1
        max_bundle = max(max_bundle, len(row["tasks"]))
    bundle_density = bundle_rows / float(len(rows) or 1)
    tags = [scenario]
    if _mean(wills) < 0.35:
        tags.append("low_willingness")
    if _std(scores) > 18:
        tags.append("high_score_noise")
    if bundle_density > 0.35:
        tags.append("bundle_dense")
    if len(couriers) and len(tasks) / float(len(couriers)) > 1.4:
        tags.append("rider_scarce")
    return {
        "scenario": scenario,
        "seed": seed,
        "rows": len(rows),
        "order_count": len(tasks),
        "rider_count": len(couriers),
        "bundle_rows": bundle_rows,
        "max_bundle": max_bundle,
        "score_profile": {"mean": _mean(scores), "std": _std(scores)},
        "willingness_profile": {"mean": _mean(wills), "std": _std(wills)},
        "bundle_density": bundle_density,
        "difficulty_tags": sorted(set(tags)),
    }


def write_case(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    seen = set()
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(HEADER + "\n")
        for row in rows:
            key = (row["task_key"], row["courier"])
            if key in seen:
                continue
            seen.add(key)
            handle.write(
                "%s\t%s\t%.6f\t%.6f\n"
                % (row["task_key"], row["courier"], float(row["score"]), float(row["willingness"]))
            )

