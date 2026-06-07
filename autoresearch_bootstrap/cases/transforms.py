"""Case transformation helpers."""

from __future__ import print_function


def subset_rows(rows, rng, task_count, courier_count, include_bundles=True, prefer_bundles=False):
    all_tasks = sorted({task for row in rows for task in row["tasks"]})
    all_couriers = sorted({row["courier"] for row in rows})
    selected_tasks = set(rng.sample(all_tasks, min(task_count, len(all_tasks))))
    selected_couriers = set(rng.sample(all_couriers, min(courier_count, len(all_couriers))))
    out = []
    for row in rows:
        if row["courier"] not in selected_couriers:
            continue
        if not set(row["tasks"]).issubset(selected_tasks):
            continue
        if not include_bundles and len(row["tasks"]) > 1:
            continue
        out.append(dict(row))
    if prefer_bundles:
        bundle_rows = [dict(row) for row in rows if len(row["tasks"]) > 1 and row["courier"] in selected_couriers]
        for row in bundle_rows:
            if set(row["tasks"]).issubset(selected_tasks):
                out.append(row)
    return out


def low_willingness(rows, factor=0.60):
    out = []
    for row in rows:
        item = dict(row)
        item["willingness"] = max(0.02, min(0.95, row["willingness"] * factor))
        out.append(item)
    return out


def high_score_noise(rows, rng, scale=0.45):
    out = []
    for row in rows:
        item = dict(row)
        factor = 1.0 + rng.uniform(-scale, scale)
        item["score"] = max(0.01, row["score"] * factor)
        out.append(item)
    return out


def rider_scarce(rows, rng, task_count, courier_count):
    return subset_rows(rows, rng, task_count, max(1, courier_count), include_bundles=True)

