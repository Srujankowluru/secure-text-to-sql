"""Commands: python -m sqla preflight, eval, taxonomy, security."""

from __future__ import annotations

import argparse
from pathlib import Path

from sqla.evaluate import evaluate, preflight
from sqla.security import write_report as write_security
from sqla.taxonomy import write_report as write_taxonomy


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("preflight", "eval", "taxonomy", "security"))
    parser.add_argument("--model", default="qwen2.5:7b-instruct")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    if args.command == "preflight":
        preflight(Path(args.out) if args.out else None)
        return
    if args.command == "taxonomy":
        print(write_taxonomy())
        return
    if args.command == "security":
        destination = Path(args.out) if args.out else Path("results/runs/security.json")
        print(write_security(destination))
        return
    evaluate(args.model, args.limit, Path(args.out) if args.out else None)


if __name__ == "__main__":
    main()
