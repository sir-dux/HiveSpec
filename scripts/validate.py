"""Structural validation for workflow run artifacts (plan Stage 4, layer 1).

Checks that a run directory contains the required lifecycle artifacts in
complete shape: request.md with filled objective/acceptance/approval
sections, approach.md, a non-empty evidence-matrix.csv whose rows carry
claim/source/example, and a qa-checklist.md with at least four items.

Usage: python scripts/validate.py <run-dir>
Exit code 0 when every check passes, 1 otherwise. Stdlib only.
"""

import csv
import json
import sys
from pathlib import Path

REQUIRED_ARTIFACTS = [
    "request.md",
    "approach.md",
    "evidence-matrix.csv",
    "qa-checklist.md",
]

REQUIRED_FIELDS = ("claim", "source", "example")


def _section_filled(text, heading):
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.strip().lower() == heading.lower():
            body = [
                later
                for later in lines[index + 1 :]
                if later.strip() and not later.startswith("#")
            ]
            return bool(body)
    return False


def validate_run(run_dir):
    """Return {'passed': bool, 'checks': [{'check': str, 'passed': bool}, ...]}."""
    run_dir = Path(run_dir)
    checks = []

    for name in REQUIRED_ARTIFACTS:
        checks.append(
            {
                "check": "artifact present: {}".format(name),
                "passed": (run_dir / name).is_file(),
            }
        )

    request_path = run_dir / "request.md"
    if request_path.is_file():
        text = request_path.read_text(encoding="utf-8")
        for heading in ("## Objective", "## Acceptance criteria", "## Approval"):
            checks.append(
                {
                    "check": "request section filled: {}".format(heading),
                    "passed": _section_filled(text, heading),
                }
            )

    matrix_path = run_dir / "evidence-matrix.csv"
    if matrix_path.is_file():
        with matrix_path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        checks.append(
            {
                "check": "evidence-matrix has at least one row",
                "passed": len(rows) > 0,
            }
        )
        for position, row in enumerate(rows, start=1):
            complete = all((row.get(field) or "").strip() for field in REQUIRED_FIELDS)
            checks.append(
                {
                    "check": "evidence row {} complete (claim/source/example)".format(
                        position
                    ),
                    "passed": complete,
                }
            )

    qa_path = run_dir / "qa-checklist.md"
    if qa_path.is_file():
        items = [
            line
            for line in qa_path.read_text(encoding="utf-8").splitlines()
            if line.strip().startswith("- [")
        ]
        checks.append(
            {
                "check": "qa-checklist has at least 4 items",
                "passed": len(items) >= 4,
            }
        )

    return {
        "passed": all(check["passed"] for check in checks),
        "checks": checks,
    }


def main(argv):
    run_dir = argv[1] if len(argv) > 1 else "."
    report = validate_run(run_dir)
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
