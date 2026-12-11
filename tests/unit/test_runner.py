"""以测试替身验证执行入口的控制流和退出码。"""

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import pytest

import run_tests
from docqa.report_evidence import phase_run_names


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for suite in ("unit", "integration"):
        (tmp_path / "tests" / suite).mkdir(parents=True)
    monkeypatch.setattr(run_tests, "probe_service", lambda: "3.5.0")
    monkeypatch.setattr(run_tests, "read_git_sha", lambda root: "a" * 40)
    return tmp_path


def _fake_pytest(
    monkeypatch: pytest.MonkeyPatch, exits: dict[str, int | Exception], *,
    with_transport: bool = False, with_historical_case: bool = False,
) -> list[tuple[list[str], dict]]:
    calls = []

    def fake(command: list[str], **settings: dict) -> subprocess.CompletedProcess:
        calls.append((command, settings))
        suite = Path(command[3]).name
        status = exits[suite]
        if isinstance(status, Exception):
            raise status
        xml_path = Path(next(arg.split("=", 1)[1] for arg in command if arg.startswith("--junitxml=")))
        testsuite = ET.Element("testsuite", tests="1")
        case = ET.SubElement(testsuite, "testcase", file=f"tests/{suite}/test_demo.py", name="test_example", time="0.1")
        if status == 1:
            ET.SubElement(case, "failure", message="故意失败")
        if suite == "integration" and with_transport:
            testsuite.set("tests", "2")
            negative = ET.SubElement(
                testsuite, "testcase", file="tests/integration/test_negative.py",
                name="test_invalid_input_rejection[NEG-002]", time="0.1",
            )
            ET.SubElement(negative, "failure", message="请求连接失败")
            evidence = settings["cwd"] / "runs" / settings["env"]["DOCQA_PHASE09_RUN"] / "cases/NEG-002"
            evidence.mkdir(parents=True)
            (evidence / "request-error.json").write_text(
                json.dumps({"category": "transport", "detail": "connection refused"}), encoding="utf-8",
            )
        if suite == "integration" and with_historical_case:
            case.set("file", "tests/integration/test_historical_regression.py")
            case.set("name", "test_historical_merge_order[HIST-001]")
            evidence = settings["cwd"] / "runs" / settings["env"]["DOCQA_PHASE11_RUN"] / "cases/HIST-001"
            evidence.mkdir(parents=True)
            (evidence / "historical-case.json").write_text(json.dumps({
                "case_id": "HIST-001", "issue_number": 4810, "fix_pr_number": 4813,
                "fix_commit": "a" * 40, "upstream_status": "FIX_MERGED",
            }), encoding="utf-8")
        settings["stdout"].write(b"pytest output\n")
        ET.ElementTree(testsuite).write(xml_path, encoding="utf-8")
        return subprocess.CompletedProcess(command, status)

    monkeypatch.setattr(run_tests.subprocess, "run", fake)
    return calls


def _files(root: Path) -> Path:
    return sorted((root / "runs").glob("phase10-*"))[-1]


@pytest.mark.parametrize(("integration_exit", "final_exit"), [(0, 0), (1, 1), (4, 2)])
def test_complete_runner_writes_reports(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, integration_exit: int, final_exit: int,
) -> None:
    calls = _fake_pytest(monkeypatch, {"unit": 0, "integration": integration_exit})
    assert run_tests.run(workspace) == final_exit
    run = _files(workspace)
    meta = json.loads((run / "run-metadata.json").read_text(encoding="utf-8"))
    assert meta["exit_code"] == final_exit
    assert (run / "report.html").is_file() and (run / "summary.json").is_file()
    assert (run / "pytest-unit.txt").read_bytes() == b"pytest output\n"
    assert len(calls) == 2
    for command, settings in calls:
        assert command[:3] == [sys.executable, "-m", "pytest"]
        assert settings["cwd"] == workspace and not settings.get("shell", False)
        assert {phase: settings["env"][f"DOCQA_{phase.upper()}_RUN"] for phase in meta["phase_runs"]} == phase_run_names(run.name)


