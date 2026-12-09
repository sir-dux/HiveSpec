"""Four-stage workflow runner (plan Tasks 3, 4, 6).

Executes task-input -> research -> development -> verification-delivery
for one task definition, enforcing each stage gate before proceeding:

1. task-input: writes an approved request.md task record.
2. research: writes approach.md and evidence-matrix.csv; stops unless
   every finding is verified and carries a concrete example.
3. development: verifies every declared deliverable exists.
4. verification-delivery: runs structural validation, source-grounding
   audit, and the test suite (when the base has one); on pass, writes the
   delivery record under reports/<task-id>/.

Usage: python -m workflow.runner --task tasks/pilot-task.json [--base DIR]
Prints a JSON result; exit code 0 only when the run completes. Stdlib only.
"""

import csv
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from pre_output_audit import audit_run  # noqa: E402
from validate import validate_run  # noqa: E402
from workflow.catalog import Catalog  # noqa: E402


def _fill(template_text, mapping):
    filled = template_text
    for key, value in mapping.items():
        filled = filled.replace("{{" + key + "}}", value)
    return filled


def _bullets(items):
    return "\n".join("- {}".format(item) for item in items) if items else "- (none)"


def _run_tests(base):
    """Run the base test suite when one exists; otherwise report a skip."""
    if not (base / "tests").is_dir():
        return True, ["skipped: no tests directory in base"], True
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
        cwd=str(base),
        capture_output=True,
        text=True,
    )
    output = (proc.stderr or proc.stdout).strip().splitlines()
    return proc.returncode == 0, output[-3:], False


