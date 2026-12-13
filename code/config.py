"""ADPULSE AI — Configuration and Model Routing."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


REPO_ROOT = Path(__file__).resolve().parent.parent
DATASET_DIR = REPO_ROOT / "dataset"
CODE_DIR = REPO_ROOT / "code"
EVAL_DIR = CODE_DIR / "evaluation"
TRACES_DIR = CODE_DIR / "traces"

MARKETING_REQUESTS_CSV = DATASET_DIR / "marketing_requests.csv"
SAMPLE_REQUESTS_CSV = DATASET_DIR / "sample_marketing_requests.csv"
SAMPLE_OUTPUT_CSV = DATASET_DIR / "sample_output.csv"
CAMPAIGN_BRIEFS_DIR = DATASET_DIR / "campaign_briefs"
MEDIA_DIR = DATASET_DIR / "media"
OUTPUT_CSV = REPO_ROOT / "output.csv"

SQLITE_PATHS = {
    "ab_tests": DATASET_DIR / "ab_tests.sqlite",
    "ad_limits": DATASET_DIR / "ad_limits.sqlite",
    "ads": DATASET_DIR / "ads.sqlite",
    "case_scopes": DATASET_DIR / "case_scopes.sqlite",
    "delivery_report": DATASET_DIR / "delivery_report.sqlite",
    "outcome_reports": DATASET_DIR / "outcome_reports.sqlite",
    "secondary_reports": DATASET_DIR / "secondary_reports.sqlite",
    "video_segment_metrics": DATASET_DIR / "video_segment_metrics.sqlite",
}


@dataclass
class ModelConfig:
    """Model routing configuration with transparent local fallback."""
    gemini_api_key: Optional[str] = field(
        default_factory=lambda: os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    )
    openai_api_key: Optional[str] = field(default_factory=lambda: os.environ.get("OPENAI_API_KEY"))
    anthropic_api_key: Optional[str] = field(default_factory=lambda: os.environ.get("ANTHROPIC_API_KEY"))

    strategy_model: str = "gemini-2.5-flash"
    vision_model: str = "gemini-2.5-flash"
    reasoning_model: str = "gemini-2.5-pro"
    judge_model: str = "gemini-2.5-flash"

    # Pricing per 1M tokens (USD) for usage reporting when API calls occur
    pricing_per_1m: dict[str, tuple[float, float]] = field(
        default_factory=lambda: {
            "gemini-2.5-flash": (0.15, 0.60),
            "gemini-2.5-pro": (1.25, 10.00),
            "gpt-4o-mini": (0.15, 0.60),
            "gpt-4o": (2.50, 10.00),
            "local-evidence-fallback": (0.0, 0.0),
        }
    )

    @property
    def active_provider(self) -> str:
        if self.gemini_api_key:
            return "google-genai"
        if self.openai_api_key:
            return "openai"
        return "local-fallback"

    @property
    def has_llm_api(self) -> bool:
        return bool(self.gemini_api_key or self.openai_api_key)


CONFIG = ModelConfig()
