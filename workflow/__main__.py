"""CLI: python -m workflow {init,validate,pilot}"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .orchestrator import Workflow
from .validator import validate_run_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="workflow", description="Multi-agent workflow (Input -> Research -> Development)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="create a new run directory")
    p_init.add_argument("--base", default="runs")
    p_init.add_argument("--task-id", required=True)
    p_init.add_argument("--run-id", default="run-001")

    p_val = sub.add_parser("validate", help="validate a run directory (hashes, manifest, audit log)")
    p_val.add_argument("run_dir")

    p_pilot = sub.add_parser("pilot", help="execute the scripted S0-S7 pilot run (D5)")
    p_pilot.add_argument("--base", default="runs")

    args = parser.parse_args(argv)

    if args.command == "init":
        wf = Workflow.create(Path(args.base), args.task_id, args.run_id)
        print(wf.run_dir)
        return 0
    if args.command == "validate":
        errors = validate_run_dir(Path(args.run_dir))
        for err in errors:
            print(err)
        print("VALID" if not errors else "INVALID")
        return 1 if errors else 0
    if args.command == "pilot":
        from .pilot import run_pilot

        print(run_pilot(Path(args.base)))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
