"""从 JUnit XML 和本轮证据生成可离线打开的 DocQA 报告。"""

import json
import math
import re
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from html import escape
from pathlib import Path
from string import Template
from typing import Iterable

from docqa.report_evidence import (
    analyze_case,
    approved_directories,
    case_evidence,
    direct_path,
)

SUITES = ("unit", "integration")
_STATES = ("PASS", "FAIL", "ERROR", "SKIP")
_SEVERITY = {"PASS": 0, "SKIP": 1, "FAIL": 2, "ERROR": 3}
_MODULES = {
    "tests/unit/test_generator.py": "PDF 数据生成器",
    "tests/unit/test_oracle.py": "Quality Oracle",
    "tests/unit/test_oracle_smoke.py": "Quality Oracle",
    "tests/unit/test_client.py": "API Client",
    "tests/unit/test_split_zip.py": "ZIP 检查器",
    "tests/unit/test_rotation.py": "旋转检查器",
    "tests/unit/test_reporter.py": "报告与运行器",
    "tests/unit/test_runner.py": "报告与运行器",
    "tests/unit/test_historical_oracle.py": "Quality Oracle",
    "tests/integration/test_merge.py": "合并",
    "tests/integration/test_split.py": "拆分",
    "tests/integration/test_metamorphic.py": "蜕变测试",
    "tests/integration/test_rotate.py": "旋转",
    "tests/integration/test_reorder.py": "页面重排",
    "tests/integration/test_negative.py": "异常输入测试",
    "tests/integration/test_historical_regression.py": "历史缺陷回归",
}
_INTEGRATION = {
    "tests/integration/test_merge.py": ("phase06", "MERGE"),
    "tests/integration/test_split.py": ("phase07", "SPLIT"),
    "tests/integration/test_metamorphic.py": ("phase08", "MR"),
    "tests/integration/test_rotate.py": ("phase09", "ROT"),
    "tests/integration/test_reorder.py": ("phase09", "REORDER"),
    "tests/integration/test_negative.py": ("phase09", "NEG"),
    "tests/integration/test_historical_regression.py": ("phase11", "HIST"),
}
_EXPLORATION = ("tests/integration/test_negative.py", "test_explore_reorder_out_of_range")
_NAMED_CASES = {
    ("tests/integration/test_metamorphic.py", "test_merge_associativity"): "MR-003",
    ("tests/integration/test_metamorphic.py", "test_merge_reordered_parts"): "MR-004",
    _EXPLORATION: "NEG-008",
}
_STATUS_LABELS = {"PASS": "全部回归通过", "FAIL": "存在测试失败", "ERROR": "环境或执行异常"}
_TEMPLATE = Path(__file__).with_name("report_template.html")


@dataclass(frozen=True)
class TestResult:
    node_id: str
    file: str
    name: str
    suite: str
    status: str
    duration_seconds: float | None
    message: str
    detail: str
    occurrences: int = 1


def _test_identity(node: ET.Element, suite: str) -> tuple[str, str, str]:
    name = node.attrib["name"]
    classname = node.get("classname", "")
    file = (node.get("file") or "").replace("\\", "/").removeprefix("./")
    # xunit1 提供文件属性。对缺少 file 的输入，保留可辨认的测试模块和类名。
    if not file and re.match(r"tests\.(unit|integration)\.[^.]+", classname):
        file = "/".join(classname.split(".")[:3]) + ".py"
    dotted_file = file.removesuffix(".py").replace("/", ".")
    container = classname.removeprefix(dotted_file + ".") if classname.startswith(dotted_file + ".") else ""
    prefix = file or f"{suite}::{classname or 'UNKNOWN'}"
    parts = [prefix, *container.split(".")] if container else [prefix]
    return "::".join([*parts, name]), file, name


