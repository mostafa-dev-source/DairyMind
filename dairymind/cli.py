
"""Rebuild, export and evaluate the deterministic demonstration dataset."""
import argparse
import json
import os
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "2")

from .dataset import export, initialize
from .domain import COMPANIES, PRESETS, preset
from .evaluation import comparison
from .forecast import Forecasts

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("runtime/dairymind.sqlite3"))
    commands = parser.add_subparsers(dest="command", required=True)
    data = commands.add_parser("export", help="Export linked historical tables as UTF-8 CSV")
    data.add_argument("--out", type=Path, default=Path("runtime/dataset"))
    report = commands.add_parser("evaluate", help="Replay one preset and export both performance traces")
    report.add_argument("--scenario", choices=PRESETS, default="combined")
    report.add_argument("--company", choices=COMPANIES, default="hayat")
    report.add_argument("--hours", type=int, choices=range(24, 97), default=48, metavar="24–96")
    report.add_argument("--out", type=Path, default=Path("runtime/performance.json"))
    args = parser.parse_args()
    initialize(args.db)
    if args.command == "export":
        export(args.db, args.out)
    else:
        result = comparison(Forecasts(args.db), args.company, preset(args.scenario), args.hours)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(args.out.resolve())

if __name__ == "__main__":
    main()
