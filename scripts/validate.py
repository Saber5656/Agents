#!/usr/bin/env python3
"""Run the repository's tests, offline harness benchmark and scoped portfolio audit.

This entrypoint intentionally requires the declared development dependency
(`pytest`). A missing dependency or an incomplete portfolio snapshot is a
failure; neither is silently converted into a pass.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path


def run(command: list[str], root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=root, text=True, capture_output=True)


class EvidenceWriter:
    """Persist validation evidence without replacing an earlier artifact."""

    def __init__(self, directory: Path | None) -> None:
        self.directory = directory.resolve() if directory else None

    def _reserve(self, name: str) -> Path | None:
        if self.directory is None:
            return None
        self.directory.mkdir(parents=True, exist_ok=True)
        original = self.directory / name
        index = 0
        while True:
            candidate = original if index == 0 else original.with_name(f"{original.stem}.{index}{original.suffix}")
            try:
                descriptor = os.open(candidate, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                index += 1
                continue
            os.close(descriptor)
            return candidate

    def save_text(self, name: str, content: str) -> Path | None:
        path = self._reserve(name)
        if path is not None:
            path.write_text(content, encoding="utf-8")
        return path

    def save_copy(self, name: str, source: Path) -> Path | None:
        path = self._reserve(name)
        if path is not None:
            path.write_bytes(source.read_bytes())
        return path


def test_summary(output: str) -> dict[str, int]:
    summary = {"collected": 0, "passed": 0, "failed": 0, "errors": 0, "skipped": 0, "xfailed": 0}
    # Only the totals from pytest -q count. Warnings and failure details may
    # themselves quote test summaries, and subtests do not add test cases.
    totals = output.strip().rpartition("\n")[2].strip("= ")
    if not re.search(r" in \d+(?:\.\d+)?s(?: \([\d:]+\))?$", totals):
        return summary
    for value, label in re.findall(r"(\d+) (passed|failed|errors?|skipped|xfailed)\b", totals):
        key = "errors" if label.startswith("error") else label
        summary[key] = int(value)
    summary["collected"] = sum(summary.values())
    return summary


def portfolio_manifest(root: Path, revision: str, path: Path) -> None:
    path.write_text(json.dumps({
        "audit_id": "validate-local",
        "repository_root": str(root),
        "revision_sha": revision,
        "scope": {"include": ["skills/*"], "exclude": []},
        "profile_source": {"default": "repo_native"},
        "mode": "full",
        "fail_policy": "report_only",
        "previous_report": None,
    }, indent=2) + "\n", encoding="utf-8")


def report_error(writer: EvidenceWriter, message: str) -> None:
    print(message, file=sys.stderr)
    writer.save_text("validation-error.txt", message + "\n")


def run_benchmark(root: Path, writer: EvidenceWriter) -> int:
    result = run([sys.executable, "-m", "harness", "benchmark", "--json"], root)
    writer.save_text("harness-benchmark.json", result.stdout)
    if result.stderr:
        writer.save_text("harness-benchmark-stderr.txt", result.stderr)
        print(result.stderr, file=sys.stderr, end="")
    try:
        report = json.loads(result.stdout)
    except ValueError:
        report = None
    if (not isinstance(report, dict) or report.get("suite") != "runner-v1"
            or report.get("cases") != 25 or report.get("repeats") != 3
            or report.get("checks") != report["cases"] * report["repeats"]
            or report.get("passed") != report["checks"]
            or type(report.get("handoff_bytes_max")) is not int
            or not 0 < report["handoff_bytes_max"] <= 4096
            or report.get("failures") != {} or result.returncode != 0):
        report_error(writer, f"harness benchmark failed or incomplete: {result.stdout}")
        return result.returncode or 1
    print(f"harness: {report['passed']}/{report['checks']} offline checks, "
          f"max handoff {report.get('handoff_bytes_max')} bytes, median {report.get('median_ms')} ms")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--skip-portfolio", action="store_true", help="omit the skill portfolio scan")
    parser.add_argument("--fail-on-skip", action="store_true", help="reject skipped pytest cases on release")
    parser.add_argument(
        "--evidence-dir",
        type=Path,
        help="copy raw test/scanner output and reports into this directory without overwriting existing files",
    )
    args = parser.parse_args()
    root = args.root.resolve()
    writer = EvidenceWriter(args.evidence_dir)

    dependency = run([sys.executable, "-c", "import pytest"], root)
    if dependency.returncode:
        report_error(writer, "validation error: pytest is missing; install requirements-dev.txt first")
        return 2

    test_paths = [path for path in (root / "tests", root / "skills") if path.exists()]
    if not test_paths:
        report_error(writer, "validation error: no test roots found")
        return 2
    command = [sys.executable, "-m", "pytest", "-q", "-rs", "--color=no", *[str(path) for path in test_paths]]
    tests = run(command, root)
    test_output = tests.stdout + tests.stderr
    writer.save_text("pytest-output.txt", test_output)
    counts = test_summary(tests.stdout)
    print(f"tests: discovered={counts['collected']} passed={counts['passed']} failed={counts['failed']} errors={counts['errors']} skipped={counts['skipped']} xfailed={counts['xfailed']}")
    for line in test_output.splitlines():
        if line.lstrip().startswith("SKIPPED"):
            print(f"tests: {line.strip()}")
    tests_failed = tests.returncode != 0
    if tests_failed:
        print(test_output, file=sys.stderr, end="")
    if counts["collected"] == 0:
        report_error(writer, "validation error: pytest discovered no tests")
        return 2

    test_code = tests.returncode
    if args.fail_on_skip and counts["skipped"]:
        report_error(writer, "validation error: release checks require zero skipped tests")
        test_code = test_code or 1

    benchmark_code = run_benchmark(root, writer)
    if args.skip_portfolio:
        print("portfolio: skipped by explicit option")
        return test_code or benchmark_code

    revision_result = run(["git", "rev-parse", "HEAD"], root)
    revision = revision_result.stdout.strip()
    if revision_result.returncode or not re.fullmatch(r"[0-9a-f]{40}", revision):
        report_error(writer, "validation error: cannot resolve a full Git HEAD revision")
        return 2

    scanner = root / "skills/skill-manager/scripts/scan_skill_portfolio.py"
    if not scanner.is_file():
        report_error(writer, f"validation error: referenced scanner is missing: {scanner}")
        return 2

    with tempfile.TemporaryDirectory(prefix="agents-validate-") as temp:
        evidence = Path(temp)
        manifest = evidence / "manifest.json"
        report_json = evidence / "portfolio-audit.json"
        report_md = evidence / "portfolio-audit.md"
        portfolio_manifest(root, revision, manifest)
        result = run([sys.executable, str(scanner), "--manifest", str(manifest), "--json", str(report_json), "--markdown", str(report_md)], root)
        scanner_output = result.stdout + result.stderr
        writer.save_text("portfolio-scanner-output.txt", scanner_output)
        if not report_json.is_file() or not report_md.is_file():
            report_error(writer, "validation error: portfolio scanner did not produce both evidence files")
            print(result.stderr, file=sys.stderr, end="")
            return 2
        writer.save_copy("portfolio-audit.json", report_json)
        writer.save_copy("portfolio-audit.md", report_md)
        try:
            report = json.loads(report_json.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            report_error(writer, f"validation error: portfolio scanner emitted invalid JSON: {error}")
            return 2
        if (not isinstance(report, dict)
                or not isinstance(report.get("audit"), dict)
                or not isinstance(report.get("summary"), dict)
                or not isinstance(report["summary"].get("metrics"), dict)
                or not isinstance(report.get("findings"), list)):
            report_error(writer, "portfolio error: invalid report structure")
            return 2
        audit = report["audit"]
        summary = report["summary"]
        metrics = summary["metrics"]
        print(
            "portfolio: status={status} skills={skills} findings={findings} blockers={blockers} "
            "compliance={compliance} scope_digest={digest}".format(
                status=audit.get("status", "missing"),
                skills=metrics.get("skill_count", "unknown"),
                findings=len(report.get("findings", [])),
                blockers=metrics.get("blocker_count", "unknown"),
                compliance=summary.get("compliance_status", "missing"),
                digest=audit.get("scope_digest", "missing"),
            )
        )
        if result.returncode == 2 or audit.get("status") != "complete":
            report_error(writer, f"portfolio error: {audit.get('incomplete_reason', result.stderr.strip() or 'audit incomplete')}")
            return 2
        inventory = report.get("inventory")
        if (not isinstance(inventory, list) or not inventory
                or type(metrics.get("skill_count")) is not int
                or metrics["skill_count"] != len(inventory)):
            report_error(writer, "portfolio error: empty or inconsistent skill inventory")
            return 2
        if type(metrics.get("blocker_count")) is not int or metrics["blocker_count"] < 0:
            report_error(writer, "portfolio error: invalid blocker count")
            return 2
        if result.returncode or summary.get("hard_gate_pass") is not True or metrics["blocker_count"] != 0:
            report_error(writer, result.stderr.strip() or "portfolio error: skill audit did not pass")
            return result.returncode or 1
    return test_code or benchmark_code


if __name__ == "__main__":
    raise SystemExit(main())
