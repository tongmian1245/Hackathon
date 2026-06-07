"""Static safety checks for generated solver code."""

from __future__ import print_function

import ast


FORBIDDEN_NAMES = {
    "eval",
    "exec",
    "compile",
    "__import__",
    "open",
    "input",
}

FORBIDDEN_MODULES = {
    "socket",
    "subprocess",
    "requests",
    "urllib",
    "http",
    "ftplib",
    "paramiko",
    "os",
    "sys",
    "pathlib",
    "shutil",
}


def check_solver(path):
    result = {"compiled": False, "dangerous_api": False, "entrypoint_ok": False, "errors": []}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            source = handle.read()
        tree = ast.parse(source, filename=path)
        result["compiled"] = True
    except SyntaxError as exc:
        result["errors"].append("syntax: %s" % exc)
        return result
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                names.add(node.module.split(".")[0])
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in FORBIDDEN_NAMES:
                result["dangerous_api"] = True
                result["errors"].append("forbidden call: %s" % func.id)
    bad_modules = sorted(names.intersection(FORBIDDEN_MODULES))
    if bad_modules:
        result["dangerous_api"] = True
        result["errors"].append("forbidden import: %s" % ",".join(bad_modules))
    result["entrypoint_ok"] = any(isinstance(node, ast.FunctionDef) and node.name == "solve" for node in tree.body)
    if not result["entrypoint_ok"]:
        result["errors"].append("missing solve")
    return result

