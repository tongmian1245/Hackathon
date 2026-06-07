"""Structured online leaderboard feedback and guard rules."""

from __future__ import print_function


ONLINE_RESULTS = [
    {
        "feedback_id": "incumbent_0006_online",
        "average_penalty": 964.51,
        "rows": {
            "high_noise_seed601": 693.22,
            "large_seed301": 1078.63,
            "large_seed302": 966.39,
            "low_willingness_seed501": 2284.39,
            "medium_seed201": 754.76,
            "medium_seed202": 807.42,
            "medium_seed203": 779.49,
            "scarce_couriers_seed401": 1712.04,
            "small_seed100": 381.88,
            "tiny_seed42": 186.85,
        },
        "diagnosis": "Coverage is fine, but low-willingness and scarce rows remain expensive.",
    },
    {
        "feedback_id": "incumbent_0004_online",
        "average_penalty": 954.72,
        "rows": {
            "high_noise_seed601": 693.68,
            "large_seed301": 1034.63,
            "large_seed302": 958.92,
            "low_willingness_seed501": 2295.63,
            "medium_seed201": 754.28,
            "medium_seed202": 759.31,
            "medium_seed203": 769.97,
            "scarce_couriers_seed401": 1712.04,
            "small_seed100": 381.88,
            "tiny_seed42": 186.85,
        },
        "diagnosis": "Score-aware local selection helps some medium/large rows but not low-will/scarce rows.",
    },
    {
        "feedback_id": "incumbent_0007_online",
        "average_penalty": 1334.11,
        "rows": {
            "high_noise_seed601": 1068.46,
            "large_seed301": 1606.38,
            "large_seed302": 1536.67,
            "low_willingness_seed501": 2857.82,
            "medium_seed201": 1210.47,
            "medium_seed202": 1265.90,
            "medium_seed203": 1217.80,
            "scarce_couriers_seed401": 1784.44,
            "small_seed100": 579.75,
            "tiny_seed42": 213.37,
        },
        "diagnosis": "Local final selector overfit low score and selected too-low expected acceptance.",
    },
    {
        "feedback_id": "idea_guided_polish_001_online",
        "average_penalty": 789.56,
        "rows": {
            "high_noise_seed601": 548.88,
            "large_seed301": 752.50,
            "large_seed302": 714.30,
            "low_willingness_seed501": 1899.03,
            "medium_seed201": 558.61,
            "medium_seed202": 592.59,
            "medium_seed203": 563.01,
            "scarce_couriers_seed401": 1750.51,
            "small_seed100": 357.26,
            "tiny_seed42": 158.94,
        },
        "diagnosis": "Generated utility/beam/polish solver improved average to 789.56, but scarce_couriers_seed401 only covered 38/40; next iteration should prioritize scarce coverage repair before further score shaving.",
    },
    {
        "feedback_id": "idea_guided_scoretrim_001_online",
        "average_penalty": 779.04,
        "rows": {
            "high_noise_seed601": 535.94,
            "large_seed301": 763.90,
            "large_seed302": 706.50,
            "low_willingness_seed501": 1902.93,
            "medium_seed201": 564.49,
            "medium_seed202": 599.51,
            "medium_seed203": 573.00,
            "scarce_couriers_seed401": 1625.70,
            "small_seed100": 354.19,
            "tiny_seed42": 164.29,
        },
        "diagnosis": "Risk score trimming improved average and restored scarce coverage, but low_willingness remains near 1900 and medium/large rows remain above the historical 705-710 trajectory. Prioritize expected-penalty modeling and courier-rich singleton portfolio branches.",
    },
    {
        "feedback_id": "idea_guided_topk_001_online",
        "average_penalty": 938.71,
        "rows": {
            "high_noise_seed601": 739.56,
            "large_seed301": 986.28,
            "large_seed302": 921.15,
            "low_willingness_seed501": 2277.06,
            "medium_seed201": 727.23,
            "medium_seed202": 785.74,
            "medium_seed203": 734.06,
            "scarce_couriers_seed401": 1641.94,
            "small_seed100": 409.78,
            "tiny_seed42": 164.29,
        },
        "diagnosis": "Top-K backup subset selection overfit local score. Its local audit score dropped to 769.43, but expected fell to 29.33 and online average regressed to 938.71. Final selector must keep a high expected floor and should not loosen low-will caps for unconfirmed low-score candidates.",
    },
    {
        "feedback_id": "idea_guided_hybrid_001_online",
        "average_penalty": 766.77,
        "rows": {
            "high_noise_seed601": 540.58,
            "large_seed301": 748.59,
            "large_seed302": 707.72,
            "low_willingness_seed501": 1810.28,
            "medium_seed201": 546.94,
            "medium_seed202": 593.64,
            "medium_seed203": 565.78,
            "scarce_couriers_seed401": 1641.94,
            "small_seed100": 347.94,
            "tiny_seed42": 164.29,
        },
        "diagnosis": "Low-will singleton gated by avg_w improved online average from 779.04 to 766.77 without coverage loss. The remaining gap to the 706-class historical solver is mostly scarce_couriers, large rows, medium rows, and high-noise; stop spending effort on low-will-only changes.",
    },
    {
        "feedback_id": "idea_guided_column_scorefirst_003_online",
        "average_penalty": 912.90,
        "rows": {
            "high_noise_seed601": 574.63,
            "large_seed301": 986.28,
            "large_seed302": 923.00,
            "low_willingness_seed501": 2277.06,
            "medium_seed201": 727.23,
            "medium_seed202": 798.36,
            "medium_seed203": 739.81,
            "scarce_couriers_seed401": 1586.15,
            "small_seed100": 352.22,
            "tiny_seed42": 164.29,
        },
        "diagnosis": "Aggressive local score-first selection failed online. Even though local column_lns proxies looked low-score, large/medium/low-will regressed badly. Do not lower the expected floor or low-will cap for generated column_lns candidates without template-anchor evidence.",
    },
]


ONLINE_GUARD = {
    "final_expected_floor_ratio": 0.94,
    "final_expected_floor_abs": 0.0,
    "risk_rows": [
        "low_willingness_seed501",
        "scarce_couriers_seed401",
        "large_seed301",
        "large_seed302",
        "high_noise_seed601",
    ],
    "blocked_pattern": "coverage_full_low_expected_low_score",
}


def feedback_context():
    return {"online_results": ONLINE_RESULTS, "online_guard": ONLINE_GUARD}


def online_feedback_notes():
    out = []
    for item in ONLINE_RESULTS:
        out.append(
            {
                "feedback_id": item["feedback_id"],
                "average_penalty": item["average_penalty"],
                "rows": item["rows"],
                "conclusion": item["diagnosis"],
            }
        )
    return out
