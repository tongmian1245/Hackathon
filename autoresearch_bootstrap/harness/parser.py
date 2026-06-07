"""Input/output parser wrappers."""

from __future__ import print_function

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools.judge_local import parse_case  # noqa: E402


def parse_case_text(input_text):
    return parse_case(input_text)


def parse_case_file(path):
    with open(path, "r", encoding="utf-8") as handle:
        return parse_case_text(handle.read())

