"""ADPULSE AI — Main CLI Entrypoint.

Usage:
    python code/main.py            # Run all 500 scored requests -> output.csv + evaluation reports
    python code/main.py --sample   # Validate on 37 sample requests against sample_output.csv
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from agent.orchestrator import process_request
from config import (
    CONFIG,
    MARKETING_REQUESTS_CSV,
    OUTPUT_CSV,
    SAMPLE_OUTPUT_CSV,
    SAMPLE_REQUESTS_CSV,
    TRACES_DIR,
)
from evaluation.run_eval import run_full_evaluation
from utils.cache import CACHE
from utils.csv_writer import write_output_csv
from utils.logger import TraceLogger


def run_pipeline(
    requests_csv: Path,
    output_csv: Path,
    sample_expected_csv: Path | None = None,
    limit: int | None = None,
) -> None:
    print(f"ADPULSE AI starting (mode={CONFIG.active_provider})...")
    with open(requests_csv, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if limit is not None:
        rows = rows[:limit]

    trace_logger = TraceLogger()
    plans = []
    for idx, row in enumerate(rows, start=1):
        plan, _ = process_request(row, trace_logger=trace_logger)
        plans.append(plan)
        if idx % 50 == 0 or idx == len(rows):
            print(f"  Processed {idx}/{len(rows)} requests...")

    write_output_csv(plans, output_csv)
    print(f"Wrote {len(plans)} rows to {output_csv}")

    usage = trace_logger.get_usage_summary()
    report = run_full_evaluation(
        requests_csv=requests_csv,
        output_csv=output_csv,
        sample_expected_csv=sample_expected_csv,
        usage_summary=usage,
    )
    print(
        f"Evaluation: {report['passed_cases']}/{report['total_cases']} passed | "
        f"Schema errors: {len(report['schema_errors'])}"
    )
    if report.get("sample_alignment"):
        sa = report["sample_alignment"]
        print(
            f"Sample Alignment ({sa['count']} cases): "
            f"Selection F1={sa['mean_selection_f1']}, "
            f"Unallocated MAE=${sa['mean_unallocated_mae_usd']}"
        )
    CACHE.close_all()


def main() -> None:
    parser = argparse.ArgumentParser(description="ADPULSE AI Marketing Intelligence Agent")
    parser.add_argument("--sample", action="store_true", help="Run on 37 sample requests and validate against sample_output.csv")
    parser.add_argument("--limit", type=int, default=None, help="Optional limit on number of requests")
    args = parser.parse_args()

    if args.sample:
        run_pipeline(
            requests_csv=SAMPLE_REQUESTS_CSV,
            output_csv=TRACES_DIR / "sample_predictions.csv",
            sample_expected_csv=SAMPLE_OUTPUT_CSV,
            limit=args.limit,
        )
    else:
        run_pipeline(
            requests_csv=MARKETING_REQUESTS_CSV,
            output_csv=OUTPUT_CSV,
            sample_expected_csv=None,
            limit=args.limit,
        )


if __name__ == "__main__":
    main()
