import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "validate.py"
SPEC = importlib.util.spec_from_file_location("validate", SCRIPT)
assert SPEC and SPEC.loader
validate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(validate)


def test_evidence_writer_preserves_existing_artifacts(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    existing = evidence / "pytest-output.txt"
    existing.write_text("previous run\n", encoding="utf-8")

    writer = validate.EvidenceWriter(evidence)
    saved = writer.save_text("pytest-output.txt", "current run\n")

    assert saved == evidence / "pytest-output.1.txt"
    assert existing.read_text(encoding="utf-8") == "previous run\n"
    assert saved.read_text(encoding="utf-8") == "current run\n"


def test_evidence_writer_copies_reports_without_overwriting(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence"
    source = tmp_path / "portfolio-audit.json"
    source.write_text('{"status": "complete"}\n', encoding="utf-8")
    evidence.mkdir()
    (evidence / "portfolio-audit.json").write_text("kept\n", encoding="utf-8")

    saved = validate.EvidenceWriter(evidence).save_copy("portfolio-audit.json", source)

    assert saved == evidence / "portfolio-audit.1.json"
    assert (evidence / "portfolio-audit.json").read_text(encoding="utf-8") == "kept\n"
    assert saved.read_text(encoding="utf-8") == '{"status": "complete"}\n'


def test_concurrent_evidence_writers_preserve_both_results(tmp_path, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    barrier = threading.Barrier(2)
    original = validate.EvidenceWriter._reserve
    def reserve(writer, name):
        target = original(writer, name)
        barrier.wait(timeout=3)
        return target
    monkeypatch.setattr(validate.EvidenceWriter, "_reserve", reserve)
    with ThreadPoolExecutor(max_workers=2) as pool:
        paths = list(pool.map(lambda text: validate.EvidenceWriter(tmp_path).save_text("result.txt", text), ["first", "second"]))
    assert len(set(paths)) == 2
    assert {path.read_text() for path in paths} == {"first", "second"}


def test_offline_benchmark_runs_in_selected_root_and_keeps_evidence(tmp_path, monkeypatch):
    import json
    import subprocess
    commands = []

    def invoke(command, root):
        assert root == tmp_path
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, json.dumps({
            'suite': 'runner-v1', 'repeats': 3, 'cases': 25, 'passed': 75, 'checks': 75,
            'failures': {}, 'median_ms': 4, 'handoff_bytes_max': 3320,
        }), '')

    monkeypatch.setattr(validate, 'run', invoke)
    assert validate.run_benchmark(tmp_path, validate.EvidenceWriter(tmp_path)) == 0
    assert commands[0][1:] == ['-m', 'harness', 'benchmark', '--json']
    assert json.loads((tmp_path / 'harness-benchmark.json').read_text())['checks'] == 75


def test_benchmark_regressions_and_empty_evidence_fail_validation(tmp_path, monkeypatch):
    import subprocess
    for rc, out in ((1, '{"checks":1,"passed":0}'), (0, ''), (0, '{}'), (0, '[]'),
                    (0, '{"checks":0,"passed":0,"failures":{}}')):
        monkeypatch.setattr(validate, 'run', lambda *args: subprocess.CompletedProcess([], rc, out, ''))
        assert validate.run_benchmark(tmp_path, validate.EvidenceWriter(tmp_path)) != 0


def test_inconsistent_benchmark_counts_fail_closed(tmp_path, monkeypatch):
    import json
    import subprocess
    report = {'suite': 'runner-v1', 'cases': 25, 'repeats': 3, 'checks': 1, 'passed': 1, 'failures': {}}
    monkeypatch.setattr(validate, 'run',
                        lambda *args: subprocess.CompletedProcess([], 0, json.dumps(report), ''))
    assert validate.run_benchmark(tmp_path, validate.EvidenceWriter(tmp_path)) != 0


def test_handoff_measurement_required_and_bounded_even_if_counts_pass(tmp_path, monkeypatch):
    import json
    import subprocess
    data = {'suite': 'runner-v1', 'cases': 25, 'repeats': 3, 'checks': 75, 'passed': 75,
            'failures': {}, 'median_ms': 1}
    for size in (None, True, 0, 4097):
        report = dict(data, handoff_bytes_max=size)
        monkeypatch.setattr(validate, 'run',
                            lambda *args: subprocess.CompletedProcess([], 0, json.dumps(report), ''))
        assert validate.run_benchmark(tmp_path, validate.EvidenceWriter(tmp_path)) != 0


def test_release_rejects_skips_even_if_pytest_exits_zero(monkeypatch):
    import subprocess
    import sys

    output = '1 passed, 2 skipped in 1s'
    monkeypatch.setattr(validate, 'run', lambda *args: subprocess.CompletedProcess([], 0, output, ''))
    monkeypatch.setattr(validate, 'run_benchmark', lambda *args: 0)
    monkeypatch.setattr(sys, 'argv', ['validate.py', '--skip-portfolio'])
    assert validate.main() == 0
    monkeypatch.setattr(sys, 'argv', ['validate.py', '--skip-portfolio', '--fail-on-skip'])
    assert validate.main() == 1
    output = 'Warning: 1 skipped before retry\n3 passed, 1 warning in 1s'
    assert validate.main() == 0
    output = '1 skipped in a warning, 2 passed in a message'
    assert validate.main() == 2


def test_pytest_totals_ignore_warning_counts_and_subtests():
    output = '9 tests collected in a warning\n1600 passed, 656 subtests passed in 245.95s (0:04:05)'
    assert validate.test_summary(output)['collected'] == 1600
    assert validate.test_summary('1 error, 12 skipped in 0.45s')['errors'] == 1


def test_release_validator_requires_nonempty_complete_audit_without_blockers(monkeypatch):
    import json
    import subprocess
    import sys

    def run(command, root):
        output = ""
        if "pytest" in command:
            output = "1 passed in 1.00s"
        if command[:2] == ["git", "rev-parse"]:
            output = "a" * 40
        if "--manifest" in command:
            Path(command[command.index("--json") + 1]).write_text(json.dumps(report))
            Path(command[command.index("--markdown") + 1]).write_text("# Audit")
            return subprocess.CompletedProcess(command, scanner_exit, output, "")
        return subprocess.CompletedProcess(command, 0, output, "")

    monkeypatch.setattr(sys, "argv", ["validate.py"])
    monkeypatch.setattr(validate, "run", run)
    monkeypatch.setattr(validate, "run_benchmark", lambda *args: 0)
    for count, gate, blockers, scanner_exit, expected in (
        (1, True, 0, 0, 0),
        (1, False, 1, 0, 1),
        (0, True, 0, 0, 2),
        (1, True, 0, 1, 1),
        (1, True, 1, 0, 1),
        (1, True, False, 0, 2),
        (1, True, 0.0, 0, 2),
    ):
        report = {"audit": {"status": "complete"}, "inventory": [{}] * count,
                  "findings": [{"severity": "medium"}],
                  "summary": {"hard_gate_pass": gate, "metrics": {
                      "skill_count": count, "blocker_count": blockers}}}
        assert validate.main() == expected

    for report in (None, [], {"inventory": None}, {"findings": None},
                   {"audit": None}, {"summary": {"metrics": []}},
                   {"audit": {"status": "complete"}, "inventory": None, "findings": [],
                    "summary": {"hard_gate_pass": True, "metrics": {"skill_count": 1, "blocker_count": 0}}}):
        assert validate.main() == 2