def _junit_cases(root: ET.Element, filename: str, errors: list[str]) -> list[ET.Element]:
    groups = list(root.iter("testsuite"))
    nodes = [node for group in groups for node in group.findall("testcase")]
    if not groups:
        errors.append(f"{filename} 缺少 testsuite")
    if len(nodes) != len(list(root.iter("testcase"))):
        errors.append(f"{filename} 存在不属于 testsuite 的 testcase 记录")

    for index, group in enumerate(groups, start=1):
        label = f"{filename} 的 testsuite #{index} ({group.get('name', '未命名')})"
        cases = group.findall(".//testcase")
        # Pytest 可为同一用例分别写入断言失败和清理异常。先核对明细，再按用例标识去重。
        counts = {"tests": len(cases)}
        for field, tag in (("failures", "failure"), ("errors", "error"), ("skipped", "skipped")):
            if field in group.attrib:
                counts[field] = sum(len(node.findall(tag)) for node in cases)
        for field, actual in counts.items():
            declared = group.get(field, "")
            try:
                declared_count = int(declared)
            except ValueError:
                declared_count = None
            if declared_count is None or declared_count < 0:
                errors.append(f"{label} 缺少有效的 {field} 数量声明")
            elif declared_count != actual:
                errors.append(f"{label} 数量不一致（声明 {field}={declared}，实际记录 {actual}）")
    return nodes


def _read_junit(path: Path, suite: str, errors: list[str]) -> list[TestResult]:
    try:
        if not direct_path(path):
            raise ValueError("XML 路径不安全")
        xml = path.read_text(encoding="utf-8-sig")
        if "<!DOCTYPE" in xml:
            raise ValueError("JUnit XML 不应包含 DTD")
        root = ET.fromstring(xml)
        if root.tag not in ("testsuite", "testsuites"):
            raise ValueError("根元素应为 testsuite 或 testsuites")
    except (OSError, UnicodeError, ValueError, ET.ParseError) as exc:
        errors.append(f"{path.name} 缺失或不可解析（{exc}）")
        return []

    rows = []
    for ordinal, node in enumerate(_junit_cases(root, path.name, errors), start=1):
        if not node.get("name", "").strip():
            errors.append(f"{path.name} 第 {ordinal} 条 testcase 缺少有效的 name")
            continue
        node_id, file, name = _test_identity(node, suite)
        status, message, detail = "PASS", "", ""
        for tag, state in (("error", "ERROR"), ("failure", "FAIL"), ("skipped", "SKIP")):
            outcome = node.find(tag)
            if outcome is not None:
                status, message, detail = state, outcome.get("message", ""), outcome.text or ""
                break
        try:
            value = float(node.get("time", "nan"))
        except ValueError:
            value = math.nan
        seconds = value if math.isfinite(value) and value >= 0 else None
        rows.append(TestResult(node_id, file, name, suite, status, seconds, message, detail))
    return rows


def _unique_results(rows: list[TestResult], warnings: list[str]) -> list[TestResult]:
    unique: dict[str, TestResult] = {}
    for row in rows:
        if row.node_id not in unique:
            unique[row.node_id] = row
            continue
        previous = unique[row.node_id]
        if previous.occurrences == 1:
            warnings.append(f"重复测试标识 {row.node_id}，正式统计保留最严重状态")
        winner = max((previous, row), key=lambda case: _SEVERITY[case.status])
        durations = [entry.duration_seconds for entry in (previous, row) if entry.duration_seconds is not None]
        unique[row.node_id] = replace(
            winner, duration_seconds=round(sum(durations), 6) if durations else None,
            occurrences=previous.occurrences + 1,
        )
    return list(unique.values())


def _totals(statuses: Iterable[str]) -> dict:
    counts = Counter(statuses)
    total = counts.total()
    return {
        "total": total, **{state.lower(): counts[state] for state in _STATES},
        "pass_rate": round(counts["PASS"] / total * 100, 2) if total else None,
    }


