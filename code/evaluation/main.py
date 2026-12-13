"""Standalone evaluator entrypoint."""
from __future__ import annotations

import sys
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent.parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from config import MARKETING_REQUESTS_CSV, OUTPUT_CSV
from evaluation.run_eval import run_full_evaluation


def main() -> None:
    report = run_full_evaluation(
        requests_csv=MARKETING_REQUESTS_CSV,
        output_csv=OUTPUT_CSV,
    )
    print(
        f"Evaluation complete: {report['passed_cases']}/{report['total_cases']} passed, "
        f"{len(report['schema_errors'])} schema errors."
    )


if __name__ == "__main__":
    main()
