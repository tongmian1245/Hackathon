"""Output validation wrapper."""

from __future__ import print_function

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools.judge_local import evaluate_output  # noqa: E402


def validate_output(rows, all_tasks, output):
    return evaluate_output(rows, all_tasks, output)