def _case_row(test: TestResult, project: Path, run_dir: Path, directories: dict[str, Path]) -> dict:
    phase, prefix = _INTEGRATION.get(test.file, (None, None))
    case_id = _NAMED_CASES.get((test.file, test.name))
    if phase is not None and case_id is None:
        match = re.search(rf"\[({prefix}-\d{{3}})\]$", test.name)
        case_id = match[1] if match else None
    evidence, data = {"directory": None, "artifacts": [], "warnings": []}, {}
    if phase is not None:
        if case_id is not None:
            evidence, data = case_evidence(project, run_dir, directories.get(phase), case_id)
        else:
            evidence["warnings"].append("未找到本轮用例的证据映射")
    row = {
        **asdict(test), "case_id": case_id or test.name, "phase": phase,
        "module": _MODULES.get(test.file, "其他"), "display_status": test.status,
        "exploratory": (test.file, test.name) == _EXPLORATION,
        "evidence": evidence, "failure_category": None,
    }
    analyze_case(row, data)
    return row


def _execution_status(raw: dict, metadata: dict, cases: list[dict], errors: list[str]) -> tuple[str, int]:
    for suite in SUITES:
        code = metadata.get("commands", {}).get(suite, {}).get("exit_code")
        faults = raw[suite]["fail"] + raw[suite]["error"]
        if code not in (0, 1):
            errors.append(f"Pytest {suite} 缺少有效退出码或执行中止")
        elif (code == 1) != bool(faults):
            errors.append(f"Pytest {suite} 退出码与 JUnit XML 的失败或错误不一致")
    for case in cases:
        if case["failure_category"] == "transport":
            errors.append(f'{case["case_id"]} 本轮证据确认通信异常（transport）')
        if case["display_status"] == "INCOMPLETE":
            errors.append(f'{case["case_id"]} 探索证据不足，无法确认观察结果')
    if errors or raw["total"]["error"] or raw["total"]["skip"]:
        return "ERROR", 2
    return ("FAIL", 1) if raw["total"]["fail"] else ("PASS", 0)


def _safe(value: object) -> str:
    return escape("UNKNOWN" if value is None or value == "" else str(value), quote=True)


def _table_cells(*values: object) -> str:
    return "".join(f"<td>{_safe(value)}</td>" for value in values)


def _percent(value: float | None) -> str:
    return f"{value:.2f}%" if value is not None else "—"


def _display_time(value: str | None) -> str | None:
    if not value:
        return value
    try:
        return datetime.fromisoformat(value).isoformat(sep=" ", timespec="seconds")
    except ValueError:
        return value


def _stats_row(name: str, stats: dict, exploration: int | None = None) -> str:
    fields = [stats[key] for key in ("total", "pass", "fail", "error", "skip")]
    tail = [_percent(stats["pass_rate"])] if exploration is None else [exploration, _percent(stats["pass_rate"])]
    return f'<tr><th scope="row">{_safe(name)}</th>{_table_cells(*fields, *tail)}</tr>'


def _links(evidence: dict) -> str:
    artifacts = evidence["artifacts"]
    warnings = evidence["warnings"]
    if not artifacts and not warnings:
        return '<span class="muted">—</span>'
    items = "".join(
        f'<li><span>{_safe(item["kind"])}</span><a href="{_safe(item["href"])}">{_safe(item["label"])}</a></li>'
        for item in artifacts
    )
    hints = "".join(f'<li class="warning">{_safe(text)}</li>' for text in warnings)
    label = f"{len(artifacts)} 份证据" if artifacts else "证据未生成或缺失"
    return f'<details class="evidence"><summary>{label}</summary><ul>{items}{hints}</ul></details>'


def _badge(state: str) -> str:
    return f'<span class="badge state-{_safe(state.lower())}">{_safe(state)}</span>'


def _test_row(row: dict) -> str:
    status = row["display_status"]
    known = '<small class="known">阶段 09 已知失败</small>' if row["known_failure"] else ""
    historical = row["evidence"].get("historical_issue")
    issue = ""
    if historical is not None:
        issue = (f'<small class="node-id">上游 Issue #{_safe(historical["number"])}'
                 f' · 修复 PR #{_safe(historical["fix_pr_number"])} 已合并</small>')
    seconds = row["duration_seconds"]
    duration = f"{seconds:.3f} s" if seconds is not None else "—"
    return (
        f'<tr class="case-row" data-status="{_safe(status)}">'
        f'<th scope="row"><code>{_safe(row["case_id"])}</code>'
        f'<small class="node-id">{_safe(row["node_id"])}</small>{issue}</th>'
        f'<td>{_safe(row["module"])}</td><td>{_badge(status)}{known}</td>'
        f'<td>{duration}</td><td>{_links(row["evidence"])}</td></tr>'
    )