def test_runner_isolates_historical_evidence_between_rounds(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _fake_pytest(monkeypatch, {"unit": 0, "integration": 0}, with_historical_case=True)
    case_paths = []
    for _ in range(2):
        assert run_tests.run(workspace) == 0
        run = _files(workspace)
        phase_name = phase_run_names(run.name)["phase11"]
        assert calls[-1][1]["env"]["DOCQA_PHASE11_RUN"] == phase_name
        summary = json.loads((run / "summary.json").read_text(encoding="utf-8"))
        index = json.loads((run / "evidence-index.json").read_text(encoding="utf-8"))
        assert index["phase_directories"]["phase11"] == f"runs/{phase_name}/cases"
        assert summary["regression"]["pass"] == 2 and summary["modules"]["历史缺陷回归"]["pass"] == 1
        [evidence] = index["cases"].values()
        assert evidence["historical_issue"]["number"] == 4810
        [artifact] = evidence["artifacts"]
        assert artifact["path"] == f"runs/{phase_name}/cases/HIST-001/historical-case.json"
        case_paths.append(workspace / artifact["path"])
    assert case_paths[0] != case_paths[1] and all(path.is_file() for path in case_paths)


def test_failed_process_still_reports_remaining_suite(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _fake_pytest(monkeypatch, {"unit": OSError("cannot start"), "integration": 0})
    assert run_tests.run(workspace) == 2 and len(calls) == 2
    assert (_files(workspace) / "report.html").is_file()
    meta = json.loads((_files(workspace) / "run-metadata.json").read_text(encoding="utf-8"))
    assert "cannot start" in " ".join(meta["execution_errors"])


def test_transport_has_priority_over_business_failure(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_pytest(monkeypatch, {"unit": 0, "integration": 1}, with_transport=True)
    assert run_tests.run(workspace) == 2
    run = _files(workspace)
    meta = json.loads((run / "run-metadata.json").read_text(encoding="utf-8"))
    summary = json.loads((run / "summary.json").read_text(encoding="utf-8"))
    assert meta["commands"]["integration"]["exit_code"] == 1 and meta["exit_code"] == 2
    assert summary["status"] == "ERROR" and summary["regression"]["fail"] == 2
    assert summary["regression"]["error"] == 0
    assert {row["failure_category"] for row in summary["cases"] if row["status"] == "FAIL"} == {
        "transport", "assertion_failure",
    }
    assert "NEG-002 本轮证据确认通信异常" in (run / "report.html").read_text(encoding="utf-8")


def test_unavailable_service_produces_environment_report(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable() -> str:
        raise OSError("connection refused")

    monkeypatch.setattr(run_tests, "probe_service", unavailable)
    calls = _fake_pytest(monkeypatch, {})
    assert run_tests.run(workspace) == 2
    assert not calls and "connection refused" in (_files(workspace) / "report.html").read_text(encoding="utf-8")


def test_report_write_error_sets_exit_three(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_report(*args: object) -> None:
        raise OSError("report disk failure")

    _fake_pytest(monkeypatch, {"unit": 0, "integration": 1})
    monkeypatch.setattr(run_tests, "write_report", fail_report)
    assert run_tests.run(workspace) == 3
    meta = json.loads((_files(workspace) / "run-metadata.json").read_text(encoding="utf-8"))
    assert meta["exit_code"] == 3 and "report disk failure" in meta["report_error"]


def test_run_directory_never_overwrites_previous_evidence(workspace: Path) -> None:
    when = datetime(2026, 12, 11, tzinfo=timezone.utc)
    first = run_tests.create_run_dir(workspace, when)
    marker = first / "old.txt"
    marker.write_text("old", encoding="utf-8")
    second = run_tests.create_run_dir(workspace, when)
    assert first != second and marker.read_text(encoding="utf-8") == "old"


def test_run_directory_avoids_existing_phase_directory(workspace: Path) -> None:
    when = datetime(2026, 12, 11, tzinfo=timezone.utc)
    old = workspace / "runs/phase08-20261211-080000-000000/cases"
    old.mkdir(parents=True)
    run = run_tests.create_run_dir(workspace, when)
    assert phase_run_names(run.name)["phase08"] != old.parent.name
    assert old.is_dir()
