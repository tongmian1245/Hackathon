"""Optional Qwen planner integration with deterministic fallback."""

from __future__ import print_function

import json
import os
import urllib.request

from autoresearch_bootstrap.schemas import research_plan


def propose_qwen_plans(memory, incumbent_eval, cfg, round_id):
    if not cfg.get("planner", {}).get("qwen_enabled", True):
        return [], "disabled"
    qcfg = cfg.get("qwen", {})
    api_key = os.environ.get(qcfg.get("api_key_env", "DASHSCOPE_API_KEY"))
    if not api_key:
        return [], "api key env not set"
    base_url = os.environ.get(qcfg.get("base_url_env", "QWEN_BASE_URL"), "https://dashscope.aliyuncs.com/compatible-mode/v1")
    model = os.environ.get(qcfg.get("model_env", "QWEN_MODEL"), "qwen-plus")
    prompt = {
        "task": "Generate cautious AutoResearch solver plans for delivery assignment.",
        "memory": memory,
        "incumbent_summary": (incumbent_eval or {}).get("summary", {}),
        "allowed_builder_types": ["template_plus_params", "module_composition", "local_search", "portfolio"],
        "required_json": {"plans": [{"hypothesis": "", "strategy_family": "", "builder_type": "", "params": {}, "modules": []}]},
        "constraints": ["Do not hard-code cases.", "Final solver cannot use online LLM.", "Prefer small, auditable changes."],
    }
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "Return strict JSON only."},
            {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
        ],
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
    }
    try:
        req = urllib.request.Request(
            base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": "Bearer %s" % api_key, "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=float(qcfg.get("timeout_sec", 60))) as response:
            raw = json.loads(response.read().decode("utf-8"))
        content = raw["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        plans = []
        for idx, item in enumerate(parsed.get("plans") or []):
            if not isinstance(item, dict):
                continue
            plans.append(
                research_plan(
                    round_id=round_id,
                    planner_source="qwen",
                    action="switch_family",
                    hypothesis=str(item.get("hypothesis") or "Qwen proposed plan."),
                    strategy_family=str(item.get("strategy_family") or "qwen_strategy")[:80],
                    builder_type=str(item.get("builder_type") or "template_plus_params"),
                    target_scenarios=item.get("target_scenarios") or ["official_full"],
                    parent_incumbent_id=memory.get("current_incumbent_id", "baseline_0000"),
                    expected_improvement=str(item.get("expected_improvement") or ""),
                    risk=str(item.get("risk") or "Qwen plan risk."),
                    fallback=str(item.get("fallback") or "Fallback to rule planner."),
                    params=item.get("params") or {},
                    modules=item.get("modules") or [],
                )
            )
        return plans, "qwen"
    except Exception as exc:
        return [], "qwen failed: %s" % exc

