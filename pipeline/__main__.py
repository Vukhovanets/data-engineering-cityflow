from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .validator import run_quality_pipeline


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    q = sub.add_parser("quality")
    q.add_argument("--student", required=True, choices=[f"S{i:02d}" for i in range(1, 11)])
    q.add_argument("--input", required=True, type=Path)
    q.add_argument("--reference-time", required=True)
    q.add_argument("--scope", default="project", choices=["project", "test"])
    q.add_argument("--fail-before-commit", action="store_true")

    args = parser.parse_args()
    if args.command == "quality":
        try:
            code, payload = run_quality_pipeline(
                student_id=args.student,
                input_dir=args.input,
                reference_time_str=args.reference_time,
                scope=args.scope,
                fail_before_commit=args.fail_before_commit,
            )
            print(json.dumps(payload, ensure_ascii=False))
            return code
        except Exception as exc:
            err = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
            print(json.dumps({"status": "FAILED", "error_code": err}), file=sys.stderr)
            return 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
