"""Independent LLM-as-a-Judge (with transparent local rubric fallback)."""
from __future__ import annotations

import json
from typing import Any, Optional

from agent.prompts import LLM_JUDGE_SYSTEM_PROMPT
from config import CONFIG
from utils.logger import TraceLogger


def judge_case_output(
    request_row: dict[str, Any],
    output_row: dict[str, Any],
    trace_data: Optional[dict[str, Any]] = None,
    trace_logger: Optional[TraceLogger] = None,
) -> dict[str, Any]:
    """Grade evidence grounding, strategic quality, and counterfactual clarity."""
    if CONFIG.has_llm_api and CONFIG.gemini_api_key:
        try:
            from google import genai
            client = genai.Client(api_key=CONFIG.gemini_api_key)
            prompt = (
                f"{LLM_JUDGE_SYSTEM_PROMPT}\n\n"
                f"Request: {json.dumps(request_row)}\n"
                f"Output: {json.dumps(output_row)}\n"
                f"Respond with JSON: {{\"passed\": true/false, \"score\": 1-5, \"reason\": \"...\"}}"
            )
            resp = client.models.generate_content(model=CONFIG.judge_model, contents=prompt)
            usage = getattr(resp, "usage_metadata", None)
            if trace_logger and usage:
                trace_logger.record_model_call(
                    "google-genai",
                    CONFIG.judge_model,
                    getattr(usage, "prompt_token_count", 0) or 0,
                    getattr(usage, "candidates_token_count", 0) or 0,
                )
            txt = (resp.text or "").strip()
            if txt.startswith("{"):
                return json.loads(txt)
        except Exception:
            pass

    # Transparent deterministic rubric judge (local fallback)
    ev_refs = json.loads(output_row.get("evidence_refs_json") or "[]")
    rationale = (output_row.get("rationale") or "").strip()
    has_evidence = len(ev_refs) > 0
    has_rationale = len(rationale) >= 20
    has_counterfactual = any(
        kw in rationale.lower()
        for kw in ["if ", "would change", "once ", "settle", "stabilize", "until "]
    )
    score = 5 if (has_evidence and has_rationale and has_counterfactual) else (4 if (has_evidence and has_rationale) else 2)
    return {
        "judge_mode": "local-rubric-fallback",
        "passed": has_evidence and has_rationale,
        "score": score,
        "reason": "Evidence refs and counterfactual rationale verified." if score >= 4 else "Missing evidence refs or rationale.",
    }
