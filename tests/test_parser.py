"""Tests for GitHub Actions log parsing."""

from __future__ import annotations

import json

import pytest

from gha_log_parser.cli import main
from gha_log_parser.parser import (
    GitHubActionsLogError,
    classify_failure,
    extract_error_message,
    extract_stack_trace,
    parse_run_url,
    summarize_run,
)


class FakeClient:
    """Fake GitHub client for tests."""

    def __init__(self, jobs: list[dict[str, object]], logs: str):
        self.jobs = jobs
        self.logs = logs

    def list_jobs(self, run_id: str) -> list[dict[str, object]]:
        assert run_id == "12345"
        return self.jobs

    def download_job_logs(self, job: dict[str, object]) -> str:
        assert job["name"] == "test"
        return self.logs


def failed_job() -> dict[str, object]:
    """Return a representative failed job payload."""
    return {
        "name": "test",
        "conclusion": "failure",
        "logs_url": "https://example.test/logs",
        "steps": [
            {"name": "Install", "conclusion": "success"},
            {"name": "Run tests", "conclusion": "failure"},
        ],
    }


def test_parse_run_url() -> None:
    reference = parse_run_url("https://github.com/octo-org/demo/actions/runs/12345")
    assert reference.owner == "octo-org"
    assert reference.repo == "demo"
    assert reference.run_id == "12345"


def test_parse_run_url_rejects_non_github() -> None:
    with pytest.raises(GitHubActionsLogError, match="github.com"):
        parse_run_url("https://example.com/octo-org/demo/actions/runs/12345")


def test_pytest_failure_summary() -> None:
    logs = """
    =========================== FAILURES ===========================
    FAILED tests/test_math.py::test_total - AssertionError: expected 4
    Traceback (most recent call last):
      File "tests/test_math.py", line 10, in test_total
        assert total == 4
    AssertionError: expected 4
    """
    summary = summarize_run(
        "https://github.com/octo-org/demo/actions/runs/12345",
        lambda _owner, _repo: FakeClient([failed_job()], logs),
    )
    assert summary.failing_step_name == "Run tests"
    assert summary.error_message == "FAILED tests/test_math.py::test_total - AssertionError: expected 4"
    assert summary.suggested_fix_category == "test_failure"
    assert summary.stack_trace[0] == "Traceback (most recent call last):"


def test_typescript_build_error_extraction() -> None:
    logs = """
    npm run build
    src/index.ts(12,7): error TS2322: Type 'string' is not assignable to type 'number'.
    """
    assert extract_error_message(logs) == "error TS2322: Type 'string' is not assignable to type 'number'."
    assert classify_failure(logs, extract_error_message(logs)) == "build_error"


def test_lint_error_extraction() -> None:
    logs = """
    pylint gha_log_parser
    gha_log_parser/parser.py:44:0: C0116: Missing function or method docstring (missing-function-docstring)
    """
    assert "C0116" in extract_error_message(logs)
    assert classify_failure(logs, extract_error_message(logs)) == "lint_error"


def test_javascript_stack_trace() -> None:
    logs = """
    TypeError: Cannot read properties of undefined (reading 'name')
        at parseFailure (/home/runner/work/app/src/parser.js:12:9)
        at main (/home/runner/work/app/src/cli.js:3:1)
    """
    assert extract_stack_trace(logs) == [
        "TypeError: Cannot read properties of undefined (reading 'name')",
        "at parseFailure (/home/runner/work/app/src/parser.js:12:9)",
        "at main (/home/runner/work/app/src/cli.js:3:1)",
    ]


def test_cli_outputs_json(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    logs = "FAILED tests/test_app.py::test_app - AssertionError: no"

    class CliFakeClient(FakeClient):
        def __init__(self, owner: str, repo: str, token: str | None = None, api_base: str = ""):
            assert (owner, repo, token, api_base) == ("octo-org", "demo", None, "https://api.github.com")
            super().__init__([failed_job()], logs)

    monkeypatch.setattr("gha_log_parser.cli.GitHubClient", CliFakeClient)
    assert main(["https://github.com/octo-org/demo/actions/runs/12345"]) == 0

    output = json.loads(capsys.readouterr().out)
    assert output["failing_job_name"] == "test"
    assert output["failing_step_name"] == "Run tests"
    assert output["suggested_fix_category"] == "test_failure"


def test_no_failed_jobs_is_error() -> None:
    jobs = [{"name": "test", "conclusion": "success", "steps": []}]
    with pytest.raises(GitHubActionsLogError, match="No failed job"):
        summarize_run(
            "https://github.com/octo-org/demo/actions/runs/12345",
            lambda _owner, _repo: FakeClient(jobs, ""),
        )
