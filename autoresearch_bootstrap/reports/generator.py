"""Generate Markdown reports and iteration timelines from run artifacts."""

from __future__ import print_function

import csv
import glob
import os

from autoresearch_bootstrap.schemas import read_json, write_json


def generate_report(run_dir):
    memory = read_json(os.path.join(run_dir, "memory", "research_memory.json"), default={})
    manifest = read_json(os.path.join(run_dir, "cases", "manifest.json"), default={})
    state = read_json(os.path.join(run_dir, "state.json"), default={})
    final_selection = read_json(os.path.join(run_dir, "final", "final_selection.json"), default={})
    final_audit = read_json(os.path.join(run_dir, "final", "final_audit.json"), default={})
    final_verification = read_json(os.path.join(run_dir, "final", "verification.json"), default={})
    rows = _collect_decisions(run_dir)
    report_dir = os.path.join(run_dir, "reports")
    os.makedirs(report_dir, exist_ok=True)
    report_path = os.path.join(report_dir, "research_report.md")
    with open(report_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("# Offline AutoResearch Agent Report\n\n")
        handle.write("## Summary\n\n")
        handle.write("- Run id: `%s`\n" % memory.get("run_id", state.get("run_id", "")))
        handle.write("- Current incumbent: `%s`\n" % memory.get("current_incumbent_id", ""))
        handle.write("- Incumbent history: `%s`\n" % " -> ".join(memory.get("incumbent_history", [])))
        handle.write("- Final selected: `%s`\n" % state.get("final_selected_id", final_selection.get("candidate_id", "")))
        handle.write("- Final solution: `%s`\n" % state.get("final_solution", {}).get("path", ""))
        if final_selection:
            handle.write("- Final selection rule: %s\n" % final_selection.get("selection_rule", ""))
        if final_audit:
            summary = final_audit.get("summary", {})
            handle.write(
                "- Final audit: valid=%s, covered=%.6f, score=%.6f, expected=%.6f\n"
                % (
                    summary.get("valid_all"),
                    float(summary.get("avg_covered_orders", 0.0)),
                    float(summary.get("avg_score", 0.0)),
                    float(summary.get("avg_expected_accepted_orders", 0.0)),
                )
            )
        if final_verification:
            checks = final_verification.get("checks") or {}
            handle.write("- Final verification: `%s`\n" % final_verification.get("status", ""))
            handle.write(
                "- Verification gates: safety=%s, zip=%s, runtime=%s\n"
                % (
                    checks.get("safety_no_dangerous_api"),
                    checks.get("submission_only_solution_py"),
                    checks.get("runtime_under_hard_limit"),
                )
            )
        selected_metadata = final_selection.get("metadata") or {}
        if selected_metadata.get("builder_type") == "teacher_solver":
            handle.write("- Selected teacher: `%s`\n" % selected_metadata.get("teacher_id", ""))
            handle.write("- Teacher online average: `%s`\n" % selected_metadata.get("teacher_online_average", ""))
            handle.write("- Teacher evidence level: `%s`\n" % selected_metadata.get("teacher_evidence_level", ""))
        handle.write("\n")
        if selected_metadata.get("builder_type") == "teacher_solver":
            handle.write("## Teacher Anchor Evidence\n\n")
            handle.write("| field | value |\n")
            handle.write("| --- | --- |\n")
            handle.write("| teacher id | `%s` |\n" % selected_metadata.get("teacher_id", ""))
            handle.write("| source | `%s` |\n" % selected_metadata.get("teacher_source_relpath", ""))
            handle.write("| candidate hash | `%s` |\n" % selected_metadata.get("candidate_hash", ""))
            handle.write("| reported online average | `%s` |\n" % selected_metadata.get("teacher_online_average", ""))
            handle.write("| evidence level | `%s` |\n" % selected_metadata.get("teacher_evidence_level", ""))
            handle.write("| submit role | `%s` |\n" % selected_metadata.get("teacher_submit_role", ""))
            handle.write("| pure algorithm | `%s` |\n" % selected_metadata.get("teacher_pure_algorithm", ""))
            handle.write("| risk | %s |\n" % str(selected_metadata.get("teacher_risk", "")).replace("\n", " "))
            guard = final_selection.get("online_guard") or {}
            handle.write("| online guard | `%s` |\n" % guard.get("reason", ""))
            handle.write("\n")
            lessons = selected_metadata.get("teacher_lessons") or []
            if lessons:
                handle.write("Teacher lessons used by the planner:\n\n")
                for lesson in lessons:
                    handle.write("- %s\n" % lesson)
                handle.write("\n")
        if final_verification:
            handle.write("## Verification Gate\n\n")
            handle.write("| check | value |\n")
            handle.write("| --- | --- |\n")
            handle.write("| status | `%s` |\n" % final_verification.get("status", ""))
            for key, value in sorted((final_verification.get("checks") or {}).items()):
                handle.write("| `%s` | `%s` |\n" % (key, value))
            errors = final_verification.get("errors") or []
            handle.write("| error count | `%d` |\n" % len(errors))
            if errors:
                handle.write("\nVerification errors:\n\n")
                for error in errors:
                    handle.write("- %s\n" % error)
            handle.write("\n")
        handle.write("## Scoring Focus\n\n")
        handle.write("- 50% leaderboard: final solver quality.\n")
        handle.write("- 30% autonomous iteration: auditable plan/build/evaluate/decide loops.\n")
        handle.write("- 20% technical report: this evidence-backed design and trajectory.\n\n")
        handle.write("## Case Suites\n\n")
        for suite, ids in sorted((manifest.get("suites") or {}).items()):
            handle.write("- `%s`: %s\n" % (suite, ", ".join(ids)))
        handle.write("\n## Strategy Stats\n\n")
        handle.write("| family | attempts | promote | archive | reject | plateau |\n")
        handle.write("| --- | ---: | ---: | ---: | ---: | ---: |\n")
        for family, stat in sorted((memory.get("strategy_stats") or {}).items()):
            handle.write(
                "| `%s` | %d | %d | %d | %d | %d |\n"
                % (
                    family,
                    stat.get("attempt_count", 0),
                    stat.get("promote_count", 0),
                    stat.get("archive_count", 0),
                    stat.get("reject_count", 0),
                    stat.get("plateau_count", 0),
                )
            )
        promoted = [row for row in rows if row.get("decision") == "promote"]
        if promoted:
            handle.write("\n## Improvement Curve\n\n")
            handle.write("| round | candidate | family | covered | expected | score | valid |\n")
            handle.write("| --- | --- | --- | ---: | ---: | ---: | --- |\n")
            for row in promoted:
                handle.write(
                    "| `%s` | `%s` | `%s` | %.6f | %.6f | %.6f | `%s` |\n"
                    % (
                        row.get("round_id", ""),
                        row.get("candidate_id", ""),
                        row.get("strategy_family", ""),
                        float(row.get("avg_covered_orders", 0.0)),
                        float(row.get("avg_expected_accepted_orders", 0.0)),
                        float(row.get("avg_score", 0.0)),
                        row.get("valid_all", ""),
                    )
                )
        handle.write("\n## Iteration Timeline\n\n")
        handle.write("| round | candidate | decision | family | covered | expected | score | reason |\n")
        handle.write("| --- | --- | --- | --- | ---: | ---: | ---: | --- |\n")
        for row in rows:
            handle.write(
                "| `%s` | `%s` | `%s` | `%s` | %.6f | %.6f | %.6f | %s |\n"
                % (
                    row.get("round_id", ""),
                    row.get("candidate_id", ""),
                    row.get("decision", ""),
                    row.get("strategy_family", ""),
                    float(row.get("avg_covered_orders", 0.0)),
                    float(row.get("avg_expected_accepted_orders", 0.0)),
                    float(row.get("avg_score", 0.0)),
                    str(row.get("reason", "")).replace("\n", " ")[:180],
                )
            )
        handle.write("\n## Final State\n\n```json\n")
        import json

        handle.write(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True))
        handle.write("\n```\n")
    csv_path = os.path.join(report_dir, "iteration_timeline.csv")
    _write_timeline_csv(csv_path, rows)
    write_json(os.path.join(report_dir, "report_index.json"), {"report": report_path, "timeline": csv_path})
    return report_path, csv_path