def run_workflow(task, base=None):
    """Run all four stages for a task dict; return the result dict."""
    base = Path(base) if base else ROOT
    templates = base / "templates"
    task_id = task["taskId"]
    run_dir = base / "research" / task_id
    run_dir.mkdir(parents=True, exist_ok=True)

    catalog = Catalog(base / "catalog.db")
    run_id = catalog.start_run(task_id)
    result = {
        "taskId": task_id,
        "catalogRunId": run_id,
        "status": "stop",
        "stages": {},
    }

    def stop(stage, key, value):
        result["stages"][stage] = "blocked"
        result[key] = value
        catalog.finish_run(run_id, "stop")
        catalog.close()
        return result

    # Stage 1 — task input: approved task record.
    request_text = _fill(
        (templates / "request.md").read_text(encoding="utf-8"),
        {
            "objective": task["objective"],
            "constraints": _bullets(task.get("constraints", [])),
            "outputs": _bullets(task.get("requiredOutputs", [])),
            "acceptance_criteria": _bullets(task.get("acceptanceCriteria", [])),
            "approver": task.get("approver", "task requester"),
            "approval_basis": task.get(
                "approvalBasis", "explicit instruction to implement the plan"
            ),
        },
    )
    (run_dir / "request.md").write_text(request_text, encoding="utf-8")
    catalog.set_stage(run_id, "task-input", "approved")
    catalog.add_artifact(run_id, "task-record", run_dir / "request.md")
    result["stages"]["task-input"] = "approved"

    # Stage 2 — research: approach plus evidence matrix; gate on grounding.
    approach_text = _fill(
        (templates / "approach.md").read_text(encoding="utf-8"),
        {
            "sources": _bullets(task.get("sources", [])),
            "approaches": _bullets(task.get("approaches", [])),
            "recommended_approach": task.get("recommendedApproach", ""),
        },
    )
    (run_dir / "approach.md").write_text(approach_text, encoding="utf-8")
    findings = task.get("findings", [])
    with (run_dir / "evidence-matrix.csv").open(
        "w", newline="", encoding="utf-8"
    ) as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["claim", "source", "example", "status"]
        )
        writer.writeheader()
        for row in findings:
            writer.writerow(
                {field: row.get(field, "") for field in writer.fieldnames}
            )
            catalog.add_evidence(
                run_id,
                row.get("claim", ""),
                row.get("source", ""),
                row.get("example", ""),
                row.get("status", ""),
            )
    (run_dir / "qa-checklist.md").write_text(
        (templates / "qa-checklist.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    pre_audit = audit_run(run_dir)
    if not pre_audit["passed"]:
        return stop("research", "auditViolations", pre_audit["violations"])
    catalog.set_stage(run_id, "research", "complete")
    catalog.add_artifact(run_id, "approach", run_dir / "approach.md")
    catalog.add_artifact(run_id, "evidence-matrix", run_dir / "evidence-matrix.csv")
    result["stages"]["research"] = "complete"

    # Stage 3 — development: every declared deliverable must exist.
    missing = [
        rel for rel in task.get("deliverables", []) if not (base / rel).is_file()
    ]
    if missing:
        return stop("development", "missingDeliverables", missing)
    for rel in task.get("deliverables", []):
        catalog.add_artifact(run_id, "deliverable", rel)
    catalog.set_stage(run_id, "development", "complete")
    result["stages"]["development"] = "complete"
    result["artifacts"] = list(task.get("deliverables", []))

    # Stage 4 — verification and delivery: both gates plus tests.
    structural = validate_run(run_dir)
    audit = audit_run(run_dir)
    tests_passed, test_summary, tests_skipped = _run_tests(base)
    result["verification"] = {
        "structural": structural["passed"],
        "audit": audit["passed"],
        "tests": tests_passed,
        "testsSkipped": tests_skipped,
        "structuralChecks": len(structural["checks"]),
        "auditRows": audit["rowsChecked"],
    }
    (run_dir / "audit-report.json").write_text(
        json.dumps(
            {
                "structural": structural,
                "audit": audit,
                "testsPassed": tests_passed,
                "testsSkipped": tests_skipped,
                "testSummary": test_summary,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    if not (structural["passed"] and audit["passed"] and tests_passed):
        return stop("verification-delivery", "verification", result["verification"])

    reports_dir = base / "reports" / task_id
    reports_dir.mkdir(parents=True, exist_ok=True)
    qa_final = (
        (templates / "qa-checklist.md")
        .read_text(encoding="utf-8")
        .replace("- [ ]", "- [x]")
    )
    (reports_dir / "qa-checklist.md").write_text(qa_final, encoding="utf-8")
    test_result = (
        "skipped (no tests directory in base)"
        if tests_skipped
        else "{} — {}".format("pass" if tests_passed else "fail", "; ".join(test_summary))
    )
    delivery_text = _fill(
        (templates / "delivery.md").read_text(encoding="utf-8"),
        {
            "task_id": task_id,
            "objective": task["objective"],
            "artifacts": _bullets(
                list(result["artifacts"]) + [str(run_dir / "audit-report.json")]
            ),
            "structural_result": "pass ({} checks)".format(len(structural["checks"])),
            "audit_result": "pass ({} evidence rows verified)".format(
                audit["rowsChecked"]
            ),
            "test_result": test_result,
            "demonstrated": task.get("demonstrated", ""),
            "projected": task.get("projected", ""),
            "limits": task.get("evidenceLimits", ""),
            "risks": _bullets(task.get("remainingRisks", [])),
        },
    )
    delivery_path = reports_dir / "delivery.md"
    delivery_path.write_text(delivery_text, encoding="utf-8")
    catalog.add_artifact(run_id, "delivery-record", delivery_path)
    catalog.set_stage(run_id, "verification-delivery", "complete")
    catalog.finish_run(run_id, "complete")

    result["stages"]["verification-delivery"] = "complete"
    result["status"] = "complete"
    result["deliveryRecord"] = str(delivery_path)
    catalog.close()
    return result


def main(argv):
    task_path = None
    base = "."
    index = 1
    while index < len(argv):
        if argv[index] == "--task" and index + 1 < len(argv):
            task_path = argv[index + 1]
            index += 2
        elif argv[index] == "--base" and index + 1 < len(argv):
            base = argv[index + 1]
            index += 2
        else:
            index += 1
    if not task_path:
        print("usage: python -m workflow.runner --task TASK.json [--base DIR]")
        return 2
    task = json.loads(Path(task_path).read_text(encoding="utf-8"))
    result = run_workflow(task, base)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "complete" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
