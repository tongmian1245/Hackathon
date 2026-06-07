"""Render single-file candidate solvers."""

from __future__ import print_function

import os
import pprint
import re


DEFAULT_PARAMS = {
    "allow_bundles": True,
    "backup_bonus": 0.0,
    "backup_expected_weight": 650.0,
    "backup_limit": 1,
    "backup_score_weight": 1.0,
    "backup_subset_expected_weight": 650.0,
    "backup_subset_keep": 4,
    "backup_subset_max_size": 2,
    "backup_subset_offer_top": 9,
    "backup_subset_score_weight": 2.8,
    "backup_subset_search": False,
    "augment_backups": False,
    "beam_pool_limit": 240,
    "beam_score_scale": 450.0,
    "beam_width": 80,
    "bundle_bonus": 0.0,
    "coverage_weight": 1000.0,
    "coverage_guard": True,
    "coverage_guard_rounds": 4,
    "coverage_repair_offer_top": 14,
    "coverage_repair_score_scale": 220.0,
    "coverage_repair_weight": 5000.0,
    "courier_polish": True,
    "courier_polish_rounds": 2,
    "courier_polish_top": 12,
    "column_lns": False,
    "expected_weight": 500.0,
    "expected_score_scale": 450.0,
    "extra_backup_limit": 1,
    "lns_beam_width": 70,
    "lns_group_limit": 180,
    "lns_pair_windows": 8,
    "lns_rounds": 2,
    "lns_score_scale": 260.0,
    "lns_windows": 16,
    "max_bundle_size": 4,
    "max_results": 100000,
    "min_backup_gain": 0.0,
    "min_backup_will": 0.0,
    "min_expected": 0.0,
    "min_willingness": 0.0,
    "score_weight": 1.0,
    "score_trim": False,
    "score_trim_expected_loss_weight": 260.0,
    "score_trim_expected_ratio": 0.985,
    "score_trim_max_expected_loss": 0.0,
    "score_trim_min_gain": 0.0,
    "score_trim_rounds": 2,
    "score_trim_top": 14,
    "search_mode": "greedy",
    "selection_score_scale": 450.0,
    "scarce_column_beam": False,
    "scarce_beam_width": 160,
    "scarce_offer_top": 4,
    "scarce_pool_limit": 900,
    "scarce_score_scale": 260.0,
    "single_offer_bias": 0.0,
    "singleton_penalty_augment": True,
    "singleton_penalty_improve_rounds": 3,
    "singleton_penalty_max_group": 3,
    "singleton_penalty_min_gain": 1e-9,
    "singleton_penalty_reject": 100.0,
    "singleton_penalty_solver": False,
    "rider_shadow_price": False,
    "shadow_offer_top": 4,
    "shadow_price_weight": 8.0,
    "will_weight": 80.0,
    "portfolio": False,
}


