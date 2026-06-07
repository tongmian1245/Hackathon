"""Optional Qwen codegen hook.

For safety, Qwen codegen is constrained to produce plans/modules. The current
builder renders all candidates through the audited single-file template.
"""


def build_qwen_module(plan, cfg):
    return {
        "ok": False,
        "reason": "direct Qwen module insertion is disabled in the safe implementation; use qwen planner params",
        "plan": plan,
    }

