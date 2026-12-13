"""Structured trace logger and token usage tracker for ADPULSE AI."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from config import CONFIG, TRACES_DIR


@dataclass
class ModelUsageRecord:
    provider: str
    model: str
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    @property
    def estimated_cost_usd(self) -> float:
        in_rate, out_rate = CONFIG.pricing_per_1m.get(self.model, (0.0, 0.0))
        return (self.input_tokens / 1_000_000.0) * in_rate + (
            self.output_tokens / 1_000_000.0
        ) * out_rate


class TraceLogger:
    """Records per-case agent traces and cumulative token/cost usage."""

    def __init__(self, trace_dir: Path = TRACES_DIR) -> None:
        self.trace_dir = trace_dir
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        self.usage_by_model: dict[str, ModelUsageRecord] = {}
        self.total_requests: int = 0

    def record_model_call(
        self,
        provider: str,
        model: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
    ) -> None:
        key = f"{provider}:{model}"
        if key not in self.usage_by_model:
            self.usage_by_model[key] = ModelUsageRecord(provider=provider, model=model)
        rec = self.usage_by_model[key]
        rec.calls += 1
        rec.input_tokens += int(input_tokens)
        rec.output_tokens += int(output_tokens)

    def write_case_trace(self, case_id: str, trace_data: dict[str, Any]) -> Path:
        path = self.trace_dir / f"{case_id}.json"
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(trace_data, f, ensure_ascii=False, indent=2)
        return path

    def get_usage_summary(self) -> dict[str, Any]:
        models = []
        total_calls = 0
        total_in = 0
        total_out = 0
        total_cost = 0.0
        for rec in self.usage_by_model.values():
            models.append(
                {
                    "provider": rec.provider,
                    "model": rec.model,
                    "calls": rec.calls,
                    "input_tokens": rec.input_tokens,
                    "output_tokens": rec.output_tokens,
                    "total_tokens": rec.total_tokens,
                    "estimated_cost_usd": round(rec.estimated_cost_usd, 6),
                }
            )
            total_calls += rec.calls
            total_in += rec.input_tokens
            total_out += rec.output_tokens
            total_cost += rec.estimated_cost_usd

        n = max(1, self.total_requests)
        total_tokens = total_in + total_out
        return {
            "total_requests": self.total_requests,
            "total_calls": total_calls,
            "total_input_tokens": total_in,
            "total_output_tokens": total_out,
            "total_tokens": total_tokens,
            "avg_tokens_per_request": round(total_tokens / n, 2),
            "estimated_total_cost_usd": round(total_cost, 6),
            "estimated_cost_per_request_usd": round(total_cost / n, 6),
            "models": models,
        }


class CaseTraceBuilder:
    """Accumulates step-by-step tool calls, agent invocations, and auditor verdicts for one case."""

    def __init__(self, case_id: str) -> None:
        self.case_id = case_id
        self.start_ts = time.perf_counter()
        self.events: list[dict[str, Any]] = []
        self.errors: list[str] = []
        self.auditor_verdicts: list[dict[str, Any]] = []

    def log_step(
        self,
        agent: str,
        tool: str,
        args: dict[str, Any] | None = None,
        result_summary: Any = None,
        model: Optional[str] = None,
        latency_ms: Optional[float] = None,
    ) -> None:
        self.events.append(
            {
                "agent": agent,
                "tool": tool,
                "args": args or {},
                "result_summary": result_summary,
                "model": model,
                "latency_ms": round(latency_ms, 2) if latency_ms is not None else None,
            }
        )

    def log_error(self, msg: str) -> None:
        self.errors.append(msg)

    def log_audit(self, passed: bool, issues: list[str], revision: int) -> None:
        self.auditor_verdicts.append(
            {"revision": revision, "passed": passed, "issues": issues}
        )

    def finalize(self, final_output: dict[str, Any]) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "total_latency_ms": round((time.perf_counter() - self.start_ts) * 1000.0, 2),
            "events": self.events,
            "auditor_verdicts": self.auditor_verdicts,
            "errors": self.errors,
            "final_output": final_output,
        }
