"""使用独立构造的 JUnit 和证据验证报告。"""

import json
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from pypdf import PdfWriter

from docqa.report_evidence import phase_run_names
from docqa.reporter import write_report

RUN_NAME = "phase10-20261211-100000-123456"
UNIT = ("tests/unit/test_generator.py", "test_case", "PASS")
MERGE = ("tests/integration/test_merge.py", "test_merge_pdf[MERGE-001]", "PASS")
EXPLORE = ("tests/integration/test_negative.py", "test_explore_reorder_out_of_range", "PASS")


def _json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _xml(run: Path, suite: str, cases: list[tuple[str, str, str]]) -> None:
    testsuite = ET.Element("testsuite", tests=str(len(cases)))
    for file, name, status in cases:
        testcase = ET.SubElement(
            testsuite, "testcase", file=file.replace("/", "\\"),
            classname=file.removesuffix(".py").replace("/", "."), name=name, time="0.125",
        )
        if status != "PASS":
            child = ET.SubElement(testcase, {"FAIL": "failure", "ERROR": "error", "SKIP": "skipped"}[status])
            child.set("message", '<script>alert("样本")</script>')
            child.text = "独立断言信息 < & >"
    ET.ElementTree(testsuite).write(run / f"pytest-{suite}.xml", encoding="utf-8")


def _setup(
    root: Path, unit: list[tuple[str, str, str]], integration: list[tuple[str, str, str]],
    run_id: str = RUN_NAME,
) -> tuple[Path, dict]:
    run = root / "runs" / run_id
    run.mkdir(parents=True)
    commands = {}
    for suite, cases in (("unit", unit), ("integration", integration)):
        _xml(run, suite, cases)
        commands[suite] = {
            "exit_code": int(any(status in ("FAIL", "ERROR") for _, _, status in cases)),
        }
    metadata = {"run_id": run_id, "phase_runs": phase_run_names(run_id), "commands": commands}
    return run, metadata


def _case(root: Path, run: Path, phase: str, case_id: str) -> Path:
    return root / "runs" / phase_run_names(run.name)[phase] / "cases" / case_id


@pytest.mark.parametrize(("status", "exit_code"), [("PASS", 0), ("FAIL", 1), ("ERROR", 2), ("SKIP", 2)])
def test_regression_statuses(tmp_path: Path, status: str, exit_code: int) -> None:
    run, metadata = _setup(tmp_path, [(*UNIT[:2], status)], [MERGE])
    result = write_report(tmp_path, run, metadata)
    assert result["regression"]["total"] == 2
    assert result["pytest"]["unit"][status.lower()] == 1
    assert result["regression"]["pass"] == 1 + int(status == "PASS")
    assert result["exit_code"] == exit_code


