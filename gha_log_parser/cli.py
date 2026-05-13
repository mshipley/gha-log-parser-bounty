"""Command line interface for GitHub Actions log parsing."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence

from gha_log_parser.github import GitHubClient
from gha_log_parser.parser import GitHubActionsLogError, summarize_run


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="gha-log-parser",
        description="Parse a GitHub Actions run URL and print a structured JSON failure summary.",
    )
    parser.add_argument("run_url", help="GitHub Actions run URL, e.g. https://github.com/org/repo/actions/runs/123")
    parser.add_argument("--token", help="GitHub token. Defaults to GITHUB_TOKEN when set.")
    parser.add_argument("--api-base", default="https://api.github.com", help="GitHub API base URL.")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON output.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)
    token = args.token or os.environ.get("GITHUB_TOKEN")

    try:
        summary = summarize_run(
            args.run_url,
            client_factory=lambda owner, repo: GitHubClient(
                owner=owner,
                repo=repo,
                token=token,
                api_base=args.api_base,
            ),
        )
    except GitHubActionsLogError as exc:
        print(json.dumps({"error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 1

    indent = 2 if args.pretty else None
    print(json.dumps(summary.to_dict(), indent=indent, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
