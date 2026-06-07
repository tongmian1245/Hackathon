"""Seed official demo solver and baseline evaluation."""

from __future__ import print_function

import os

from autoresearch_bootstrap.config import resolve_path
from autoresearch_bootstrap.logging_utils import copy_file, file_record


def locate_seed_solver(root, candidates):
    for item in candidates:
        path = resolve_path(item, root)
        if os.path.exists(path):
            return path
    raise FileNotFoundError("no official demo solver found in candidates: %s" % candidates)


def locate_official_data(root, data_files):
    for item in data_files:
        path = resolve_path(item, root)
        if os.path.exists(path):
            return path
    raise FileNotFoundError("no official data file found in: %s" % data_files)


def copy_seed_solver(seed_path, run_dir):
    dst = os.path.join(run_dir, "seed", "official_demo.py")
    copy_file(seed_path, dst)
    return dst


def seed_record(seed_path, root):
    return file_record(seed_path, root=root)