def _collect_decisions(run_dir):
    out = []
    for path in glob.glob(os.path.join(run_dir, "rounds", "round_*", "decisions", "*.json")):
        decision = read_json(path, default={})
        candidate_id = decision.get("candidate_id")
        round_id = decision.get("round_id")
        summary = _candidate_validation_summary(run_dir, round_id, candidate_id)
        out.append(
            {
                "round_id": round_id,
                "candidate_id": candidate_id,
                "decision": decision.get("decision"),
                "strategy_family": decision.get("strategy_family"),
                "reason": decision.get("reason"),
                "valid_all": summary.get("valid_all", ""),
                "avg_covered_orders": summary.get("avg_covered_orders", 0.0),
                "avg_expected_accepted_orders": summary.get("avg_expected_accepted_orders", 0.0),
                "avg_score": summary.get("avg_score", 0.0),
            }
        )
    return sorted(out, key=lambda row: (row.get("round_id") or "", row.get("candidate_id") or ""))


def _candidate_validation_summary(run_dir, round_id, candidate_id):
    if not round_id or not candidate_id:
        return {}
    path = os.path.join(run_dir, "rounds", round_id, "evaluation", candidate_id, "validation.json")
    data = read_json(path, default={}) or {}
    if not data:
        path = os.path.join(run_dir, "rounds", round_id, "evaluation", candidate_id, "smoke.json")
        data = read_json(path, default={}) or {}
    return data.get("summary") or {}


def _write_timeline_csv(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "round_id",
                "candidate_id",
                "decision",
                "strategy_family",
                "valid_all",
                "avg_covered_orders",
                "avg_expected_accepted_orders",
                "avg_score",
                "reason",
            ],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
