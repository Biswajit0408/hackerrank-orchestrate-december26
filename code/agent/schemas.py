"""Pydantic schemas for ADPULSE AI multi-agent system and output contract."""
from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class SharedCapRule(BaseModel):
    ad_ids: list[str]
    cap_usd: float
    effective_on: Optional[str] = None


class SignedContributionTerm(BaseModel):
    ad_id: str
    value_usd: float
    effective_on: Optional[str] = None


class FixedBookingOption(BaseModel):
    label: str
    ad_id: str
    market: Optional[str] = None
    spend_usd: float
    expected_outcomes: Optional[int] = None
    expected_denominator: Optional[int] = None
    expected_secondary_num: Optional[int] = None
    is_bundle: bool = False
    bundle_legs: list[dict[str, Any]] = Field(default_factory=list)


class TestBudgetSpec(BaseModel):
    per_arm_media_usd: Optional[float] = None
    setup_fee_usd: float = 0.0
    total_estimated_cost_usd: Optional[float] = None
    target_market: Optional[str] = None
    result_deadline: Optional[str] = None
    draft_question: Optional[str] = None


class UnresolvedCohortSpec(BaseModel):
    cohort_size: int
    adjudicated_count: int
    unresolved_count: int
    observed_bad_count: int
    target_language_or_variant: Optional[str] = None


class DecisionSpec(BaseModel):
    """Structured business rule specification extracted from CSV + natural-language question."""
    case_id: str
    campaign_id: str
    question: str
    as_of: str
    decision_deadline: Optional[str] = None
    budget_usd: float
    objective: Literal["cost_per_outcome", "net_value", "max_confirmed_outcomes"]
    success_event: str
    outcome_value_usd: Optional[float] = None
    incentive_cost_usd: Optional[float] = None
    secondary_metric: str
    secondary_operator: Literal["<=", ">="]
    secondary_limit_pct: float

    # Extracted NL rules
    min_confirmed_outcomes: int = 0
    require_whole_block: bool = False
    full_budget_alternatives: bool = False
    shared_cap: Optional[SharedCapRule] = None
    signed_contributions: dict[str, SignedContributionTerm] = Field(default_factory=dict)
    fixed_booking_options: list[FixedBookingOption] = Field(default_factory=list)
    test_budget_spec: Optional[TestBudgetSpec] = None
    unresolved_cohort: Optional[UnresolvedCohortSpec] = None
    required_creative_phrase: Optional[str] = None
    reference_delivery_id: Optional[str] = None
    recommend_test_only_if_zero_settled_for: Optional[str] = None
    is_causal_credit_question: bool = False
    is_creative_placement_ab_question: bool = False
    is_disappointing_launch_question: bool = False
    is_peer_benchmark_question: bool = False
    is_rollout_plus_test_question: bool = False
    requires_zero_live_misroutes: bool = False
    use_latest_signed_reconciliation: bool = False
    defer_pending_audit: bool = False
    allow_top_crop_pct: Optional[int] = None
    image_locked_no_crop: bool = False
    per_market_secondary_cap_pct: Optional[float] = None
    rollout_markets: list[str] = Field(default_factory=list)
    conflicts_detected: list[str] = Field(default_factory=list)


class ScopeRef(BaseModel):
    scope_id: str


class AllocationRecord(BaseModel):
    ad_variant_id: str
    scope: ScopeRef
    allocation_usd: float


class MetricDetail(BaseModel):
    name: str
    value: Optional[float] = None
    unit: str
    status: Literal["confirmed", "pending", "unavailable", "partial_window", "projected"]


class SecondaryMetricDetail(MetricDetail):
    operator: Literal["<=", ">="]
    limit: float
    meets_limit: Optional[bool] = None


class DecisionMetricRecord(BaseModel):
    ad_variant_id: str
    scope: ScopeRef
    spend_usd: Optional[float] = None
    qualifying_outcomes: Optional[int] = None
    primary: MetricDetail
    secondary: SecondaryMetricDetail


class CreativeRecommendation(BaseModel):
    ad_variant_id: Optional[str] = None
    element: str
    proposed_change: str
    reference: Optional[str] = None
    reason: Optional[str] = None


class ComparisonRecord(BaseModel):
    status: Literal["analyzed", "proposed"]
    comparison_id: Optional[str] = None
    arms: list[str]
    varied: list[str]
    held_fixed: list[str]
    finding: Optional[str] = None
    decision_rule: Optional[str] = None
    estimated_cost_usd: Optional[float] = None
    available_for_test_usd: Optional[float] = None
    fits_budget: Optional[bool] = None
    fits_deadline: Optional[bool] = None


class EvidenceRef(BaseModel):
    source_id: str
    detail: str


class AuditVerdict(BaseModel):
    passed: bool
    issues: list[str] = Field(default_factory=list)
    revision_count: int = 0


class CasePlanOutput(BaseModel):
    case_id: str
    allocations_json: list[AllocationRecord] = Field(default_factory=list)
    unallocated_budget_usd: float
    decision_metrics_json: list[DecisionMetricRecord] = Field(default_factory=list)
    creative_recommendations_json: list[CreativeRecommendation] = Field(default_factory=list)
    comparisons_json: list[ComparisonRecord] = Field(default_factory=list)
    evidence_refs_json: list[EvidenceRef] = Field(default_factory=list)
    rationale: str
