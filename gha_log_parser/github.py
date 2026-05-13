"""Small GitHub Actions API client."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from gha_log_parser.parser import GitHubActionsLogError


@dataclass(frozen=True)
class GitHubClient:
    """Fetch workflow jobs and logs for a GitHub repository."""

    owner: str
    repo: str
    token: str | None = None
    api_base: str = "https://api.github.com"

    def list_jobs(self, run_id: str) -> list[dict[str, Any]]:
        """Return all jobs for a workflow run."""
        jobs: list[dict[str, Any]] = []
        page = 1
        while True:
            path = f"/repos/{self.owner}/{self.repo}/actions/runs/{run_id}/jobs"
            payload = self._get_json(path, {"per_page": "100", "page": str(page)})
            batch = payload.get("jobs", [])
            if not isinstance(batch, list):
                raise GitHubActionsLogError("GitHub jobs response did not contain a jobs list")
            jobs.extend(batch)
            if len(batch) < 100:
                return jobs
            page += 1

    def download_job_logs(self, job: dict[str, Any]) -> str:
        """Return text logs for a job."""
        logs_url = job.get("logs_url")
        if not isinstance(logs_url, str) or not logs_url:
            raise GitHubActionsLogError(f"Job {job.get('name', '<unknown>')} does not include a logs_url")
        return self._get_text(logs_url)

    def _get_json(self, path: str, query: dict[str, str]) -> dict[str, Any]:
        url = f"{self.api_base.rstrip('/')}{path}?{urllib.parse.urlencode(query)}"
        text = self._get_text(url)
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise GitHubActionsLogError(f"GitHub returned invalid JSON for {path}") from exc
        if not isinstance(payload, dict):
            raise GitHubActionsLogError(f"GitHub returned an unexpected JSON shape for {path}")
        return payload

    def _get_text(self, url: str) -> str:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "gha-log-parser/0.1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
                return response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            message = exc.read().decode("utf-8", errors="replace")
            raise GitHubActionsLogError(f"GitHub API request failed with HTTP {exc.code}: {message}") from exc
        except urllib.error.URLError as exc:
            raise GitHubActionsLogError(f"GitHub API request failed: {exc.reason}") from exc
