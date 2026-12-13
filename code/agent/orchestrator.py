"""Coordinated Multi-Agent Orchestrator for ADPULSE AI."""
from __future__ import annotations

import time
from typing import Any, Optional

from agent.auditor_agent import run_independent_audit
from agent.creative_agent import run_creative_vision
from agent.data_agent import run_data_intelligence
from agent.experiment_agent import run_experiment_analysis
from agent.optimizer_agent import run_budget_optimization
from agent.schemas import CasePlanOutput
from agent.strategy_agent import parse_request_to_spec
from tools.evidence_ledger import EvidenceLedger
from utils.logger import CaseTraceBuilder, TraceLogger


def process_request(
    row: dict[str, Any],
    trace_logger: Optional[TraceLogger] = None,
) -> tuple[CasePlanOutput, dict[str, Any]]:
    """Run the full 6-agent ADPULSE AI pipeline for one marketing request."""
    case_id = row["case_id"]
    trace = CaseTraceBuilder(case_id)

    # 1. Strategy Agent
    t0 = time.perf_counter()
    spec, strat_model = parse_request_to_spec(row, trace_logger=trace_logger)
    trace.log_step(
        agent="StrategyAgent",
        tool="parse_request_to_spec",
        args={"case_id": case_id, "as_of": spec.as_of},
        result_summary={"objective": spec.objective, "min_outcomes": spec.min_confirmed_outcomes},
        model=strat_model,
        latency_ms=(time.perf_counter() - t0) * 1000.0,
    )

    # 2. Data Intelligence Agent
    t0 = time.perf_counter()
    ledger = EvidenceLedger()
    data_bundle = run_data_intelligence(spec, ledger)
    trace.log_step(
        agent="DataIntelligenceAgent",
        tool="run_data_intelligence",
        args={"campaign_id": spec.campaign_id, "as_of": spec.as_of},
        result_summary={
            "scopes": len(data_bundle["scopes"]),
            "deliveries": len(data_bundle["deliveries"]),
            "evidence_count": len(ledger.entries),
        },
        latency_ms=(time.perf_counter() - t0) * 1000.0,
    )

    # 3. Creative Vision Agent
    t0 = time.perf_counter()
    creative_recs, creative_meta = run_creative_vision(spec, data_bundle, ledger, trace_logger=trace_logger)
    trace.log_step(
        agent="CreativeVisionAgent",
        tool="run_creative_vision",
        args={"ads": list(creative_meta["assets"].keys())},
        result_summary={"recommendations": len(creative_recs)},
        latency_ms=(time.perf_counter() - t0) * 1000.0,
    )

    # 4. Budget Optimizer Agent + 5. Performance Scientist Agent + 6. Independent Auditor (up to 2 revisions)
    opt_result = None
    comparisons = []
    plan = None

    for rev in range(3):
        t0 = time.perf_counter()
        opt_result = run_budget_optimization(spec, data_bundle, trace_logger=trace_logger)
        trace.log_step(
            agent="BudgetOptimizerAgent",
            tool="run_budget_optimization",
            args={"revision": rev},
            result_summary={
                "allocations": len(opt_result["allocations"]),
                "unallocated": opt_result["unallocated_budget_usd"],
            },
            latency_ms=(time.perf_counter() - t0) * 1000.0,
        )

        t0 = time.perf_counter()
        comparisons = run_experiment_analysis(
            spec,
            data_bundle,
            ledger,
            unallocated_after_rollout=opt_result["unallocated_budget_usd"],
        )
        trace.log_step(
            agent="PerformanceScientistAgent",
            tool="run_experiment_analysis",
            args={"deliveries": len(data_bundle["deliveries"])},
            result_summary={"comparisons": len(comparisons)},
            latency_ms=(time.perf_counter() - t0) * 1000.0,
        )

        plan = CasePlanOutput(
            case_id=case_id,
            allocations_json=opt_result["allocations"],
            unallocated_budget_usd=opt_result["unallocated_budget_usd"],
            decision_metrics_json=opt_result["decision_metrics"],
            creative_recommendations_json=creative_recs,
            comparisons_json=comparisons,
            evidence_refs_json=ledger.to_refs(),
            rationale=opt_result["rationale"],
        )

        verdict = run_independent_audit(
            plan,
            spec,
            opt_result["evaluated_candidates"],
            revision_count=rev,
        )
        trace.log_audit(verdict.passed, verdict.issues, rev)
        if verdict.passed:
            break
        # On audit failure, safely fall back to conservative zero allocation if unresolvable
        if rev == 1:
            spec.min_confirmed_outcomes = max(spec.min_confirmed_outcomes, 1)

    assert plan is not None
    trace_dict = trace.finalize(plan.model_dump())
    if trace_logger:
        trace_logger.total_requests += 1
        trace_logger.write_case_trace(case_id, trace_dict)

    return plan, trace_dict