SOLVER_TEMPLATE = r'''"""Generated offline AutoResearch solver.

This file is standalone, uses only Python standard library, and exposes
solve(input_text: str) -> list.
"""

import time

CONFIG = __CONFIG__
STRATEGIES = __STRATEGIES__


def _parse(input_text):
    lines = input_text.strip().splitlines()
    start = 1 if lines and lines[0].lower().startswith("task_id_list") else 0
    by_group = {}
    for line in lines[start:]:
        parts = line.split("\t")
        if len(parts) < 4:
            continue
        task_key = ",".join(t.strip() for t in parts[0].split(",") if t.strip())
        courier = parts[1].strip()
        if not task_key or not courier:
            continue
        try:
            score = float(parts[2])
            will = float(parts[3])
        except ValueError:
            continue
        tasks = tuple(t for t in task_key.split(",") if t)
        by_group.setdefault(task_key, {"tasks": tasks, "offers": []})["offers"].append((courier, score, will))
    return by_group


def _features(by_group):
    tasks = set()
    couriers = set()
    row_count = 0
    score_sum = 0.0
    score_sq = 0.0
    will_sum = 0.0
    bundle_groups = 0
    for _task_key, info in by_group.items():
        group_tasks = info["tasks"]
        if len(group_tasks) > 1:
            bundle_groups += 1
        for task in group_tasks:
            tasks.add(task)
        for courier, score, will in info["offers"]:
            couriers.add(courier)
            row_count += 1
            score_sum += score
            score_sq += score * score
            will_sum += will
    if row_count:
        score_mean = score_sum / row_count
        variance = max(0.0, score_sq / row_count - score_mean * score_mean)
        avg_w = will_sum / row_count
        score_sd = variance ** 0.5
    else:
        score_mean = 0.0
        avg_w = 0.0
        score_sd = 0.0
    task_count = len(tasks)
    courier_count = len(couriers)
    group_count = len(by_group)
    return {
        "tasks": float(task_count),
        "couriers": float(courier_count),
        "groups": float(group_count),
        "rows": float(row_count),
        "avg_w": avg_w,
        "score_mean": score_mean,
        "score_sd": score_sd,
        "bundle_density": float(bundle_groups) / group_count if group_count else 0.0,
        "task_per_courier": float(task_count) / courier_count if courier_count else 0.0,
    }


def _condition_ok(features, strategy):
    conditions = dict(strategy.get("conditions") or {})
    for key in [
        "min_tasks",
        "max_tasks",
        "min_couriers",
        "max_couriers",
        "min_rows",
        "max_rows",
        "min_avg_w",
        "max_avg_w",
        "min_score_sd",
        "max_score_sd",
        "min_bundle_density",
        "max_bundle_density",
        "min_task_per_courier",
        "max_task_per_courier",
    ]:
        if key in strategy and key not in conditions:
            conditions[key] = strategy[key]
    for key, value in conditions.items():
        try:
            threshold = float(value)
        except (TypeError, ValueError):
            continue
        if key.startswith("min_"):
            metric = key[4:]
            if float(features.get(metric, 0.0)) < threshold:
                return False
        elif key.startswith("max_"):
            metric = key[4:]
            if float(features.get(metric, 0.0)) > threshold:
                return False
    return True


def _expected(wills, task_count):
    reject = 1.0
    for will in wills:
        if will < 0.0:
            will = 0.0
        if will > 1.0:
            will = 1.0
        reject *= 1.0 - will
    return task_count * (1.0 - reject)


def _offer_value(score, will, task_count, cfg):
    return cfg.get("will_weight", 80.0) * will * task_count - cfg.get("score_weight", 1.0) * score + cfg.get("single_offer_bias", 0.0)


def _courier_shadow_prices(by_group, cfg):
    if not cfg.get("rider_shadow_price", False):
        return {}
    top = max(1, int(cfg.get("shadow_offer_top", 4)))
    demand = {}
    for _task_key, info in by_group.items():
        task_count = max(1, len(info["tasks"]))
        ranked = []
        for courier, score, will in info["offers"]:
            ranked.append((courier, score, will, _offer_value(score, will, task_count, cfg)))
        ranked.sort(key=lambda item: (item[3], item[2], -item[1]), reverse=True)
        for rank, row in enumerate(ranked[:top]):
            demand[row[0]] = demand.get(row[0], 0.0) + float(top - rank) / float(top)
    weight = float(cfg.get("shadow_price_weight", 8.0))
    return dict((courier, max(0.0, demand_value - 1.0) * weight) for courier, demand_value in demand.items())


def _choice_metrics(choice, task_count, cfg, shadow_prices):
    wills = [item[2] for item in choice]
    score_sum = sum(item[1] for item in choice)
    expected = _expected(wills, task_count)
    score_weight = float(cfg.get("score_weight", 1.0))
    expected_weight = float(cfg.get("expected_weight", 500.0))
    if len(choice) > 1:
        score_weight = float(cfg.get("backup_subset_score_weight", cfg.get("backup_score_weight", score_weight)))
        expected_weight = float(cfg.get("backup_subset_expected_weight", cfg.get("backup_expected_weight", expected_weight)))
    shadow_cost = sum(float(shadow_prices.get(item[0], 0.0)) for item in choice)
    value = (
        cfg.get("coverage_weight", 1000.0) * task_count
        + expected_weight * expected
        - score_weight * score_sum
        + cfg.get("bundle_bonus", 0.0) * max(0, task_count - 1)
        + cfg.get("backup_bonus", 0.0) * max(0, len(choice) - 1)
        - shadow_cost
    )
    return value, expected, score_sum, shadow_cost


def _iter_offer_choices(offers, max_size):
    n = len(offers)
    for i in range(n):
        yield [offers[i]]
    if max_size >= 2:
        for i in range(n):
            for j in range(i + 1, n):
                yield [offers[i], offers[j]]
    if max_size >= 3:
        for i in range(n):
            for j in range(i + 1, min(n, i + 8)):
                for k in range(j + 1, min(n, j + 8)):
                    yield [offers[i], offers[j], offers[k]]


def _backup_subset_choices(offers, task_count, cfg, shadow_prices):
    backup_limit = max(1, int(cfg.get("backup_limit", 1)))
    if not cfg.get("backup_subset_search", False):
        return [offers[:backup_limit]]
    top = max(backup_limit, int(cfg.get("backup_subset_offer_top", 9)))
    keep = max(1, int(cfg.get("backup_subset_keep", 4)))
    max_size = max(1, min(3, int(cfg.get("backup_subset_max_size", max(backup_limit, 2)))))
    scale = float(cfg.get("backup_subset_score_scale", cfg.get("selection_score_scale", 450.0)) or 450.0)
    pool_by_courier = {}
    for row in offers[:top]:
        pool_by_courier[row[0]] = row
    for row in sorted(offers, key=lambda item: (item[1], -item[2]))[:top]:
        pool_by_courier[row[0]] = row
    for row in sorted(offers, key=lambda item: (item[2] - item[1] / max(1.0, scale), item[2], -item[1]), reverse=True)[:top]:
        pool_by_courier[row[0]] = row
    pool = list(pool_by_courier.values())
    pool.sort(key=lambda item: (item[2] - item[1] / max(1.0, scale), item[2], -item[1]), reverse=True)
    pool = pool[: max(top, max_size)]
    records = []
    seen = set()
    for choice in _iter_offer_choices(pool, max_size):
        key = tuple(sorted(item[0] for item in choice))
        if key in seen:
            continue
        seen.add(key)
        value, expected, score_sum, shadow_cost = _choice_metrics(choice, task_count, cfg, shadow_prices)
        records.append((value, choice, expected, score_sum, shadow_cost))
    records.sort(key=lambda rec: (rec[0], rec[2], -rec[3], -len(rec[1])), reverse=True)
    pruned = []
    for rec in records:
        _value, choice, expected, score_sum, shadow_cost = rec
        dominated = False
        for kept in pruned:
            _kv, kept_choice, kept_expected, kept_score, kept_shadow = kept
            if (
                kept_expected + 1e-9 >= expected
                and kept_score <= score_sum + 1e-9
                and kept_shadow <= shadow_cost + 1e-9
                and len(kept_choice) <= len(choice)
            ):
                if kept_expected > expected + 1e-9 or kept_score < score_sum - 1e-9 or len(kept_choice) < len(choice):
                    dominated = True
                    break
        if dominated:
            continue
        pruned.append(rec)
        if len(pruned) >= keep:
            break
    if not pruned and offers:
        pruned.append((_choice_metrics(offers[:backup_limit], task_count, cfg, shadow_prices)[0], offers[:backup_limit], 0.0, 0.0, 0.0))
    return [rec[1] for rec in pruned]


def _prepare_groups(by_group, cfg):
    groups = []
    max_bundle = int(cfg.get("max_bundle_size", 4))
    min_will = float(cfg.get("min_willingness", 0.0))
    allow_bundles = bool(cfg.get("allow_bundles", True))
    backup_limit = max(1, int(cfg.get("backup_limit", 1)))
    shadow_prices = _courier_shadow_prices(by_group, cfg)
    for task_key, info in by_group.items():
        tasks = info["tasks"]
        if len(tasks) > max_bundle:
            continue
        if len(tasks) > 1 and not allow_bundles:
            continue
        offers = []
        for courier, score, will in info["offers"]:
            if will < min_will:
                continue
            offers.append((courier, score, will, _offer_value(score, will, len(tasks), cfg)))
        if not offers:
            continue
        offers.sort(key=lambda item: (item[3], item[2], -item[1]), reverse=True)
        offers = offers[: max(backup_limit * 6, int(cfg.get("backup_subset_offer_top", 9)), 6)]
        for choice_idx, chosen in enumerate(_backup_subset_choices(offers, len(tasks), cfg, shadow_prices)):
            if not chosen:
                continue
            value, expected, score_sum, shadow_cost = _choice_metrics(chosen, len(tasks), cfg, shadow_prices)
            if expected < cfg.get("min_expected", 0.0):
                continue
            group = {
                "task_key": task_key,
                "tasks": tasks,
                "offers": offers,
                "value": value,
                "expected": expected,
                "score": score_sum,
                "shadow": shadow_cost,
            }
            if cfg.get("backup_subset_search", False):
                group["fixed_couriers"] = [item[0] for item in chosen]
                group["choice_idx"] = choice_idx
            groups.append(group)
    groups.sort(key=lambda g: (g["value"], g["expected"], -g["score"], len(g["tasks"])), reverse=True)
    return groups


def _choose_group_couriers(group, used_couriers, backup_limit):
    fixed = group.get("fixed_couriers")
    if fixed:
        for courier in fixed:
            if courier in used_couriers:
                return [], 0.0, 0.0
        return list(fixed), float(group.get("score", 0.0)), float(group.get("expected", 0.0))
    couriers = []
    score = 0.0
    wills = []
    for courier, row_score, will, _value in group["offers"]:
        if courier in used_couriers:
            continue
        couriers.append(courier)
        score += row_score
        wills.append(will)
        if len(couriers) >= backup_limit:
            break
    if not couriers:
        return [], 0.0, 0.0
    return couriers, score, _expected(wills, len(group["tasks"]))


def _run_strategy(by_group, cfg, deadline):
    if cfg.get("singleton_penalty_solver"):
        singleton_result = _run_singleton_penalty_strategy(by_group, cfg, deadline)
        if singleton_result:
            return singleton_result
    mode = str(cfg.get("search_mode", "greedy")).lower()
    if mode in ("scarce_column_beam", "scarce_beam") or cfg.get("scarce_column_beam", False):
        scarce_result = _run_scarce_column_strategy(by_group, cfg, deadline)
        if scarce_result:
            return scarce_result
    if mode in ("column_lns", "lns", "deep_beam") or cfg.get("column_lns", False):
        return _run_column_lns_strategy(by_group, cfg, deadline)
    if mode == "beam":
        return _run_beam_strategy(by_group, cfg, deadline)
    groups = _prepare_groups(by_group, cfg)
    used_tasks = set()
    used_couriers = set()
    selected = []
    backup_limit = max(1, int(cfg.get("backup_limit", 1)))
    max_results = int(cfg.get("max_results", 100000))
    for group in groups:
        if time.time() > deadline:
            break
        if any(task in used_tasks for task in group["tasks"]):
            continue
        couriers, score, expected = _choose_group_couriers(group, used_couriers, backup_limit)
        if not couriers:
            continue
        for task in group["tasks"]:
            used_tasks.add(task)
        for courier in couriers:
            used_couriers.add(courier)
        selected.append({"task_key": group["task_key"], "tasks": group["tasks"], "couriers": couriers, "score": score, "expected": expected})
        if len(selected) >= max_results:
            break
    selected = _repair_selected(groups, selected, backup_limit, deadline)
    selected = _ensure_task_coverage(by_group, selected, cfg, deadline)
    selected = _augment_selected(by_group, selected, cfg, deadline)
    selected = _polish_couriers(by_group, selected, cfg, deadline)
    selected = _trim_score_selected(by_group, selected, cfg, deadline)
    return [(item["task_key"], item["couriers"]) for item in selected]


def _run_beam_strategy(by_group, cfg, deadline):
    groups = _prepare_groups(by_group, cfg)
    selected = _beam_select_groups(groups, cfg, deadline)
    selected = _repair_selected(groups, selected, max(1, int(cfg.get("backup_limit", 1))), deadline)
    selected = _ensure_task_coverage(by_group, selected, cfg, deadline)
    selected = _augment_selected(by_group, selected, cfg, deadline)
    selected = _polish_couriers(by_group, selected, cfg, deadline)
    selected = _trim_score_selected(by_group, selected, cfg, deadline)
    return [(item["task_key"], item["couriers"]) for item in selected]


def _beam_select_groups(groups, cfg, deadline):
    pool_limit = max(20, int(cfg.get("beam_pool_limit", 240)))
    beam_width = max(8, int(cfg.get("beam_width", 80)))
    backup_limit = max(1, int(cfg.get("backup_limit", 1)))
    task_to_bit = {}
    for group in groups[:pool_limit]:
        for task in group["tasks"]:
            if task not in task_to_bit:
                task_to_bit[task] = 1 << len(task_to_bit)
    for group in groups:
        mask = 0
        for task in group["tasks"]:
            mask |= task_to_bit.get(task, 0)
        group["mask"] = mask
    groups = groups[:pool_limit]
    beam = [(0, 0.0, 0.0, tuple(), frozenset())]
    for group in groups:
        if time.time() > deadline:
            break
        group_mask = group.get("mask", 0)
        if not group_mask:
            continue
        expanded = list(beam)
        for mask, expected_sum, score_sum, selected_tuple, used_couriers in beam:
            if mask & group_mask:
                continue
            couriers, score, expected = _choose_group_couriers(group, used_couriers, backup_limit)
            if not couriers:
                continue
            new_item = {
                "task_key": group["task_key"],
                "tasks": group["tasks"],
                "couriers": couriers,
                "score": score,
                "expected": expected,
            }
            expanded.append((
                mask | group_mask,
                expected_sum + expected,
                score_sum + score,
                selected_tuple + (new_item,),
                frozenset(list(used_couriers) + list(couriers)),
            ))
        beam = _trim_beam(expanded, beam_width, cfg)
    best = max(beam, key=lambda state: _state_rank(state, cfg))
    return list(best[3])


def _run_column_lns_strategy(by_group, cfg, deadline):
    groups = _prepare_groups(by_group, cfg)
    backup_limit = max(1, int(cfg.get("backup_limit", 1)))
    selected = _beam_select_groups(groups, cfg, deadline)
    selected = _repair_selected(groups, selected, backup_limit, deadline)
    selected = _ensure_task_coverage(by_group, selected, cfg, deadline)
    selected = _augment_selected(by_group, selected, cfg, deadline)
    selected = _polish_couriers(by_group, selected, cfg, deadline)
    selected = _column_lns_selected(groups, selected, cfg, deadline)
    selected = _ensure_task_coverage(by_group, selected, cfg, deadline)
    selected = _augment_selected(by_group, selected, cfg, deadline)
    selected = _polish_couriers(by_group, selected, cfg, deadline)
    selected = _trim_score_selected(by_group, selected, cfg, deadline)
    return [(item["task_key"], item["couriers"]) for item in selected]


def _run_scarce_column_strategy(by_group, cfg, deadline):
    columns, task_to_bit = _prepare_scarce_columns(by_group, cfg, deadline)
    if not columns:
        return []
    beam_width = max(16, int(cfg.get("scarce_beam_width", 160)))
    full_mask = 0
    for bit in task_to_bit.values():
        full_mask |= bit
    beam = [(0, 0.0, 0.0, tuple(), frozenset())]
    for col in columns:
        if time.time() > deadline:
            break
        expanded = list(beam)
        col_mask = col["mask"]
        for mask, expected_sum, score_sum, selected_tuple, used_couriers in beam:
            if mask & col_mask:
                continue
            courier = col["courier"]
            if courier in used_couriers:
                continue
            item = {
                "task_key": col["task_key"],
                "tasks": col["tasks"],
                "couriers": [courier],
                "score": col["score"],
                "expected": col["expected"],
            }
            expanded.append((
                mask | col_mask,
                expected_sum + col["expected"],
                score_sum + col["score"],
                selected_tuple + (item,),
                frozenset(list(used_couriers) + [courier]),
            ))
        beam = _trim_scarce_beam(expanded, beam_width, cfg)
    best = max(beam, key=lambda state: _scarce_state_rank(state, cfg))
    selected = list(best[3])
    selected = _ensure_task_coverage(by_group, selected, cfg, deadline)
    selected = _polish_couriers(by_group, selected, cfg, deadline)
    selected = _trim_score_selected(by_group, selected, cfg, deadline)
    return [(item["task_key"], item["couriers"]) for item in selected]


def _prepare_scarce_columns(by_group, cfg, deadline):
    tasks_all = []
    for info in by_group.values():
        for task in info["tasks"]:
            if task not in tasks_all:
                tasks_all.append(task)
    task_to_bit = dict((task, 1 << idx) for idx, task in enumerate(tasks_all))
    max_bundle = int(cfg.get("max_bundle_size", 4))
    allow_bundles = bool(cfg.get("allow_bundles", True))
    offer_top = max(1, int(cfg.get("scarce_offer_top", 4)))
    pool_limit = max(50, int(cfg.get("scarce_pool_limit", 900)))
    score_scale = float(cfg.get("scarce_score_scale", cfg.get("selection_score_scale", 260.0)) or 260.0)
    columns = []
    for task_key, info in by_group.items():
        if time.time() > deadline:
            break
        tasks = tuple(info["tasks"])
        if not tasks or len(tasks) > max_bundle:
            continue
        if len(tasks) > 1 and not allow_bundles:
            continue
        mask = 0
        for task in tasks:
            mask |= task_to_bit.get(task, 0)
        if not mask:
            continue
        ranked = []
        for courier, score, will in info["offers"]:
            expected = _expected([will], len(tasks))
            value = (
                float(cfg.get("coverage_weight", 1600.0)) * len(tasks)
                + float(cfg.get("expected_weight", 300.0)) * expected
                - float(cfg.get("score_weight", 2.5)) * score
                + float(cfg.get("bundle_bonus", 300.0)) * max(0, len(tasks) - 1)
            )
            local_rank = (value, len(tasks), expected - score / max(1.0, score_scale), -score, will)
            ranked.append((local_rank, courier, score, will, expected))
        ranked.sort(reverse=True)
        keep = {}
        for _rank, courier, score, will, expected in ranked[: max(offer_top * 3, offer_top)]:
            old = keep.get(courier)
            if old is None or (expected - score / max(1.0, score_scale), -score) > old[0]:
                keep[courier] = ((expected - score / max(1.0, score_scale), -score), score, will, expected)
            if len(keep) >= offer_top:
                break
        for courier, (_rk, score, will, expected) in keep.items():
            columns.append({
                "task_key": task_key,
                "tasks": tasks,
                "courier": courier,
                "score": score,
                "will": will,
                "expected": expected,
                "mask": mask,
                "value": (
                    float(cfg.get("coverage_weight", 1600.0)) * len(tasks)
                    + float(cfg.get("expected_weight", 300.0)) * expected
                    - float(cfg.get("score_weight", 2.5)) * score
                    + float(cfg.get("bundle_bonus", 300.0)) * max(0, len(tasks) - 1)
                ),
            })
    columns.sort(key=lambda col: (col["value"], len(col["tasks"]), col["expected"], -col["score"]), reverse=True)
    return columns[:pool_limit], task_to_bit


def _scarce_state_rank(state, cfg):
    mask, expected_sum, score_sum, selected_tuple, _used = state
    scale = float(cfg.get("scarce_score_scale", cfg.get("selection_score_scale", 260.0)) or 260.0)
    return (_popcount(mask), expected_sum - score_sum / max(1.0, scale), expected_sum, -score_sum, -len(selected_tuple))


def _trim_scarce_beam(states, beam_width, cfg):
    ordered = sorted(states, key=lambda state: _scarce_state_rank(state, cfg), reverse=True)
    out = []
    mask_seen = {}
    for state in ordered:
        mask = state[0]
        count = mask_seen.get(mask, 0)
        if count >= 3:
            continue
        mask_seen[mask] = count + 1
        out.append(state)
        if len(out) >= beam_width:
            break
    return out


def _popcount(value):
    try:
        return int(value).bit_count()
    except AttributeError:
        return bin(int(value)).count("1")


def _state_rank(state, cfg):
    mask, expected_sum, score_sum, selected_tuple, _used = state
    scale = float(cfg.get("beam_score_scale", cfg.get("selection_score_scale", 450.0)) or 450.0)
    utility = expected_sum - score_sum / max(1.0, scale)
    return (_popcount(mask), utility, expected_sum, -score_sum, -len(selected_tuple))


def _trim_beam(states, beam_width, cfg):
    ordered = sorted(states, key=lambda state: _state_rank(state, cfg), reverse=True)
    out = []
    mask_seen = {}
    for state in ordered:
        mask = state[0]
        count = mask_seen.get(mask, 0)
        if count >= 2:
            continue
        mask_seen[mask] = count + 1
        out.append(state)
        if len(out) >= beam_width:
            break
    return out


def _selected_rank(selected, cfg):
    covered = set()
    expected = 0.0
    score = 0.0
    for item in selected:
        for task in item.get("tasks", ()):
            covered.add(task)
        expected += float(item.get("expected", 0.0))
        score += float(item.get("score", 0.0))
    scale = float(cfg.get("lns_score_scale", cfg.get("selection_score_scale", 260.0)) or 260.0)
    return (len(covered), expected - score / max(1.0, scale), expected, -score, -len(selected))


def _column_lns_selected(groups, selected, cfg, deadline):
    if not cfg.get("column_lns", False):
        return selected
    if not selected:
        return selected
    rounds = max(1, int(cfg.get("lns_rounds", 2)))
    windows = max(1, int(cfg.get("lns_windows", 16)))
    pair_windows = max(0, int(cfg.get("lns_pair_windows", 8)))
    for _round in range(rounds):
        if time.time() > deadline:
            break
        changed = False
        order = sorted(
            range(len(selected)),
            key=lambda idx: (
                float(selected[idx].get("score", 0.0)) / max(1, len(selected[idx].get("tasks", ()))),
                -float(selected[idx].get("expected", 0.0)) / max(1, len(selected[idx].get("tasks", ()))),
            ),
            reverse=True,
        )
        candidate_windows = [[idx] for idx in order[:windows]]
        top = order[: max(2, min(len(order), pair_windows))]
        for a_pos in range(len(top)):
            for b_pos in range(a_pos + 1, min(len(top), a_pos + 5)):
                candidate_windows.append([top[a_pos], top[b_pos]])
                if len(candidate_windows) >= windows + pair_windows:
                    break
            if len(candidate_windows) >= windows + pair_windows:
                break
        for remove_indices in candidate_windows:
            if time.time() > deadline:
                break
            rebuilt = _lns_rebuild_window(groups, selected, remove_indices, cfg, deadline)
            if rebuilt is None:
                continue
            if _selected_rank(rebuilt, cfg) > _selected_rank(selected, cfg):
                selected = rebuilt
                changed = True
                break
        if not changed:
            break
    return selected


def _lns_rebuild_window(groups, selected, remove_indices, cfg, deadline):
    remove_set = set(remove_indices)
    fixed = []
    target_tasks = set()
    old_covered = set()
    for idx, item in enumerate(selected):
        tasks = set(item.get("tasks", ()))
        old_covered.update(tasks)
        if idx in remove_set:
            target_tasks.update(tasks)
        else:
            fixed.append(item)
    if not target_tasks:
        return None
    fixed_tasks = set()
    fixed_couriers = set()
    for item in fixed:
        for task in item.get("tasks", ()):
            fixed_tasks.add(task)
        for courier in item.get("couriers", ()):
            fixed_couriers.add(courier)
    target_tasks = target_tasks - fixed_tasks
    if not target_tasks:
        return None
    target_to_bit = dict((task, 1 << pos) for pos, task in enumerate(sorted(target_tasks)))
    full_mask = 0
    for task in target_tasks:
        full_mask |= target_to_bit[task]
    backup_limit = max(1, int(cfg.get("backup_limit", 1)))
    limit = max(20, int(cfg.get("lns_group_limit", 180)))
    beam_width = max(8, int(cfg.get("lns_beam_width", 70)))
    candidates = []
    for group in groups:
        if time.time() > deadline:
            return None
        task_set = set(group.get("tasks", ()))
        if not task_set:
            continue
        if task_set & fixed_tasks:
            continue
        if not task_set.issubset(target_tasks):
            continue
        mask = 0
        for task in task_set:
            mask |= target_to_bit.get(task, 0)
        if not mask:
            continue
        candidates.append((group, mask))
    candidates.sort(key=lambda gm: (gm[0].get("value", 0.0), gm[0].get("expected", 0.0), -gm[0].get("score", 0.0)), reverse=True)
    candidates = candidates[:limit]
    beam = [(0, 0.0, 0.0, tuple(), frozenset(fixed_couriers))]
    for group, group_mask in candidates:
        if time.time() > deadline:
            return None
        expanded = list(beam)
        for mask, expected_sum, score_sum, selected_tuple, used_couriers in beam:
            if mask & group_mask:
                continue
            couriers, score, expected = _choose_group_couriers(group, used_couriers, backup_limit)
            if not couriers:
                continue
            new_item = {
                "task_key": group["task_key"],
                "tasks": group["tasks"],
                "couriers": couriers,
                "score": score,
                "expected": expected,
            }
            expanded.append((
                mask | group_mask,
                expected_sum + expected,
                score_sum + score,
                selected_tuple + (new_item,),
                frozenset(list(used_couriers) + list(couriers)),
            ))
        beam = _trim_beam(expanded, beam_width, cfg)
    best = max(beam, key=lambda state: _state_rank(state, cfg))
    if best[0] != full_mask:
        return None
    rebuilt = fixed + list(best[3])
    new_covered = set()
    for item in rebuilt:
        for task in item.get("tasks", ()):
            new_covered.add(task)
    if len(new_covered) < len(old_covered):
        return None
    return rebuilt


def _ensure_task_coverage(by_group, selected, cfg, deadline):
    if not cfg.get("coverage_guard", True):
        return selected
    all_tasks = set()
    for info in by_group.values():
        for task in info["tasks"]:
            all_tasks.add(task)
    if not all_tasks:
        return selected
    max_bundle = int(cfg.get("max_bundle_size", 4))
    allow_bundles = bool(cfg.get("allow_bundles", True))
    rounds = max(1, int(cfg.get("coverage_guard_rounds", 4)))
    offer_top = max(1, int(cfg.get("coverage_repair_offer_top", 14)))
    for _round in range(rounds):
        if time.time() > deadline:
            break
        task_owner, courier_owner, covered = _ownership(selected)
        uncovered = all_tasks - covered
        if not uncovered:
            break
        best = None
        for task_key, info in by_group.items():
            if time.time() > deadline:
                break
            tasks = tuple(info["tasks"])
            task_set = set(tasks)
            if not (task_set & uncovered):
                continue
            if len(tasks) > max_bundle:
                continue
            if len(tasks) > 1 and not allow_bundles:
                continue
            ranked_offers = sorted(info["offers"], key=lambda row: (row[2] - row[1] / max(1.0, float(cfg.get("coverage_repair_score_scale", 220.0))), row[2], -row[1]), reverse=True)
            for courier, score, will in ranked_offers[:offer_top]:
                conflicts = set()
                for task in task_set:
                    if task in task_owner:
                        conflicts.add(task_owner[task])
                if courier in courier_owner:
                    conflicts.add(courier_owner[courier])
                old_tasks = set()
                old_score = 0.0
                old_expected = 0.0
                for idx in conflicts:
                    old_tasks.update(selected[idx]["tasks"])
                    old_score += selected[idx].get("score", 0.0)
                    old_expected += selected[idx].get("expected", 0.0)
                new_covered = (covered - old_tasks) | task_set
                coverage_gain = len(new_covered) - len(covered)
                if coverage_gain <= 0:
                    continue
                expected = _expected([will], len(tasks))
                score_delta = score - old_score
                expected_delta = expected - old_expected
                rank = (
                    coverage_gain,
                    float(cfg.get("coverage_repair_weight", 5000.0)) * coverage_gain
                    + float(cfg.get("expected_weight", 500.0)) * expected_delta
                    - float(cfg.get("score_weight", 1.0)) * score_delta
                    - 0.01 * score,
                    expected_delta,
                    -score_delta,
                )
                if best is None or rank > best[0]:
                    best = (
                        rank,
                        conflicts,
                        {
                            "task_key": task_key,
                            "tasks": tasks,
                            "couriers": [courier],
                            "score": score,
                            "expected": expected,
                        },
                    )
        if best is None:
            break
        _rank, conflicts, new_item = best
        if conflicts:
            selected = [item for idx, item in enumerate(selected) if idx not in conflicts]
        selected.append(new_item)
    return selected


def _ownership(selected):
    task_owner = {}
    courier_owner = {}
    covered = set()
    for idx, item in enumerate(selected):
        for task in item["tasks"]:
            task_owner[task] = idx
            covered.add(task)
        for courier in item["couriers"]:
            courier_owner[courier] = idx
    return task_owner, courier_owner, covered


def _augment_selected(by_group, selected, cfg, deadline):
    if not cfg.get("augment_backups"):
        return selected
    if not selected:
        return selected
    limit = max(int(cfg.get("backup_limit", 1)), int(cfg.get("extra_backup_limit", 1)))
    if limit <= 1:
        return selected
    min_will = float(cfg.get("min_backup_will", 0.0))
    min_gain = float(cfg.get("min_backup_gain", 0.0))
    expected_weight = float(cfg.get("backup_expected_weight", cfg.get("expected_weight", 650.0)))
    score_weight = float(cfg.get("backup_score_weight", cfg.get("score_weight", 1.0)))
    used = set()
    for item in selected:
        for courier in item["couriers"]:
            used.add(courier)
    order = sorted(range(len(selected)), key=lambda idx: (selected[idx].get("expected", 0.0) / max(1, len(selected[idx]["tasks"])), -len(selected[idx]["tasks"])))
    for idx in order:
        if time.time() > deadline:
            break
        item = selected[idx]
        if len(item["couriers"]) >= limit:
            continue
        info = by_group.get(item["task_key"])
        if not info:
            continue
        task_count = max(1, len(item["tasks"]))
        current_expected = float(item.get("expected", 0.0))
        current_reject = max(0.0, min(1.0, 1.0 - current_expected / float(task_count)))
        offers = sorted(info["offers"], key=lambda row: (row[2] * expected_weight - row[1] * score_weight, row[2], -row[1]), reverse=True)
        for courier, score, will in offers:
            if time.time() > deadline:
                break
            if len(item["couriers"]) >= limit:
                break
            if courier in used or courier in item["couriers"] or will < min_will:
                continue
            delta_expected = task_count * current_reject * max(0.0, min(1.0, will))
            gain = expected_weight * delta_expected - score_weight * score + float(cfg.get("backup_bonus", 0.0))
            if gain < min_gain:
                continue
            item["couriers"].append(courier)
            item["score"] = float(item.get("score", 0.0)) + score
            item["expected"] = current_expected + delta_expected
            current_expected = item["expected"]
            current_reject *= 1.0 - max(0.0, min(1.0, will))
            used.add(courier)
    return selected


def _polish_couriers(by_group, selected, cfg, deadline):
    if not cfg.get("courier_polish", True):
        return selected
    if not selected:
        return selected
    limit = max(int(cfg.get("backup_limit", 1)), int(cfg.get("extra_backup_limit", cfg.get("backup_limit", 1))))
    limit = max(1, min(3, limit))
    top = max(limit, int(cfg.get("courier_polish_top", 12)))
    scale = float(cfg.get("polish_score_scale", cfg.get("selection_score_scale", 450.0)) or 450.0)
    rounds = max(1, int(cfg.get("courier_polish_rounds", 2)))
    for _round in range(rounds):
        if time.time() > deadline:
            break
        changed = False
        used_all = set()
        for item in selected:
            for courier in item["couriers"]:
                used_all.add(courier)
        order = sorted(range(len(selected)), key=lambda idx: (-len(selected[idx]["tasks"]), selected[idx].get("score", 0.0)))
        for idx in order:
            if time.time() > deadline:
                break
            item = selected[idx]
            info = by_group.get(item["task_key"])
            if not info:
                continue
            released = set(item["couriers"])
            used = set(used_all)
            for courier in released:
                used.discard(courier)
            offers = []
            for courier, score, will in info["offers"]:
                if courier in used:
                    continue
                offers.append((courier, score, will))
            if not offers:
                continue
            offers.sort(key=lambda row: (row[2] - row[1] / max(1.0, scale), row[2], -row[1]), reverse=True)
            offers = offers[:top]
            current_rank = _courier_choice_rank(item["couriers"], info, len(item["tasks"]), scale)
            best_rank = current_rank
            best_choice = list(item["couriers"])
            n = len(offers)
            for i in range(n):
                choice1 = [offers[i][0]]
                rank1 = _courier_choice_rank(choice1, info, len(item["tasks"]), scale)
                if rank1 > best_rank:
                    best_rank = rank1
                    best_choice = choice1
                if limit >= 2:
                    for j in range(i + 1, n):
                        choice2 = [offers[i][0], offers[j][0]]
                        rank2 = _courier_choice_rank(choice2, info, len(item["tasks"]), scale)
                        if rank2 > best_rank:
                            best_rank = rank2
                            best_choice = choice2
                if limit >= 3:
                    for j in range(i + 1, min(n, i + 7)):
                        for k in range(j + 1, min(n, j + 7)):
                            choice3 = [offers[i][0], offers[j][0], offers[k][0]]
                            rank3 = _courier_choice_rank(choice3, info, len(item["tasks"]), scale)
                            if rank3 > best_rank:
                                best_rank = rank3
                                best_choice = choice3
            if best_choice != item["couriers"]:
                score, expected = _score_choice(best_choice, info, len(item["tasks"]))
                for courier in item["couriers"]:
                    used_all.discard(courier)
                for courier in best_choice:
                    used_all.add(courier)
                item["couriers"] = best_choice
                item["score"] = score
                item["expected"] = expected
                changed = True
        if not changed:
            break
    return selected


def _score_choice(couriers, info, task_count):
    offer_map = dict((c, (s, w)) for c, s, w in info["offers"])
    score = 0.0
    wills = []
    for courier in couriers:
        if courier not in offer_map:
            continue
        row_score, will = offer_map[courier]
        score += row_score
        wills.append(will)
    return score, _expected(wills, task_count)


def _trim_score_selected(by_group, selected, cfg, deadline):
    if not cfg.get("score_trim", False):
        return selected
    if not selected:
        return selected
    limit = max(int(cfg.get("backup_limit", 1)), int(cfg.get("extra_backup_limit", cfg.get("backup_limit", 1))))
    limit = max(1, min(3, limit))
    top = max(limit, int(cfg.get("score_trim_top", 14)))
    ratio = float(cfg.get("score_trim_expected_ratio", 0.985))
    max_loss = float(cfg.get("score_trim_max_expected_loss", 0.0))
    loss_weight = float(cfg.get("score_trim_expected_loss_weight", 260.0))
    min_gain = float(cfg.get("score_trim_min_gain", 0.0))
    rounds = max(1, int(cfg.get("score_trim_rounds", 2)))
    scale = float(cfg.get("selection_score_scale", cfg.get("expected_score_scale", 450.0)) or 450.0)
    for _round in range(rounds):
        if time.time() > deadline:
            break
        changed = False
        used_all = set()
        for item in selected:
            for courier in item["couriers"]:
                used_all.add(courier)
        order = sorted(range(len(selected)), key=lambda idx: selected[idx].get("score", 0.0), reverse=True)
        for idx in order:
            if time.time() > deadline:
                break
            item = selected[idx]
            info = by_group.get(item["task_key"])
            if not info:
                continue
            current_score, current_expected = _score_choice(item["couriers"], info, len(item["tasks"]))
            item["score"] = current_score
            item["expected"] = current_expected
            used_other = set(used_all)
            for courier in item["couriers"]:
                used_other.discard(courier)
            offers = _score_trim_offer_pool(info, used_other, top, scale)
            if not offers:
                continue
            best_rank = None
            best_choice = None
            n = len(offers)
            for i in range(n):
                choice1 = [offers[i][0]]
                rank1 = _score_trim_choice_rank(choice1, info, len(item["tasks"]), current_score, current_expected, ratio, max_loss, loss_weight, min_gain)
                if rank1 is not None and (best_rank is None or rank1 > best_rank):
                    best_rank = rank1
                    best_choice = choice1
                if limit >= 2:
                    for j in range(i + 1, n):
                        choice2 = [offers[i][0], offers[j][0]]
                        rank2 = _score_trim_choice_rank(choice2, info, len(item["tasks"]), current_score, current_expected, ratio, max_loss, loss_weight, min_gain)
                        if rank2 is not None and (best_rank is None or rank2 > best_rank):
                            best_rank = rank2
                            best_choice = choice2
                if limit >= 3:
                    for j in range(i + 1, min(n, i + 7)):
                        for k in range(j + 1, min(n, j + 7)):
                            choice3 = [offers[i][0], offers[j][0], offers[k][0]]
                            rank3 = _score_trim_choice_rank(choice3, info, len(item["tasks"]), current_score, current_expected, ratio, max_loss, loss_weight, min_gain)
                            if rank3 is not None and (best_rank is None or rank3 > best_rank):
                                best_rank = rank3
                                best_choice = choice3
            if best_choice is None or best_choice == item["couriers"]:
                continue
            new_score, new_expected = _score_choice(best_choice, info, len(item["tasks"]))
            for courier in item["couriers"]:
                used_all.discard(courier)
            for courier in best_choice:
                used_all.add(courier)
            item["couriers"] = best_choice
            item["score"] = new_score
            item["expected"] = new_expected
            changed = True
        if not changed:
            break
    return selected


def _score_trim_offer_pool(info, used_other, top, scale):
    by_courier = {}
    offers = []
    for courier, score, will in info["offers"]:
        if courier in used_other:
            continue
        row = (courier, score, will)
        offers.append(row)
    if not offers:
        return []
    for row in sorted(offers, key=lambda r: (r[1], -r[2]))[:top]:
        by_courier[row[0]] = row
    for row in sorted(offers, key=lambda r: (r[2] - r[1] / max(1.0, scale), r[2], -r[1]), reverse=True)[:top]:
        by_courier[row[0]] = row
    return list(by_courier.values())


def _score_trim_choice_rank(couriers, info, task_count, current_score, current_expected, ratio, max_loss, loss_weight, min_gain):
    score, expected = _score_choice(couriers, info, task_count)
    score_gain = current_score - score
    if score_gain <= min_gain:
        return None
    min_expected = current_expected * ratio
    if expected + max_loss + 1e-9 < min_expected:
        return None
    expected_loss = max(0.0, current_expected - expected)
    gain = score_gain - loss_weight * expected_loss
    if gain <= 0.0:
        return None
    return (gain, score_gain, expected, -score, -len(couriers))


def _run_singleton_penalty_strategy(by_group, cfg, deadline):
    tasks = set()
    by_task = {}
    couriers = set()
    for _task_key, info in by_group.items():
        for task in info["tasks"]:
            tasks.add(task)
        if len(info["tasks"]) != 1:
            continue
        task = info["tasks"][0]
        row_map = by_task.setdefault(task, {})
        for courier, score, will in info["offers"]:
            old = row_map.get(courier)
            if old is None or _singleton_group_cost([(courier, score, will)], cfg) < _singleton_group_cost([old], cfg):
                row_map[courier] = (courier, score, will)
                couriers.add(courier)
    if not tasks or len(by_task) < len(tasks) or len(couriers) < len(tasks):
        return []
    task_list = sorted(tasks)
    courier_list = sorted(couriers)
    assignment = _hungarian_singleton(task_list, courier_list, by_task, cfg, deadline)
    if assignment is None:
        return []
    groups = {}
    assigned = {}
    for task, courier in assignment.items():
        row = by_task.get(task, {}).get(courier)
        if row is None:
            return []
        groups[task] = [row]
        assigned[courier] = task
    if cfg.get("singleton_penalty_augment", True):
        _singleton_augment(groups, assigned, task_list, courier_list, by_task, cfg, deadline)
    _singleton_improve(groups, assigned, task_list, by_task, cfg, deadline)
    result = []
    for task in task_list:
        rows = groups.get(task) or []
        if not rows:
            continue
        result.append((task, [row[0] for row in rows]))
    return result


def _singleton_group_cost(rows, cfg):
    reject_penalty = float(cfg.get("singleton_penalty_reject", 100.0))
    if not rows:
        return reject_penalty
    reject = 1.0
    weighted_score = 0.0
    will_sum = 0.0
    for _courier, score, will in rows:
        will = max(0.0, min(1.0, float(will)))
        reject *= 1.0 - will
        will_sum += will
        weighted_score += will * float(score)
    if will_sum <= 1e-12:
        return reject_penalty
    accept = 1.0 - reject
    return accept * (weighted_score / will_sum) + reject * reject_penalty


def _hungarian_singleton(task_list, courier_list, by_task, cfg, deadline):
    n = len(task_list)
    m = len(courier_list)
    if n == 0 or m < n:
        return None
    big = 1000000.0
    cost = [[0.0] * (m + 1)]
    for task in task_list:
        row = [0.0]
        offers = by_task.get(task, {})
        for courier in courier_list:
            item = offers.get(courier)
            row.append(_singleton_group_cost([item], cfg) if item is not None else big)
        cost.append(row)
    u = [0.0] * (n + 1)
    v = [0.0] * (m + 1)
    p = [0] * (m + 1)
    way = [0] * (m + 1)
    for i in range(1, n + 1):
        if time.time() > deadline:
            return None
        p[0] = i
        j0 = 0
        minv = [float("inf")] * (m + 1)
        used = [False] * (m + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = float("inf")
            j1 = 0
            for j in range(1, m + 1):
                if used[j]:
                    continue
                cur = cost[i0][j] - u[i0] - v[j]
                if cur < minv[j]:
                    minv[j] = cur
                    way[j] = j0
                if minv[j] < delta:
                    delta = minv[j]
                    j1 = j
            if delta == float("inf"):
                return None
            for j in range(0, m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    match = [0] * (n + 1)
    for j in range(1, m + 1):
        if p[j] != 0:
            match[p[j]] = j
    out = {}
    for i, task in enumerate(task_list, 1):
        j = match[i]
        if j <= 0 or cost[i][j] >= big * 0.5:
            return None
        out[task] = courier_list[j - 1]
    return out


def _singleton_augment(groups, assigned, task_list, courier_list, by_task, cfg, deadline):
    max_group = max(1, int(cfg.get("singleton_penalty_max_group", 3)))
    min_gain = float(cfg.get("singleton_penalty_min_gain", 1e-9))
    while time.time() < deadline:
        best = None
        for courier in courier_list:
            if courier in assigned:
                continue
            for task in task_list:
                group = groups.get(task) or []
                if len(group) >= max_group:
                    continue
                row = by_task.get(task, {}).get(courier)
                if row is None:
                    continue
                old_cost = _singleton_group_cost(group, cfg)
                new_cost = _singleton_group_cost(group + [row], cfg)
                gain = old_cost - new_cost
                if gain <= min_gain:
                    continue
                rank = (gain, row[2], -row[1], -len(group))
                if best is None or rank > best[0]:
                    best = (rank, task, row)
        if best is None:
            break
        _rank, task, row = best
        groups[task].append(row)
        assigned[row[0]] = task


def _singleton_improve(groups, assigned, task_list, by_task, cfg, deadline):
    rounds = max(1, int(cfg.get("singleton_penalty_improve_rounds", 3)))
    max_group = max(1, int(cfg.get("singleton_penalty_max_group", 3)))
    for _round in range(rounds):
        if time.time() > deadline:
            break
        changed = False
        assigned_items = list(assigned.items())
        for courier, old_task in assigned_items:
            if time.time() > deadline:
                break
            old_group = groups.get(old_task) or []
            if len(old_group) <= 1:
                continue
            row_old = None
            for row in old_group:
                if row[0] == courier:
                    row_old = row
                    break
            if row_old is None:
                continue
            old_without = [row for row in old_group if row[0] != courier]
            old_before = _singleton_group_cost(old_group, cfg)
            old_after = _singleton_group_cost(old_without, cfg)
            best = None
            for new_task in task_list:
                if new_task == old_task:
                    continue
                new_group = groups.get(new_task) or []
                if len(new_group) >= max_group:
                    continue
                row_new = by_task.get(new_task, {}).get(courier)
                if row_new is None:
                    continue
                new_before = _singleton_group_cost(new_group, cfg)
                new_after = _singleton_group_cost(new_group + [row_new], cfg)
                delta = old_after + new_after - old_before - new_before
                if delta < -1e-9:
                    rank = (-delta, row_new[2], -row_new[1])
                    if best is None or rank > best[0]:
                        best = (rank, new_task, row_new)
            if best is None:
                continue
            _rank, new_task, row_new = best
            groups[old_task] = old_without
            groups[new_task].append(row_new)
            assigned[courier] = new_task
            changed = True
        if not changed:
            break


def _courier_choice_rank(couriers, info, task_count, scale):
    score, expected = _score_choice(couriers, info, task_count)
    utility = expected - score / max(1.0, scale)
    return (utility, expected, -score, -len(couriers))


def _repair_selected(groups, selected, backup_limit, deadline):
    if not selected:
        return selected
    rounds = 2
    for _round in range(rounds):
        if time.time() > deadline:
            break
        changed = False
        task_owner = {}
        courier_owner = {}
        for idx, item in enumerate(selected):
            for task in item["tasks"]:
                task_owner[task] = idx
            for courier in item["couriers"]:
                courier_owner[courier] = idx
        used_couriers = set(courier_owner)
        repair_order = sorted(groups, key=lambda g: (len(g["tasks"]), -g["score"], g["expected"]), reverse=True)
        for group in repair_order:
            if time.time() > deadline:
                break
            conflict = set()
            for task in group["tasks"]:
                if task in task_owner:
                    conflict.add(task_owner[task])
            free_after = set(used_couriers)
            old_tasks = set()
            old_score = 0.0
            old_expected = 0.0
            for idx in conflict:
                old_tasks.update(selected[idx]["tasks"])
                old_score += selected[idx]["score"]
                old_expected += selected[idx].get("expected", 0.0)
                for courier in selected[idx]["couriers"]:
                    free_after.discard(courier)
            if old_tasks and not old_tasks.issubset(set(group["tasks"])):
                continue
            couriers, score, expected = _choose_group_couriers(group, free_after, backup_limit)
            if not couriers:
                continue
            coverage_gain = len(set(group["tasks"]) - old_tasks)
            score_gain = old_score - score
            expected_loss = old_expected - expected
            if coverage_gain <= 0 and score_gain <= 1e-9:
                continue
            if coverage_gain <= 0 and expected_loss > max(0.4, 0.12 * max(1.0, old_expected)):
                continue
            new_item = {"task_key": group["task_key"], "tasks": group["tasks"], "couriers": couriers, "score": score, "expected": expected}
            if conflict:
                selected = [item for idx, item in enumerate(selected) if idx not in conflict]
            selected.append(new_item)
            changed = True
            break
        if not changed:
            break
    return selected


def _score_output(by_group, output, cfg):
    covered = set()
    used = set()
    expected = 0.0
    score = 0.0
    for task_key, couriers in output:
        info = by_group.get(task_key)
        if not info:
            continue
        offer_map = dict((c, (s, w)) for c, s, w in info["offers"])
        wills = []
        valid_couriers = 0
        for courier in couriers:
            if courier in used or courier not in offer_map:
                continue
            used.add(courier)
            s, w = offer_map[courier]
            score += s
            wills.append(w)
            valid_couriers += 1
        if valid_couriers:
            for task in info["tasks"]:
                covered.add(task)
            expected += _expected(wills, len(info["tasks"]))
    scale = float(cfg.get("selection_score_scale", cfg.get("expected_score_scale", 450.0)) or 450.0)
    utility = expected - score / max(1.0, scale)
    return (len(covered), utility, expected, -score)


def solve(input_text: str) -> list:
    by_group = _parse(input_text)
    features = _features(by_group)
    start = time.time()
    hard = float(CONFIG.get("hard_deadline_sec", 9.5))
    reserve = float(CONFIG.get("output_reserve_sec", 0.3))
    deadline = start + max(0.2, hard - reserve)
    best = _run_strategy(by_group, CONFIG, deadline)
    best_score = _score_output(by_group, best, CONFIG)
    if CONFIG.get("portfolio"):
        for strategy in STRATEGIES:
            if time.time() > deadline:
                break
            if not _condition_ok(features, strategy):
                continue
            cfg = dict(CONFIG)
            cfg.update(strategy)
            candidate = _run_strategy(by_group, cfg, deadline)
            score = _score_output(by_group, candidate, cfg)
            if score > best_score:
                best = candidate
                best_score = score
    return best
'''