@pytest.mark.parametrize(("declared", "cases"), [
    (34, []), (3, [MERGE]), (0, [MERGE]),
], ids=["declared-34-empty", "declared-too-many", "declared-too-few"])
def test_junit_count_mismatch_preserves_available_results(
    tmp_path: Path, declared: int, cases: list[tuple[str, str, str]],
) -> None:
    run, metadata = _setup(tmp_path, [UNIT], cases)
    path = run / "pytest-integration.xml"
    tree = ET.parse(path)
    tree.getroot().set("tests", str(declared))
    tree.write(path, encoding="utf-8")
    result = write_report(tmp_path, run, metadata)
    assert (result["status"], result["exit_code"]) == ("ERROR", 2)
    assert result["pytest"]["unit"]["pass"] == 1
    assert result["pytest"]["integration"]["total"] == len(cases)
    assert result["regression"]["total"] == 1 + len(cases)
    assert any(
        path.name in warning and f"tests={declared}" in warning and "数量不一致" in warning
        for warning in result["warnings"]
    )
    assert "统计范围不完整" in (run / "report.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("empty", ["unit", "integration"])
def test_each_required_suite_needs_result_records(tmp_path: Path, empty: str) -> None:
    run, metadata = _setup(
        tmp_path, [] if empty == "unit" else [UNIT], [] if empty == "integration" else [MERGE],
    )
    result = write_report(tmp_path, run, metadata)
    assert (result["status"], result["exit_code"]) == ("ERROR", 2)
    assert result["pytest"][empty]["total"] == 0 and result["regression"]["pass"] == 1
    assert any(empty in warning and "没有有效" in warning for warning in result["warnings"])


@pytest.mark.parametrize("broken", ['<testcase name="test_present" time="0.1"/>', '<testcase/>'])
def test_invalid_junit_declaration_or_result_has_no_false_pass(tmp_path: Path, broken: str) -> None:
    run, metadata = _setup(tmp_path, [UNIT], [MERGE])
    unnamed = broken == "<testcase/>"
    declaration = ' tests="1"' if unnamed else ""
    (run / "pytest-integration.xml").write_text(
        f"<testsuite{declaration}>{broken}</testsuite>", encoding="utf-8",
    )
    result = write_report(tmp_path, run, metadata)
    assert (result["status"], result["exit_code"]) == ("ERROR", 2)
    assert result["regression"]["pass"] == (1 if unnamed else 2)
    clue = "name" if unnamed else "tests"
    assert any("pytest-integration.xml" in warning and clue in warning for warning in result["warnings"])


def test_pytest_junit_wrapped_suite(tmp_path: Path) -> None:
    run, metadata = _setup(tmp_path, [UNIT], [MERGE])
    (run / "pytest-unit.xml").write_text(
        r'''<?xml version="1.0" encoding="utf-8"?>
<testsuites name="pytest tests">
  <testsuite name="pytest" errors="0" failures="0" skipped="0" tests="2" time="0.125"
             timestamp="2026-12-11T18:24:07+08:00" hostname="localhost">
    <properties><property name="component" value="docqa"/></properties>
    <testcase classname="tests.unit.test_demo" name="test_simple" file="tests\unit\test_demo.py" line="1" time="0.010"/>
    <testcase classname="tests.unit.test_demo.TestClass" name="test_param[one]"
              file="tests\unit\test_demo.py" line="2" time="0.020"><system-out>stdout</system-out></testcase>
  </testsuite>
</testsuites>''', encoding="utf-8",
    )
    result = write_report(tmp_path, run, metadata)
    assert (result["status"], result["exit_code"]) == ("PASS", 0)
    assert result["pytest"]["unit"]["pass"] == 2 and result["regression"]["total"] == 3
    assert result["cases"][1]["node_id"] == "tests/unit/test_demo.py::TestClass::test_param[one]"


@pytest.mark.parametrize("count_name", ["failures", "errors", "skipped"])
def test_junit_outcome_counts_match_the_recorded_elements(tmp_path: Path, count_name: str) -> None:
    run, metadata = _setup(tmp_path, [UNIT], [MERGE])
    path = run / "pytest-integration.xml"
    tree = ET.parse(path)
    tree.getroot().set(count_name, "1")
    tree.write(path, encoding="utf-8")
    result = write_report(tmp_path, run, metadata)
    assert (result["status"], result["exit_code"]) == ("ERROR", 2)
    assert result["pytest"]["integration"]["pass"] == 1
    assert any(f"{count_name}=1" in warning and "数量不一致" in warning for warning in result["warnings"])


@pytest.mark.parametrize("valid", [True, False], ids=["valid", "equal-aggregate-but-wrong-suites"])
def test_multiple_junit_suites_are_checked_individually(tmp_path: Path, valid: bool) -> None:
    run, metadata = _setup(tmp_path, [UNIT], [MERGE])
    split = (1, 1) if valid else (2, 0)
    (run / "pytest-unit.xml").write_text(f"""
<testsuites>
  <testsuite name="first" tests="{split[0]}"><testcase name="test_first" classname="tests.unit.test_a"/></testsuite>
  <testsuite name="second" tests="{split[1]}"><testcase name="test_second" classname="tests.unit.test_b"/></testsuite>
</testsuites>""", encoding="utf-8")
    result = write_report(tmp_path, run, metadata)
    assert result["pytest"]["unit"]["total"] == 2 and result["regression"]["pass"] == 3
    assert (result["status"], result["exit_code"]) == (("PASS", 0) if valid else ("ERROR", 2))
    if not valid:
        assert all(
            any(name in warning and "数量不一致" in warning for warning in result["warnings"])
            for name in ("first", "second")
        )


@pytest.mark.parametrize("status", ["PASS", "ERROR"])
def test_exploration_is_separate(tmp_path: Path, status: str) -> None:
    run, metadata = _setup(
        tmp_path, [("tests/unit/test_generator.py", "test_case", "PASS")], [(*EXPLORE[:2], status)]
    )
    case = _case(tmp_path, run, "phase09", "NEG-008")
    _json(case / "response.json", {"status_code": 200, "media_type": "application/pdf", "body": "output.pdf"})
    (case / "output.pdf").write_bytes(b"%PDF-1.4")
    _json(case / "negative-result.json", {
        "verdict": "OBSERVED", "matches_expected": None, "actual_page_ids": ["A001"],
        "status_code": 200, "media_type": "application/pdf", "body": "output.pdf",
    })
    result = write_report(tmp_path, run, metadata)
    row = next(row for row in result["cases"] if row["exploratory"])
    assert row["case_id"] == "NEG-008" and row["status"] == status
    assert result["pytest"]["total"]["total"] == 2
    assert result["regression"]["pass_rate"] == 100.0
    assert result["regression"]["total"] == 1
    assert result["exploration"]["observed"] == int(status == "PASS")
    assert result["exploration"]["error"] == int(status == "ERROR")


def test_exploration_missing_response_is_incomplete(tmp_path: Path) -> None:
    run, metadata = _setup(tmp_path, [UNIT], [EXPLORE])
    _json(_case(tmp_path, run, "phase09", "NEG-008") / "negative-result.json", {"verdict": "OBSERVED"})
    result = write_report(tmp_path, run, metadata)
    assert (result["status"], result["exit_code"]) == ("ERROR", 2)
    assert result["exploration"]["observed"] == 0
    assert result["cases"][1]["display_status"] == "INCOMPLETE"
    assert result["cases"][1]["status"] == "PASS" and result["pytest"]["integration"]["pass"] == 1
    assert result["regression"]["pass"] == 1
    assert any("NEG-008" in warning and "探索证据不足" in warning for warning in result["warnings"])
    assert any("探索记录" in warning for warning in result["warnings"])


def test_pass_rate_includes_skipped_in_denominator(tmp_path: Path) -> None:
    unit = [("tests/unit/test_future.py", status, status) for status in ("PASS", "FAIL", "SKIP")]
    run, metadata = _setup(tmp_path, unit, [])
    result = write_report(tmp_path, run, metadata)
    assert result["regression"]["pass_rate"] == 33.33
    assert result["modules"]["其他"]["total"] == 3


def test_zero_cases_has_no_denominator(tmp_path: Path) -> None:
    run, metadata = _setup(tmp_path, [], [])
    result = write_report(tmp_path, run, metadata)
    assert result["regression"]["total"] == 0
    assert result["regression"]["pass_rate"] is None
    assert result["exit_code"] == 2


@pytest.mark.parametrize("same_failure", [True, False], ids=["known", "changed"])
def test_known_failure_depends_on_response_signature(tmp_path: Path, same_failure: bool) -> None:
    name = "test_invalid_input_rejection[NEG-003]"
    run, metadata = _setup(tmp_path, [UNIT], [("tests/integration/test_negative.py", name, "FAIL")])
    case = _case(tmp_path, run, "phase09", "NEG-003")
    message = "Job failed: java.io.IOException: JPDFium merge failed" if same_failure else "Different error"
    _json(case / "request.json", {"file_field": "fileInput", "form": {}})
    _json(case / "response.json", {
        "status_code": 500, "media_type": "application/json", "body": "response.bin",
    })
    _json(case / "response.bin", {"error": message})
    _json(case / "negative-result.json", {
        "verdict": "FAIL", "status_code": 500, "media_type": "application/json",
        "category": "server_error", "error_fields": {"error": message},
        "checks": {"status": False, "diagnostic": False},
    })
    _json(case / "expected-error.json", {"basis": "空文件应明确拒绝", "status_code": 400})
    result = write_report(tmp_path, run, metadata)
    row = result["cases"][1]
    assert (result["status"], result["exit_code"]) == ("FAIL", 1)
    assert row["known_failure"] is same_failure
    assert row["status"] == "FAIL" and row["failure_category"] == "server_error"
    assert row["failed_checks"] == ["status", "diagnostic"]


@pytest.mark.parametrize("angle", [90, 180])
def test_known_rotation_failure_depends_on_current_pdf(tmp_path: Path, angle: int) -> None:
    name = "test_invalid_input_rejection[NEG-006]"
    run, metadata = _setup(tmp_path, [], [("tests/integration/test_negative.py", name, "FAIL")])
    case = _case(tmp_path, run, "phase09", "NEG-006")
    _json(case / "request.json", {"form": {}})
    _json(case / "response.json", {"status_code": 200, "media_type": "application/pdf", "body": "output.pdf"})
    _json(case / "negative-result.json", {
        "verdict": "FAIL", "status_code": 200, "media_type": "application/pdf",
        "category": "unexpected_success",
    })
    writer = PdfWriter()
    for _ in range(3):
        writer.add_blank_page(width=210, height=297).rotate(angle)
    writer.write(case / "output.pdf")
    row = write_report(tmp_path, run, metadata)["cases"][0]
    assert row["known_failure"] is (angle == 90)
    assert row["actual"]["有效角度"] == [angle] * 3


def test_duplicate_case_uses_worst_outcome(tmp_path: Path) -> None:
    key = ("tests/unit/test_generator.py", "test_same")
    run, metadata = _setup(tmp_path, [(*key, "PASS"), (*key, "FAIL")], [MERGE])
    result = write_report(tmp_path, run, metadata)
    assert (result["status"], result["exit_code"]) == ("FAIL", 1)
    assert result["pytest"]["unit"]["total"] == 2
    assert result["regression"]["total"] == 2 and result["regression"]["fail"] == 1
    assert result["cases"][0]["occurrences"] == 2
    assert any("重复" in warning for warning in result["warnings"])


def test_pytest_failed_call_and_teardown_records_count_before_dedup(tmp_path: Path) -> None:
    run, metadata = _setup(tmp_path, [(*UNIT[:2], "FAIL"), (*UNIT[:2], "ERROR")], [MERGE])
    result = write_report(tmp_path, run, metadata)
    assert result["pytest"]["unit"]["total"] == 2
    assert result["pytest"]["unit"]["fail"] == result["pytest"]["unit"]["error"] == 1
    assert result["regression"]["total"] == 2 and result["regression"]["error"] == 1
    assert result["cases"][0]["occurrences"] == 2 and result["cases"][0]["status"] == "ERROR"
    assert result["exit_code"] == 2
    assert not any("统计范围不完整" in warning for warning in result["warnings"])


@pytest.mark.parametrize(("file", "name", "phase", "case_id", "artifact", "record"), [
    ("test_merge.py", MERGE[1], "phase06", "MERGE-001", "failure.json", {
        "category": "communication", "error_type": "StirlingConnectionError", "message": "connection refused",
    }),
    ("test_split.py", "test_split_pdf[SPLIT-001]", "phase07", "SPLIT-001", "failure.json", {
        "stage": "communication", "detail": "StirlingTimeoutError: timed out",
    }),
    ("test_metamorphic.py", "test_merge_associativity", "phase08", "MR-003", "relation-result.json", {
        "failure": "[transport] right/merge StirlingTimeoutError: timed out",
        "operations": [{"step": "left/merge", "status_code": 200}, {"step": "right/merge"}],
    }),
    ("test_negative.py", "test_invalid_input_rejection[NEG-003]", "phase09", "NEG-003", "request-error.json", {
        "category": "transport", "detail": "connection refused",
    }),
    ("test_historical_regression.py", "test_historical_merge_order[HIST-001]", "phase11", "HIST-001", "failure.json", {
        "stage": "communication", "detail": "StirlingConnectionError: connection refused",
    }),
], ids=["merge", "split", "metamorphic", "negative", "historical"])
def test_confirmed_transport_evidence_sets_execution_error(
    tmp_path: Path, file: str, name: str, phase: str, case_id: str, artifact: str, record: dict,
) -> None:
    run, metadata = _setup(tmp_path, [UNIT], [(f"tests/integration/{file}", name, "FAIL")])
    case = _case(tmp_path, run, phase, case_id)
    _json(case / artifact, record)
    if phase == "phase08":
        _json(case / "left/merge/response.json", {"status_code": 200})
    result = write_report(tmp_path, run, metadata)
    row = result["cases"][1]
    assert row["status"] == "FAIL" and row["failure_category"] == "transport"
    assert (result["status"], result["exit_code"]) == ("ERROR", 2)
    assert result["pytest"]["integration"]["fail"] == result["regression"]["fail"] == 1
    assert result["regression"]["error"] == 0 and row["known_failure"] is False
    assert any(case_id in warning and "通信异常" in warning for warning in result["warnings"])


def test_assertion_text_does_not_confirm_transport(tmp_path: Path) -> None:
    run, metadata = _setup(tmp_path, [UNIT], [(*MERGE[:2], "FAIL")])
    path = run / "pytest-integration.xml"
    tree = ET.parse(path)
    tree.find("./testcase/failure").set("message", "[transport] msg StirlingConnectionError: simulated text")
    tree.write(path, encoding="utf-8")
    result = write_report(tmp_path, run, metadata)
    assert (result["status"], result["exit_code"]) == ("FAIL", 1)
    assert result["cases"][1]["failure_category"] == "assertion_failure"


def test_http_500_response_is_not_transport(tmp_path: Path) -> None:
    name = "test_invalid_input_rejection[NEG-004]"
    run, metadata = _setup(tmp_path, [UNIT], [("tests/integration/test_negative.py", name, "FAIL")])
    case = _case(tmp_path, run, "phase09", "NEG-004")
    _json(case / "response.json", {"status_code": 500, "media_type": "application/json", "body": "response.bin"})
    _json(case / "response.bin", {"error": "Service returned a failure"})
    _json(case / "negative-result.json", {"status_code": 500, "verdict": "FAIL", "category": "server_error"})
    _json(case / "request-error.json", {"category": "transport", "detail": "contradicts saved HTTP response"})
    result = write_report(tmp_path, run, metadata)
    assert (result["status"], result["exit_code"]) == ("FAIL", 1)
    row = result["cases"][1]
    assert row["status"] == "FAIL" and row["failure_category"] == "server_error"
    assert row["actual"]["HTTP"] == 500 and result["regression"]["fail"] == 1


@pytest.mark.parametrize(("file", "name", "phase", "case_id"), [
    ("test_merge.py", "test_merge_pdf[MERGE-001]", "phase06", "MERGE-001"),
    ("test_split.py", "test_split_pdf[SPLIT-002]", "phase07", "SPLIT-002"),
    ("test_metamorphic.py", "test_split_then_rebuild[MR-001]", "phase08", "MR-001"),
    ("test_metamorphic.py", "test_merge_associativity", "phase08", "MR-003"),
    ("test_metamorphic.py", "test_merge_reordered_parts", "phase08", "MR-004"),
    ("test_reorder.py", "test_reorder_pdf[REORDER-005]", "phase09", "REORDER-005"),
    ("test_negative.py", EXPLORE[1], "phase09", "NEG-008"),
])
def test_evidence_mapping(tmp_path: Path, file: str, name: str, phase: str, case_id: str) -> None:
    run, metadata = _setup(tmp_path, [], [(f"tests/integration/{file}", name, "PASS")])
    path = _case(tmp_path, run, phase, case_id) / "request.json"
    _json(path, {})
    result = write_report(tmp_path, run, metadata)
    row = result["cases"][0]
    assert row["case_id"] == case_id and row["phase"] == phase
    assert row["evidence"]["artifacts"][0]["path"] == path.relative_to(tmp_path).as_posix()
    written = json.loads((run / "evidence-index.json").read_text(encoding="utf-8"))
    assert written["cases"][row["node_id"]] == row["evidence"]


@pytest.mark.parametrize("status", ["PASS", "FAIL"])
def test_historical_issue_evidence_is_separate_from_current_status(tmp_path: Path, status: str) -> None:
    run, metadata = _setup(tmp_path, [UNIT], [(
        "tests/integration/test_historical_regression.py", "test_historical_merge_order[HIST-002]", status,
    )])
    case = _case(tmp_path, run, "phase11", "HIST-002")
    _json(case / "historical-case.json", {
        "case_id": "HIST-002", "issue_number": 4810, "fix_pr_number": 4813,
        "fix_commit": "a" * 40, "upstream_status": "FIX_MERGED",
    })
    _json(case / "request.json", {"query": {"fileOrder": "C.pdf\r\nA.pdf\r\nB.pdf"}})
    (case / "request-body.bin").write_bytes(b"synthetic request body")
    _json(case / "response.json", {"status_code": 200, "media_type": "application/pdf", "body": "merged.pdf"})
    (case / "merged.pdf").write_bytes(b"%PDF-1.7")
    _json(case / "expected-merged.manifest.json", {"page_count": 3})
    _json(case / "merged.oracle-result.json", {"passed": status == "PASS", "checks": {"page_order": status}})
    if status == "FAIL":
        _json(case / "failure.json", {"stage": "oracle_mismatch"})

    result = write_report(tmp_path, run, metadata)
    row = next(row for row in result["cases"] if row["case_id"] == "HIST-002")
    assert result["status"] == row["status"] == status and row["known_failure"] is False
    assert row["module"] == "历史缺陷回归"
    assert result["modules"][row["module"]][status.lower()] == 1
    assert row["failure_category"] == ("oracle_mismatch" if status == "FAIL" else None)
    issue = row["evidence"]["historical_issue"]
    assert issue["url"].endswith("/issues/4810") and issue["fix_pr_url"].endswith("/pull/4813")
    assert issue["upstream_status"] == "FIX_MERGED"
    written = json.loads((run / "evidence-index.json").read_text(encoding="utf-8"))
    assert written["cases"][row["node_id"]] == row["evidence"]
    assert all(item["path"].startswith(written["phase_directories"]["phase11"] + "/HIST-002/")
               for item in row["evidence"]["artifacts"])
    assert any(item["label"] == "request-body.bin" and item["kind"] == "实际请求"
               for item in row["evidence"]["artifacts"])
    html = (run / "report.html").read_text(encoding="utf-8")
    assert "上游 Issue #4810" in html and "修复 PR #4813 已合并" in html


def test_old_run_is_not_accepted_by_index(tmp_path: Path) -> None:
    run, metadata = _setup(tmp_path, [], [MERGE])
    old_name = "phase06-20261210-100000-123456"
    _json(tmp_path / "runs" / old_name / "cases/MERGE-001/request.json", {})
    metadata["phase_runs"]["phase06"] = old_name
    result = write_report(tmp_path, run, metadata)
    assert not result["cases"][0]["evidence"]["artifacts"]
    assert "未登记" in " ".join(result["warnings"])
    assert old_name not in (run / "report.html").read_text(encoding="utf-8")


def test_missing_body_is_visible(tmp_path: Path) -> None:
    run, metadata = _setup(tmp_path, [], [MERGE])
    _json(_case(tmp_path, run, "phase06", "MERGE-001") / "response.json", {"body": "missing.pdf"})
    result = write_report(tmp_path, run, metadata)
    assert any("missing.pdf" in warning for warning in result["warnings"])
    assert 'href="missing.pdf"' not in (run / "report.html").read_text(encoding="utf-8")


def test_nested_response_resolves_from_metamorphic_case(tmp_path: Path) -> None:
    run, metadata = _setup(
        tmp_path, [], [("tests/integration/test_metamorphic.py", "test_merge_associativity", "PASS")]
    )
    case = _case(tmp_path, run, "phase08", "MR-003")
    _json(case / "left/ab/response.json", {"body": "left/ab/AB.pdf", "body_bytes": 8})
    (case / "left/ab/AB.pdf").write_bytes(b"%PDF-1.7")
    result = write_report(tmp_path, run, metadata)
    artifacts = result["cases"][0]["evidence"]["artifacts"]
    assert any(item["label"] == "left/ab/AB.pdf" for item in artifacts)
    assert not any("响应正文" in warning for warning in result["warnings"])


def test_damaged_output_is_flagged_without_losing_result(tmp_path: Path) -> None:
    run, metadata = _setup(tmp_path, [], [MERGE])
    case = _case(tmp_path, run, "phase06", "MERGE-001")
    _json(case / "response.json", {"body": "merged.pdf", "body_bytes": 15})
    (case / "merged.pdf").write_bytes(b"truncated")
    result = write_report(tmp_path, run, metadata)
    assert any("PDF 文件头" in warning for warning in result["warnings"])
    assert any("字节数" in warning for warning in result["warnings"])
    assert result["cases"][0]["status"] == "PASS"


def test_damaged_xml_and_json_are_reported(tmp_path: Path) -> None:
    run, metadata = _setup(tmp_path, [], [MERGE])
    (run / "pytest-unit.xml").write_text("<testsuite>", encoding="utf-8")
    path = _case(tmp_path, run, "phase06", "MERGE-001") / "response.json"
    path.parent.mkdir(parents=True)
    path.write_text("{", encoding="utf-8")
    result = write_report(tmp_path, run, metadata)
    assert result["exit_code"] == 2
    assert any("pytest-unit.xml" in warning for warning in result["warnings"])
    assert any("response.json" in warning for warning in result["warnings"])


@pytest.mark.parametrize("reference", ["../private.pdf", r"C:\private.pdf", "javascript:alert(1)", "file:///secret.pdf"])
def test_unsafe_body_reference_is_not_linked(tmp_path: Path, reference: str) -> None:
    run, metadata = _setup(tmp_path, [], [MERGE])
    _json(_case(tmp_path, run, "phase06", "MERGE-001") / "response.json", {"body": reference})
    result = write_report(tmp_path, run, metadata)
    assert any("不安全" in warning for warning in result["warnings"])
    assert not any(reference == item["href"] for item in result["cases"][0]["evidence"]["artifacts"])


class _Attributes(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.urls: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.urls.extend(value for key, value in attrs if key in ("href", "src") and value is not None)


def test_report_escapes_text_and_links_local_unicode_files(tmp_path: Path) -> None:
    run, metadata = _setup(tmp_path, [("tests/unit/test_generator.py", 'test_<img src="x">', "FAIL")], [MERGE])
    case = _case(tmp_path, run, "phase06", "MERGE-001")
    _json(case / "response.json", {"body": "中文 证据.pdf"})
    pdf = case / "中文 证据.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    result = write_report(tmp_path, run, metadata)
    html = (run / "report.html").read_text(encoding="utf-8")
    parser = _Attributes()
    parser.feed(html)
    assert all(not urlsplit(url).scheme and not url.startswith("//") for url in parser.urls)
    assert any("%20" in url and (run / unquote(url)).resolve() == pdf for url in parser.urls)
    assert '<img src="x">' not in html and '<script>alert("样本")</script>' not in html
    assert "&lt;img src=&quot;x&quot;&gt;" in html and "&lt;script&gt;" in html
    assert json.loads((run / "summary.json").read_text(encoding="utf-8")) == result
    assert '<strong id="regression-total">2</strong>' in html
