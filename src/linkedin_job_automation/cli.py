from __future__ import annotations

import argparse
from pathlib import Path

from .config import load_config
from .linkedin import LinkedInBot
from .tracker import ApplicationTracker


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local LinkedIn Easy Apply assistant")
    parser.add_argument("--config", type=Path, default=Path("config.yml"), help="YAML configuration path")
    parser.add_argument(
        "--submit",
        action="store_true",
        help="Allow submission after an explicit per-application SUBMIT confirmation",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    config = load_config(args.config)
    tracker = ApplicationTracker(config.root / "data" / "applications.sqlite3")
    try:
        LinkedInBot(config, tracker, submit=args.submit).run()
    finally:
        csv_path, html_path = tracker.export_reports(config.root / "reports")
        print("CSV report: {}".format(csv_path), flush=True)
        print("HTML report: {}".format(html_path), flush=True)


if __name__ == "__main__":
    main()