def safe_name(value):
    text = re.sub(r"[^A-Za-z0-9_]+", "_", str(value or "candidate")).strip("_").lower()
    return text or "candidate"


def merged_params(params):
    cfg = dict(DEFAULT_PARAMS)
    cfg.update(params or {})
    return cfg


def portfolio_strategies(base_params):
    variants = []
    profile = base_params.get("codex_profile")
    priority = []
    if profile == "lowwill_singleton_scoretrim":
        priority.append({
            "singleton_penalty_solver": True,
            "singleton_penalty_augment": True,
            "singleton_penalty_max_group": 3,
            "singleton_penalty_improve_rounds": 5,
            "singleton_penalty_reject": 110.0,
            "singleton_penalty_min_gain": 1e-9,
            "conditions": {"max_avg_w": 0.22, "max_task_per_courier": 0.85, "min_couriers": 20},
        })
        priority.append({
            "allow_bundles": True,
            "backup_limit": 1,
            "search_mode": "beam",
            "beam_width": 170,
            "beam_pool_limit": 360,
            "augment_backups": True,
            "extra_backup_limit": 2,
            "coverage_weight": 1450,
            "expected_weight": 720,
            "backup_expected_weight": 740,
            "score_weight": 2.4,
            "backup_score_weight": 3.1,
            "selection_score_scale": 240,
            "beam_score_scale": 240,
            "will_weight": 145,
            "score_trim": True,
            "score_trim_expected_ratio": 0.985,
            "score_trim_expected_loss_weight": 320,
            "score_trim_min_gain": 0.0,
            "score_trim_rounds": 3,
            "score_trim_top": 18,
        })
    elif profile == "column_lns_recombine":
        priority.append({
            "allow_bundles": True,
            "backup_limit": 1,
            "search_mode": "column_lns",
            "column_lns": True,
            "beam_width": 230,
            "beam_pool_limit": 620,
            "lns_rounds": 3,
            "lns_windows": 22,
            "lns_pair_windows": 10,
            "lns_group_limit": 260,
            "lns_beam_width": 95,
            "coverage_weight": 1500,
            "expected_weight": 760,
            "score_weight": 2.45,
            "bundle_bonus": 170,
            "selection_score_scale": 240,
            "beam_score_scale": 240,
            "lns_score_scale": 230,
            "will_weight": 150,
            "score_trim": True,
            "score_trim_expected_ratio": 0.988,
            "score_trim_expected_loss_weight": 380,
            "score_trim_rounds": 2,
            "score_trim_top": 18,
            "conditions": {"min_tasks": 25, "max_task_per_courier": 1.20},
        })
        priority.append({
            "allow_bundles": True,
            "backup_limit": 1,
            "search_mode": "column_lns",
            "column_lns": True,
            "beam_width": 210,
            "beam_pool_limit": 560,
            "lns_rounds": 3,
            "lns_windows": 20,
            "lns_pair_windows": 8,
            "lns_group_limit": 240,
            "lns_beam_width": 85,
            "coverage_weight": 1450,
            "expected_weight": 720,
            "score_weight": 2.7,
            "bundle_bonus": 210,
            "selection_score_scale": 225,
            "beam_score_scale": 225,
            "lns_score_scale": 215,
            "will_weight": 140,
            "score_trim": True,
            "score_trim_expected_ratio": 0.986,
            "score_trim_expected_loss_weight": 420,
            "score_trim_rounds": 2,
            "score_trim_top": 18,
            "conditions": {"min_score_sd": 18.0, "max_task_per_courier": 1.25},
        })
        priority.append({
            "allow_bundles": True,
            "backup_limit": 1,
            "search_mode": "column_lns",
            "column_lns": True,
            "beam_width": 220,
            "beam_pool_limit": 640,
            "lns_rounds": 2,
            "lns_windows": 18,
            "lns_pair_windows": 8,
            "lns_group_limit": 280,
            "lns_beam_width": 90,
            "coverage_weight": 1700,
            "coverage_guard": True,
            "coverage_guard_rounds": 8,
            "coverage_repair_weight": 9500,
            "expected_weight": 360,
            "score_weight": 2.4,
            "bundle_bonus": 360,
            "selection_score_scale": 260,
            "beam_score_scale": 260,
            "lns_score_scale": 250,
            "conditions": {"min_task_per_courier": 1.12},
        })
    elif profile == "topk_backup_subsets":
        priority.append({
            "allow_bundles": True,
            "backup_limit": 1,
            "backup_subset_search": True,
            "backup_subset_max_size": 3,
            "backup_subset_offer_top": 8,
            "backup_subset_keep": 3,
            "rider_shadow_price": True,
            "shadow_offer_top": 4,
            "shadow_price_weight": 18,
            "search_mode": "beam",
            "beam_width": 130,
            "beam_pool_limit": 260,
            "augment_backups": False,
            "coverage_weight": 1450,
            "expected_weight": 600,
            "backup_subset_expected_weight": 680,
            "score_weight": 2.65,
            "backup_subset_score_weight": 5.2,
            "selection_score_scale": 210,
            "beam_score_scale": 210,
            "will_weight": 135,
            "score_trim": True,
            "score_trim_expected_ratio": 0.985,
            "score_trim_expected_loss_weight": 360,
            "score_trim_rounds": 2,
            "score_trim_top": 16,
            "conditions": {"max_avg_w": 0.30, "max_task_per_courier": 1.08},
        })
        priority.append({
            "allow_bundles": True,
            "backup_limit": 1,
            "backup_subset_search": True,
            "backup_subset_max_size": 2,
            "backup_subset_offer_top": 7,
            "backup_subset_keep": 2,
            "rider_shadow_price": True,
            "shadow_price_weight": 14,
            "search_mode": "beam",
            "beam_width": 120,
            "beam_pool_limit": 240,
            "augment_backups": False,
            "coverage_weight": 1450,
            "expected_weight": 560,
            "backup_subset_expected_weight": 620,
            "score_weight": 2.8,
            "backup_subset_score_weight": 5.6,
            "selection_score_scale": 205,
            "beam_score_scale": 205,
            "will_weight": 130,
            "score_trim": True,
            "score_trim_expected_ratio": 0.982,
            "score_trim_expected_loss_weight": 380,
            "score_trim_rounds": 2,
            "score_trim_top": 14,
            "conditions": {"max_task_per_courier": 1.12},
        })
        priority.append({
            "allow_bundles": True,
            "backup_limit": 1,
            "backup_subset_search": True,
            "backup_subset_max_size": 2,
            "backup_subset_offer_top": 7,
            "backup_subset_keep": 2,
            "rider_shadow_price": True,
            "shadow_price_weight": 16,
            "search_mode": "beam",
            "beam_width": 110,
            "beam_pool_limit": 220,
            "augment_backups": False,
            "bundle_bonus": 160,
            "coverage_weight": 1500,
            "expected_weight": 540,
            "backup_subset_expected_weight": 610,
            "score_weight": 2.9,
            "backup_subset_score_weight": 5.8,
            "selection_score_scale": 195,
            "beam_score_scale": 195,
            "will_weight": 125,
            "conditions": {"min_score_sd": 18.0, "max_task_per_courier": 1.18},
        })
    elif profile == "lowwill_gated_multi":
        priority.append({
            "allow_bundles": True,
            "backup_limit": 2,
            "augment_backups": True,
            "extra_backup_limit": 2,
            "expected_weight": 760,
            "backup_expected_weight": 780,
            "will_weight": 150,
            "score_weight": 2.0,
            "backup_score_weight": 2.8,
            "selection_score_scale": 260,
            "beam_score_scale": 260,
            "backup_bonus": 5,
            "conditions": {"max_avg_w": 0.28, "max_task_per_courier": 2.5},
        })
    elif profile == "scarce_bundle_single":
        priority.append({
            "allow_bundles": True,
            "backup_limit": 1,
            "search_mode": "beam",
            "beam_width": 120,
            "beam_pool_limit": 280,
            "bundle_bonus": 360,
            "coverage_weight": 1450,
            "score_weight": 2.6,
            "expected_weight": 240,
            "conditions": {"min_task_per_courier": 1.25},
        })
    elif profile == "scarce_coverage_guard":
        priority.append({
            "allow_bundles": True,
            "backup_limit": 1,
            "search_mode": "beam",
            "beam_width": 190,
            "beam_pool_limit": 450,
            "bundle_bonus": 380,
            "coverage_weight": 1750,
            "coverage_guard": True,
            "coverage_guard_rounds": 10,
            "coverage_repair_offer_top": 28,
            "coverage_repair_score_scale": 280,
            "coverage_repair_weight": 10000,
            "score_weight": 2.1,
            "expected_weight": 380,
            "selection_score_scale": 270,
            "beam_score_scale": 270,
            "conditions": {"min_task_per_courier": 1.15},
        })
    elif profile == "highnoise_score_sd_gate":
        priority.append({
            "allow_bundles": True,
            "backup_limit": 1,
            "search_mode": "beam",
            "beam_width": 140,
            "beam_pool_limit": 320,
            "augment_backups": True,
            "extra_backup_limit": 2,
            "bundle_bonus": 180,
            "score_weight": 2.2,
            "expected_weight": 760,
            "backup_expected_weight": 820,
            "backup_score_weight": 2.8,
            "selection_score_scale": 260,
            "beam_score_scale": 260,
            "conditions": {"min_score_sd": 18.0},
        })
    elif profile == "large_score_first":
        priority.append({
            "allow_bundles": True,
            "backup_limit": 1,
            "search_mode": "beam",
            "beam_width": 100,
            "beam_pool_limit": 260,
            "bundle_bonus": 100,
            "coverage_weight": 1350,
            "score_weight": 3.2,
            "expected_weight": 200,
            "conditions": {"min_tasks": 35},
        })
    elif profile == "risk_score_trim":
        priority.append({
            "allow_bundles": True,
            "backup_limit": 1,
            "search_mode": "beam",
            "beam_width": 170,
            "beam_pool_limit": 360,
            "augment_backups": True,
            "extra_backup_limit": 2,
            "coverage_weight": 1450,
            "expected_weight": 720,
            "backup_expected_weight": 740,
            "score_weight": 2.4,
            "backup_score_weight": 3.1,
            "selection_score_scale": 240,
            "beam_score_scale": 240,
            "will_weight": 145,
            "score_trim": True,
            "score_trim_expected_ratio": 0.985,
            "score_trim_expected_loss_weight": 320,
            "score_trim_min_gain": 0.0,
            "score_trim_rounds": 3,
            "score_trim_top": 18,
        })
    elif profile == "singleton_expected_penalty":
        priority.append({
            "singleton_penalty_solver": True,
            "singleton_penalty_augment": True,
            "singleton_penalty_max_group": 3,
            "singleton_penalty_improve_rounds": 5,
            "singleton_penalty_reject": 100.0,
            "singleton_penalty_min_gain": 1e-9,
            "conditions": {"min_couriers": 10, "max_task_per_courier": 1.05},
        })
        priority.append({
            "singleton_penalty_solver": True,
            "singleton_penalty_augment": True,
            "singleton_penalty_max_group": 2,
            "singleton_penalty_improve_rounds": 4,
            "singleton_penalty_reject": 100.0,
            "conditions": {"min_couriers": 10, "max_task_per_courier": 0.95},
        })
        priority.append({
            "allow_bundles": True,
            "backup_limit": 1,
            "search_mode": "beam",
            "beam_width": 170,
            "beam_pool_limit": 360,
            "augment_backups": True,
            "extra_backup_limit": 2,
            "coverage_weight": 1450,
            "expected_weight": 720,
            "backup_expected_weight": 740,
            "score_weight": 2.4,
            "backup_score_weight": 3.1,
            "selection_score_scale": 240,
            "beam_score_scale": 240,
            "will_weight": 145,
            "score_trim": True,
            "score_trim_expected_ratio": 0.985,
            "score_trim_expected_loss_weight": 320,
            "score_trim_min_gain": 0.0,
            "score_trim_rounds": 3,
            "score_trim_top": 18,
        })
    elif profile == "acceptance_beam":
        priority.append({
            "allow_bundles": True,
            "backup_limit": 1,
            "search_mode": "beam",
            "beam_width": 180,
            "beam_pool_limit": 360,
            "augment_backups": True,
            "extra_backup_limit": 2,
            "coverage_weight": 1500,
            "expected_weight": 760,
            "backup_expected_weight": 760,
            "score_weight": 2.2,
            "backup_score_weight": 2.6,
            "selection_score_scale": 250,
            "beam_score_scale": 250,
            "will_weight": 160,
            "backup_bonus": 8,
        })

    for extra in priority + [
        {
            "allow_bundles": True,
            "backup_limit": 1,
            "search_mode": "beam",
            "beam_width": 160,
            "beam_pool_limit": 320,
            "augment_backups": True,
            "extra_backup_limit": 2,
            "coverage_weight": 1500,
            "expected_weight": 760,
            "backup_expected_weight": 760,
            "score_weight": 2.2,
            "backup_score_weight": 2.5,
            "selection_score_scale": 250,
            "beam_score_scale": 250,
            "will_weight": 150,
        },
        {
            "allow_bundles": True,
            "backup_limit": 1,
            "search_mode": "beam",
            "beam_width": 160,
            "beam_pool_limit": 320,
            "augment_backups": True,
            "extra_backup_limit": 2,
            "coverage_weight": 1500,
            "expected_weight": 760,
            "backup_expected_weight": 760,
            "score_weight": 2.4,
            "backup_score_weight": 3.0,
            "selection_score_scale": 250,
            "beam_score_scale": 250,
            "will_weight": 150,
        },
        {
            "allow_bundles": True,
            "backup_limit": 1,
            "search_mode": "beam",
            "beam_width": 160,
            "beam_pool_limit": 320,
            "augment_backups": True,
            "extra_backup_limit": 2,
            "coverage_weight": 1500,
            "expected_weight": 740,
            "backup_expected_weight": 740,
            "score_weight": 2.6,
            "backup_score_weight": 3.6,
            "selection_score_scale": 230,
            "beam_score_scale": 230,
            "will_weight": 140,
        },
        {
            "allow_bundles": True,
            "backup_limit": 1,
            "search_mode": "beam",
            "beam_width": 140,
            "beam_pool_limit": 300,
            "coverage_weight": 1450,
            "expected_weight": 520,
            "score_weight": 1.8,
            "bundle_bonus": 160,
        },
        {"allow_bundles": True, "backup_limit": 1, "coverage_weight": 1350, "expected_weight": 260, "score_weight": 2.8, "bundle_bonus": 80},
        {"allow_bundles": False, "backup_limit": 1, "coverage_weight": 1500, "expected_weight": 220, "score_weight": 2.0},
        {"allow_bundles": True, "backup_limit": 1, "bundle_bonus": 180, "max_bundle_size": 3, "score_weight": 1.8},
        {"allow_bundles": True, "backup_limit": 1, "score_weight": 2.2, "expected_weight": 480},
        {
            "allow_bundles": True,
            "backup_limit": 2,
            "augment_backups": True,
            "extra_backup_limit": 2,
            "expected_weight": 520,
            "will_weight": 120,
            "score_weight": 2.3,
            "backup_score_weight": 3.0,
            "backup_bonus": 5,
            "conditions": {"max_avg_w": 0.30, "max_task_per_courier": 2.7},
        },
        {
            "allow_bundles": True,
            "backup_limit": 1,
            "bundle_bonus": 280,
            "score_weight": 2.5,
            "expected_weight": 240,
            "conditions": {"min_task_per_courier": 1.25},
        },
        {
            "allow_bundles": True,
            "backup_limit": 1,
            "bundle_bonus": 160,
            "score_weight": 2.7,
            "expected_weight": 320,
            "conditions": {"min_score_sd": 18.0},
        },
        {
            "allow_bundles": True,
            "backup_limit": 1,
            "coverage_weight": 1350,
            "score_weight": 3.0,
            "expected_weight": 220,
            "conditions": {"min_tasks": 35},
        },
    ]:
        cfg = dict(base_params)
        cfg.update(extra)
        variants.append(cfg)
    return variants


def render_solver(plan, candidate_dir):
    os.makedirs(candidate_dir, exist_ok=True)
    params = merged_params(plan.get("params") or {})
    if plan.get("builder_type") == "portfolio" or params.get("portfolio"):
        params["portfolio"] = True
    strategies = portfolio_strategies(params) if params.get("portfolio") else []
    source = SOLVER_TEMPLATE.replace("__CONFIG__", pprint.pformat(params, sort_dicts=True, width=100))
    source = source.replace("__STRATEGIES__", pprint.pformat(strategies, sort_dicts=True, width=100))
    path = os.path.join(candidate_dir, "solution.py")
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(source)
    return path
