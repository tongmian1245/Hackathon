"""Problem-level constants and input format notes."""

HEADER = "task_id_list\tcourier_id\ttotal_score\twillingness"


def problem_summary():
    return {
        "solver_interface": "solve(input_text: str) -> list",
        "output_shape": "[(task_id_list_str, [courier_id, ...]), ...]",
        "header": HEADER,
        "constraints": [
            "candidate rows are tab-separated",
            "each output task bundle must exist in the input for each courier",
            "a courier should not be assigned twice",
            "final solver must not call network APIs",
        ],
    }