def _json_text(value: object) -> str:
    return _safe(json.dumps(value, ensure_ascii=False, indent=2)) if value is not None else "未生成或缺失"


def _failure_card(row: dict) -> str:
    known = " · 阶段 09 已知失败" if row["known_failure"] else ""
    checks = "、".join(row["failed_checks"]) or "见 Pytest 原始信息"
    return (
        f'<article class="failure-card"><div class="failure-title">'
        f'<h3><code>{_safe(row["case_id"])}</code></h3>{_badge(row["status"])}</div>'
        f'<p class="category">{_safe(row["failure_category"])}{known}</p>'
        f'<p class="goal">{_safe(row["goal"])}</p><dl><dt>失败检查</dt><dd>{_safe(checks)}</dd></dl>'
        f'<div class="compare"><div><h4>独立预期</h4><pre>{_json_text(row["expected"])}</pre></div>'
        f'<div><h4>实际结果</h4><pre>{_json_text(row["actual"])}</pre></div></div>'
        f'<details class="trace"><summary>Pytest 原始信息</summary><pre>{_safe(row["message"])}\n'
        f'{_safe(row["detail"])}</pre></details>{_links(row["evidence"])}</article>'
    )


def _exploration_card(row: dict) -> str:
    observation = row.get("observation")
    if observation:
        outcome = (
            f'<p>HTTP {_safe(observation.get("status_code"))}　{_safe(observation.get("category"))}</p>'
            f'<p>实际页号 {_safe(observation.get("actual_page_ids"))}</p>'
        )
    else:
        outcome = f'<p>{_safe(row["message"] or "尚无可确认的观察结果")}</p>'
    return (
        f'<article class="observation"><h3><code>{_safe(row["case_id"])}</code> {_badge(row["display_status"])}</h3>'
        f'{outcome}{_links(row["evidence"])}</article>'
    )


def _render(result: dict, run_dir: Path) -> str:
    run = result["run"]
    status = result["status"]
    totals = result["regression"]
    facts = (
        ("运行编号", run.get("run_id")), ("Git 提交", run.get("git_sha")),
        ("开始时间", _display_time(run.get("started_at"))), ("结束时间", _display_time(run.get("finished_at"))),
        ("执行耗时（秒）", run.get("duration_seconds")),
        ("被测软件", f'{run.get("service") or "UNKNOWN"} {run.get("service_version") or "UNKNOWN"}'),
        ("Python", run.get("python_version")), ("Pytest", run.get("pytest_version")),
        ("运行环境", run.get("platform")), ("退出码", result["exit_code"]),
    )
    facts_html = "".join(f"<div><dt>{key}</dt><dd>{_safe(value)}</dd></div>" for key, value in facts)
    files = ("summary.json", "evidence-index.json", "pytest-unit.txt", "pytest-unit.xml",
             "pytest-integration.txt", "pytest-integration.xml")
    report_files = "".join(
        f'<a href="{name}">{name}</a>' for name in files
        if direct_path(run_dir / name) and (run_dir / name).is_file()
    )
    segments = "".join(
        f'<span class="bar-{state}" style="flex-grow:{totals[state]}"></span>'
        for state in ("pass", "fail", "error", "skip") if totals[state]
    )
    rows = result["cases"]
    failures = "".join(_failure_card(row) for row in rows if row["status"] in ("FAIL", "ERROR"))
    observations = "".join(_exploration_card(row) for row in rows if row["exploratory"])
    warnings = "".join(f"<li>{_safe(message)}</li>" for message in result["warnings"])
    warning_details = ""
    if warnings:
        expanded = " open" if status == "ERROR" else ""
        warning_details = (
            f'<details class="warnings"{expanded}><summary>证据与执行提示（{len(result["warnings"])}）</summary>'
            f'<ul>{warnings}</ul></details>'
        )
    return Template(_TEMPLATE.read_text(encoding="utf-8")).substitute(
        project=_safe(run.get("project") or "DocQA"), status=_badge(status), overall=_STATUS_LABELS[status],
        facts=facts_html, report_files=report_files, segments=segments,
        reg_total=totals["total"], reg_pass=totals["pass"], reg_fail=totals["fail"],
        reg_error=totals["error"], pass_rate=_percent(totals["pass_rate"]),
        explore_total=result["exploration"]["total"],
        raw_rows="".join(_stats_row(suite, result["pytest"][suite]) for suite in (*SUITES, "total")),
        modules="".join(_stats_row(name, stats, stats["exploratory"]) for name, stats in result["modules"].items()),
        cases="".join(_test_row(row) for row in rows), case_count=len(rows),
        failures=failures or '<p class="empty">本轮没有失败或错误记录。</p>',
        observations=observations or '<p class="empty">本轮没有探索用例记录。</p>',
        warnings=warning_details,
    )


