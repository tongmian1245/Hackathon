"""Objective comparator for candidate promotion and portfolio scoring."""

from __future__ import print_function


class ObjectiveComparator(object):
    def __init__(self, objective_config):
        self.objective_config = dict(objective_config or {})
        self.score_direction = self.objective_config.get("score_direction", "minimize")

    def rank(self, evaluation):
        summary = evaluation.get("summary", evaluation)
        valid = 1 if summary.get("valid_all") else 0
        score = float(summary.get("avg_score", 0.0))
        score_term = -score if self.score_direction == "minimize" else score
        robustness = self._robustness(summary)
        covered = float(summary.get("avg_covered_orders", summary.get("avg_covered", 0.0)))
        expected = float(summary.get("avg_expected_accepted_orders", summary.get("avg_expected_orders", 0.0)))
        scale = float(self.objective_config.get("expected_score_scale", 450.0) or 450.0)
        utility = expected - score / max(1.0, scale) if self.score_direction == "minimize" else expected + score / max(1.0, scale)
        return [
            valid,
            round(covered, 6),
            round(utility, 6),
            round(expected, 6),
            round(score_term, 6),
            round(float(robustness), 6),
            -round(float(summary.get("avg_runtime_sec", summary.get("avg_elapsed", 0.0))), 6),
        ]

    def compare(self, candidate, incumbent):
        cand_rank = self.rank(candidate)
        inc_rank = self.rank(incumbent) if incumbent else [-1, 0, 0, 0, 0, 0]
        is_better = tuple(cand_rank) > tuple(inc_rank)
        regressions = self.regressions(candidate, incumbent) if incumbent else []
        reason = "candidate rank %s vs incumbent %s" % (cand_rank, inc_rank)
        if regressions:
            reason += "; regressions: " + ", ".join(regressions)
        return {
            "is_better": is_better,
            "rank_before": inc_rank,
            "rank_after": cand_rank,
            "primary_not_regressed": not any(r.startswith("primary") for r in regressions),
            "regressions": regressions,
            "reason": reason,
        }

    def regressions(self, candidate, incumbent):
        if not incumbent:
            return []
        csum = candidate.get("summary", candidate)
        isum = incumbent.get("summary", incumbent)
        out = []
        if csum.get("valid_all") is False and isum.get("valid_all") is True:
            out.append("valid_all")
        if float(csum.get("avg_covered_orders", 0.0)) + 1e-9 < float(isum.get("avg_covered_orders", 0.0)):
            out.append("primary_covered_orders")
        if self._score_worse(csum.get("avg_score", 0.0), isum.get("avg_score", 0.0)):
            out.append("score")
        for scenario, old in (isum.get("per_scenario") or {}).items():
            new = (csum.get("per_scenario") or {}).get(scenario)
            if not new:
                continue
            if float(new.get("avg_covered_orders", 0.0)) + 1e-9 < float(old.get("avg_covered_orders", 0.0)):
                out.append("scenario_%s_covered" % scenario)
        return out

    def _score_worse(self, candidate_score, incumbent_score):
        candidate_score = float(candidate_score)
        incumbent_score = float(incumbent_score)
        if self.score_direction == "minimize":
            return candidate_score > incumbent_score * 1.05 + 1e-9
        return candidate_score + 1e-9 < incumbent_score * 0.95

    def _robustness(self, summary):
        scenarios = summary.get("per_scenario") or {}
        if not scenarios:
            return 0.0
        return min(float(v.get("avg_covered_orders", 0.0)) for v in scenarios.values())
