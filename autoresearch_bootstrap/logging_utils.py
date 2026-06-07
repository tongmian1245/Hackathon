"""Logging, hashing, lock, and small file helpers."""

from __future__ import print_function

import hashlib
import json
import os
import shutil
import time


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest().upper()


def file_record(path, root=None):
    if not path or not os.path.exists(path):
        return {"exists": False, "path": os.path.relpath(path, root) if root and path else str(path or "")}
    return {
        "exists": True,
        "path": os.path.relpath(path, root) if root else os.path.abspath(path),
        "bytes": os.path.getsize(path),
        "sha256": sha256_file(path),
        "mtime": os.path.getmtime(path),
    }


def append_jsonl(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n")


def log_event(run_dir, event, message, round_id=None, candidate_id=None, payload_path=None, extra=None):
    value = {
        "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "round_id": round_id,
        "candidate_id": candidate_id,
        "event": event,
        "message": message,
        "payload_path": payload_path,
    }
    if extra:
        value["extra"] = extra
    append_jsonl(os.path.join(run_dir, "memory", "events.jsonl"), value)


def copy_file(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)
    return dst


def make_lock(run_dir, force=False):
    lock_path = os.path.join(run_dir, "run.lock")
    if os.path.exists(lock_path) and not force:
        raise RuntimeError("run is locked: %s" % lock_path)
    os.makedirs(run_dir, exist_ok=True)
    with open(lock_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps({"pid": os.getpid(), "time": time.time()}, sort_keys=True))
    return lock_path


def release_lock(run_dir):
    lock_path = os.path.join(run_dir, "run.lock")
    if os.path.exists(lock_path):
        os.remove(lock_path)

