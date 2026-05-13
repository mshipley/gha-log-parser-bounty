# GitHub Actions Log Parser

`gha-log-parser` turns a GitHub Actions run URL into a structured JSON failure summary for CI triage systems.

## Features

- Accepts a GitHub Actions run URL.
- Finds the first failed job and failed step from the GitHub Actions jobs API.
- Downloads the failed job log.
- Extracts the error message, stack trace, and suggested fix category.
- Handles test failures, TypeScript/build errors, and linting errors.
- Uses only the Python standard library at runtime.

## Installation

```bash
python -m pip install .
```

For development:

```bash
python -m pip install -e .
python -m pip install pytest pylint
```

## Usage

```bash
gha-log-parser https://github.com/octo-org/demo/actions/runs/123456789 --pretty
```

For private repositories or higher rate limits, provide a GitHub token:

```bash
GITHUB_TOKEN=ghp_xxx gha-log-parser https://github.com/octo-org/demo/actions/runs/123456789
```

## Example Output

```json
{
  "error_message": "FAILED tests/test_math.py::test_total - AssertionError: expected 4",
  "failing_job_name": "test",
  "failing_step_name": "Run tests",
  "repository": "octo-org/demo",
  "run_id": "123456789",
  "run_url": "https://github.com/octo-org/demo/actions/runs/123456789",
  "stack_trace": [
    "Traceback (most recent call last):",
    "File \"tests/test_math.py\", line 10, in test_total",
    "assert total == 4",
    "AssertionError: expected 4"
  ],
  "suggested_fix_category": "test_failure"
}
```

## Suggested Fix Categories

- `test_failure`: pytest, Jest, assertion, or expectation failures.
- `build_error`: TypeScript, syntax, compilation, or build failures.
- `lint_error`: pylint, ruff, flake8, ESLint, or lint-rule failures.
- `unknown`: the log did not match a known category.

## Development Checks

```bash
python -m pytest
python -m pylint gha_log_parser tests
```
