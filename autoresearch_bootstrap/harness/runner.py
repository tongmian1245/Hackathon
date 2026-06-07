"""Run candidate solvers under timeout."""

from __future__ import print_function

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools.judge_local import judge_case as _judge_case  # noqa: E402


def run_case(solver_path, case_path, timeout_seconds):
    return _judge_case(solver_path, case_path, timeout_seconds)

