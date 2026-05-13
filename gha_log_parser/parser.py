"""Parsing and summarization logic for GitHub Actions failures."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlparse


class GitHubActionsLogError(RuntimeError):
    """Raised when a run cannot be summarized."""


class ActionsClient(Protocol):
    """Client methods required by the summarizer."""

    def list_jobs(self, run_id: str) -> list[dict[str, Any]]:
        """Return jobs for a workflow run."""

    def download_job_logs(self, job: dict[str, Any]) -> str:
        """Return log text for a workflow job."""


@dataclass(frozen=True)
class RunReference:
    """Parsed GitHub Actions run URL."""

    owner: str
    repo: str
    run_id: str


@dataclass(frozen=True)
class FailureSummary:
    """Structured summary of a GitHub Actions failure."""

    run_url: str
    repository: str
    run_id: str
    failing_job_name: str
    failing_step_name: str
    error_message: str
    stack_trace: list[str]
    suggested_fix_category: str

    def to_dict(self) -> dict[str, Any]:
        """Convert the summary to JSON-serializable data."""
        return {
            "run_url": self.run_url,
            "repository": self.repository,
            "run_id": self.run_id,
            "failing_job_name": self.failing_job_name,
            "failing_step_name": self.failing_step_name,
            "error_message": self.error_message,
            "stack_trace": self.stack_trace,
            "suggested_fix_category": self.suggested_fix_category,
        }


def parse_run_url(run_url: str) -> RunReference:
    """Parse a GitHub Actions run URL into owner, repo, and run id."""
    parsed = urlparse(run_url)
    if parsed.netloc.lower() not in {"github.com", "www.github.com"}:
        raise GitHubActionsLogError("URL must point to github.com")

    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) < 5 or parts[2] != "actions" or parts[3] != "runs":
        raise GitHubActionsLogError("URL must look like https://github.com/OWNER/REPO/actions/runs/RUN_ID")

    owner, repo, run_id = parts[0], parts[1], parts[4]
    if not run_id.isdigit():
        raise GitHubActionsLogError("GitHub Actions run id must be numeric")
    return RunReference(owner=owner, repo=repo, run_id=run_id)


def summarize_run(run_url: str, client_factory: Callable[[str, str], ActionsClient]) -> FailureSummary:
    """Fetch and summarize the first failed job in a GitHub Actions run."""
    reference = parse_run_url(run_url)
    client = client_factory(reference.owner, reference.repo)
    jobs = client.list_jobs(reference.run_id)
    if not jobs:
        raise GitHubActionsLogError("No jobs were found for this workflow run")

    failed_job = _first_failed_job(jobs)
    if failed_job is None:
        raise GitHubActionsLogError("No failed job was found for this workflow run")

    step_name = _first_failed_step_name(failed_job)
    log_text = client.download_job_logs(failed_job)
    error_message = extract_error_message(log_text)
    stack_trace = extract_stack_trace(log_text)
    fix_category = classify_failure(log_text, error_message)

    return FailureSummary(
        run_url=run_url,
        repository=f"{reference.owner}/{reference.repo}",
        run_id=reference.run_id,
        failing_job_name=str(failed_job.get("name") or "<unknown job>"),
        failing_step_name=step_name,
        error_message=error_message,
        stack_trace=stack_trace,
        suggested_fix_category=fix_category,
    )


def extract_error_message(log_text: str) -> str:
    """Extract the most useful single-line error message from logs."""
    patterns = [
        re.compile(r"(?P<message>FAILED\s+.+)", re.IGNORECASE),
        re.compile(r"(?P<message>E\s+(?:AssertionError|TypeError|ValueError|RuntimeError).+)"),
        re.compile(r"(?P<message>AssertionError:?.*)"),
        re.compile(r"(?P<message>error TS\d+:.+)", re.IGNORECASE),
        re.compile(r"(?P<message>(?:SyntaxError|TypeError|ReferenceError):\s*.+)"),
        re.compile(r"(?P<message>(?:eslint|pylint|ruff|flake8).*(?:error|warning).*)", re.IGNORECASE),
        re.compile(r"(?P<message>[A-Z]\d{4}:\s*.+)"),
        re.compile(r"(?P<message>::error.*)", re.IGNORECASE),
        re.compile(r"(?P<message>\berror\b.+)", re.IGNORECASE),
    ]
    for line in _clean_lines(log_text):
        for pattern in patterns:
            match = pattern.search(line)
            if match:
                return _strip_ci_annotations(match.group("message"))
    return "No specific error message found"


def extract_stack_trace(log_text: str, limit: int = 30) -> list[str]:
    """Extract Python or JavaScript-style stack trace lines from logs."""
    lines = _clean_lines(log_text)
    trace = _extract_python_trace(lines) or _extract_javascript_trace(lines)
    return trace[:limit]


def classify_failure(log_text: str, error_message: str) -> str:
    """Classify a failure into a suggested fix category."""
    haystack = f"{log_text}\n{error_message}".lower()
    if any(token in haystack for token in ("eslint", "pylint", "ruff", "flake8", "lint", "no-unused")):
        return "lint_error"
    if any(token in haystack for token in ("error ts", "tsc", "compilation", "syntaxerror", "build failed")):
        return "build_error"
    if any(token in haystack for token in ("pytest", "jest", "failed ", "assertionerror", "test failed", "expect(")):
        return "test_failure"
    return "unknown"


def _first_failed_job(jobs: list[dict[str, Any]]) -> dict[str, Any] | None:
    for job in jobs:
        if str(job.get("conclusion", "")).lower() in {"failure", "timed_out", "cancelled"}:
            return job
    for job in jobs:
        if str(job.get("status", "")).lower() == "failure":
            return job
    return None


def _first_failed_step_name(job: dict[str, Any]) -> str:
    steps = job.get("steps")
    if isinstance(steps, list):
        for step in steps:
            if isinstance(step, dict) and str(step.get("conclusion", "")).lower() in {"failure", "timed_out"}:
                return str(step.get("name") or "<unknown step>")
    return "<unknown step>"


def _clean_lines(log_text: str) -> list[str]:
    cleaned: list[str] = []
    for raw_line in log_text.splitlines():
        line = re.sub(r"^\d{4}-\d{2}-\d{2}T\S+\s+", "", raw_line).strip("\r")
        if line.strip():
            cleaned.append(line)
    return cleaned


def _strip_ci_annotations(message: str) -> str:
    return re.sub(r"^::error\s+(?:[^:]+::)?", "", message).strip()


def _extract_python_trace(lines: list[str]) -> list[str]:
    for index, line in enumerate(lines):
        if "Traceback (most recent call last):" not in line:
            continue
        trace = [line.strip()]
        for following in lines[index + 1 :]:
            if not following.startswith((" ", "File ", "E   ", "    ")) and not re.match(
                r"^(AssertionError|TypeError|ValueError|RuntimeError|KeyError|ImportError|ModuleNotFoundError)",
                following,
            ):
                break
            trace.append(following.strip())
        return trace
    return []


def _extract_javascript_trace(lines: list[str]) -> list[str]:
    for index, line in enumerate(lines):
        if re.search(r"(SyntaxError|TypeError|ReferenceError):", line):
            trace = [line.strip()]
            for following in lines[index + 1 :]:
                if not following.strip().startswith("at "):
                    break
                trace.append(following.strip())
            return trace
    return []
