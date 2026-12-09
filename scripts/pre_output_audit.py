"""Source-grounding audit for workflow run artifacts (plan Stage 4, layer 2).

Reads evidence-matrix.csv in a run directory and reports every claim that
is not marked verified or that carries no concrete supporting example.

Usage: python scripts/pre_output_audit.py <run-dir>
Exit code 0 when no violations are found, 1 otherwise. Stdlib only.
"""

import csv
import json
import sys
from pathlib import Path


def audit_run(run_dir):
    """Return {'passed': bool, 'rowsChecked': int, 'violations': [str]}."""
    run_dir = Path(run_dir)
    matrix_path = run_dir / "evidence-matrix.csv"
    violations = []
    rows = []

    if matrix_path.is_file():
        with matrix_path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    else:
        violations.append("evidence-matrix.csv missing")

    for position, row in enumerate(rows, start=1):
        claim = (row.get("claim") or "").strip()
        example = (row.get("example") or "").strip()
        status = (row.get("status") or "").strip().lower()
        if status != "verified":
            violations.append(
                "row {}: claim '{}' status is '{}', not 'verified'".format(
                    position, claim, status or "blank"
                )
            )
        if not example:
            violations.append(
                "row {}: claim '{}' has no supporting example".format(position, claim)
            )

    return {
        "passed": not violations,
        "rowsChecked": len(rows),
        "violations": violations,
    }


def main(argv):
    run_dir = argv[1] if len(argv) > 1 else "."
    report = audit_run(run_dir)
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