def _write_json(path: Path, content: dict) -> None:
    with path.open("x", encoding="utf-8") as file:
        json.dump(content, file, ensure_ascii=False, indent=2)
        file.write("\n")


def write_report(project: Path, run_dir: Path, metadata: dict) -> dict:
    """读本轮 XML，分别保存证据索引、完整统计和 HTML。"""
    project = project.resolve()
    run_dir = run_dir.absolute()
    if run_dir.parent != project / "runs" or not direct_path(run_dir):
        raise ValueError("运行目录必须位于项目 runs 下")
    errors = list(metadata.get("execution_errors", []))
    warnings: list[str] = []
    junit_errors: list[str] = []
    by_suite = {suite: _read_junit(run_dir / f"pytest-{suite}.xml", suite, junit_errors) for suite in SUITES}
    for suite, rows in by_suite.items():
        if not rows:
            junit_errors.append(f"Pytest {suite} 必需测试集没有有效的 testcase 记录")
    if junit_errors:
        errors.extend(["JUnit 统计范围不完整，报告保留已成功读取的记录。", *junit_errors])
    parsed = [row for suite in SUITES for row in by_suite[suite]]
    raw = {suite: _totals(row.status for row in rows) for suite, rows in by_suite.items()}
    raw["total"] = _totals(row.status for row in parsed)
    directories = approved_directories(project, run_dir, metadata.get("phase_runs", {}), warnings)
    cases = [_case_row(test, project, run_dir, directories) for test in _unique_results(parsed, warnings)]
    status, exit_code = _execution_status(raw, metadata, cases, errors)
    regression = [case["status"] for case in cases if not case["exploratory"]]
    exploratory = [case for case in cases if case["exploratory"]]
    modules = {}
    for module in dict.fromkeys([*_MODULES.values(), *(case["module"] for case in cases)]):
        members = [case for case in cases if case["module"] == module]
        modules[module] = {
            **_totals(case["status"] for case in members if not case["exploratory"]),
            "exploratory": sum(case["exploratory"] for case in members),
        }
    for case in cases:
        warnings.extend(f'{case["case_id"]} {warning}' for warning in case["evidence"]["warnings"])
    index = {
        "run_id": run_dir.name,
        "phase_directories": {phase: directory.relative_to(project).as_posix() for phase, directory in directories.items()},
        "cases": {case["node_id"]: case["evidence"] for case in cases if case["phase"]},
    }
    result = {
        "run": metadata, "status": status, "exit_code": exit_code, "pytest": raw,
        "regression": _totals(regression), "modules": modules, "cases": cases,
        "exploration": {
            **_totals(case["status"] for case in exploratory),
            "observed": sum(case["display_status"] == "OBSERVED" for case in exploratory),
        },
        "warnings": [*errors, *warnings],
    }
    _write_json(run_dir / "evidence-index.json", index)
    _write_json(run_dir / "summary.json", result)
    html = _render(result, run_dir)
    with (run_dir / "report.html").open("x", encoding="utf-8") as file:
        file.write(html)
    return result
