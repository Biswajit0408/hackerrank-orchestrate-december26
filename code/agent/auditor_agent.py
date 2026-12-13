"""Independent Red-Team Auditor Agent."""
from __future__ import annotations

from typing import Any

from agent.schemas import AuditVerdict, CasePlanOutput, DecisionSpec


def run_independent_audit(
    plan: CasePlanOutput,
    spec: DecisionSpec,
    evaluated_candidates: list[dict[str, Any]],
    revision_count: int = 0,
) -> AuditVerdict:
    """Challenge the proposed plan on math, eligibility, guardrails, and evidence."""
    issues: list[str] = []

    # 1. Budget reconciliation
    total_alloc = round(sum(a.allocation_usd for a in plan.allocations_json), 2)
    if total_alloc < -1e-6 or total_alloc > spec.budget_usd + 1e-6:
        issues.append(f"Allocated budget ${total_alloc} exceeds [0, {spec.budget_usd}].")
    if abs((total_alloc + plan.unallocated_budget_usd) - spec.budget_usd) > 1e-2:
        issues.append(
            f"Budget mismatch: allocated ({total_alloc}) + unallocated ({plan.unallocated_budget_usd}) != {spec.budget_usd}."
        )

    # 2. Eligibility & guardrail check on funded allocations
    cand_map = {(c["ad_id"], c["scope_id"]): c for c in evaluated_candidates}
    for alloc in plan.allocations_json:
        key = (alloc.ad_variant_id, alloc.scope.scope_id)
        cand = cand_map.get(key)
        if cand is None:
            issues.append(f"Funded {key} was not found in retrieved deliveries.")
            continue
        if not cand["scope_eligible"]:
            issues.append(f"Funded {key} has ineligible scope.")
        if not spec.fixed_booking_options and not cand["eligible_for_funding"]:
            issues.append(f"Funded {key} failed eligibility/guardrail: {cand['ineligibility_reasons']}")
        if not spec.fixed_booking_options and alloc.allocation_usd > cand["effective_cap_usd"] + 1e-6:
            issues.append(
                f"Funded {key} allocation ${alloc.allocation_usd} exceeds effective cap ${cand['effective_cap_usd']}."
            )

    # 3. Shared cap check
    if spec.shared_cap is not None:
        if spec.shared_cap.effective_on is None or spec.shared_cap.effective_on <= spec.as_of:
            shared_sum = sum(
                a.allocation_usd for a in plan.allocations_json if a.ad_variant_id in spec.shared_cap.ad_ids
            )
            if shared_sum > spec.shared_cap.cap_usd + 1e-6:
                issues.append(
                    f"Shared cap exceeded: {shared_sum} > {spec.shared_cap.cap_usd} for {spec.shared_cap.ad_ids}."
                )

    # 4. Evidence refs non-empty
    if not plan.evidence_refs_json:
        issues.append("No evidence_refs_json provided.")

    return AuditVerdict(
        passed=(len(issues) == 0),
        issues=issues,
        revision_count=revision_count,
    )
