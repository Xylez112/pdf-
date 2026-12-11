"""将测试结果与本轮生成的本机证据关联。"""

import json
import os
import re
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote
from zipfile import is_zipfile

PHASES = ("phase06", "phase07", "phase08", "phase09", "phase11")
_RUN_NAME = re.compile(r"phase10-(\d{8}-\d{6}-\d{6})")
_CASE_ID = re.compile(r"(?:MERGE|SPLIT|MR|ROT|REORDER|NEG|HIST)-\d{3}")
_REQUEST = "请求"
_RESPONSE = "响应"
_EXPECTED = "独立预期"
_ORACLE = "Oracle"
_ROTATION = "旋转角度"
_RELATION = "蜕变关系"
_OUTPUT = "输出文件"
_BODY = "原始响应正文"
_UPSTREAM = "https://github.com/Stirling-Tools/Stirling-PDF"
_MERGE_ERROR = "Job failed: java.io.IOException: JPDFium merge failed"
_TRANSPORT_TYPES = ("StirlingConnectionError", "StirlingTimeoutError")
_OBJECT_FILES = {
    "request.json", "prepared-request.json", "response.json", "negative-result.json",
    "expected-error.json", "relation-result.json", "historical-case.json",
}


def phase_run_names(run_id: str) -> dict[str, str]:
    """生成各阶段集成 fixture 使用的同批次目录名。"""
    match = _RUN_NAME.fullmatch(run_id)
    if match is None:
        raise ValueError(f"无法识别运行编号 {run_id}")
    return {phase: f"{phase}-{match[1]}" for phase in PHASES}


def direct_path(path: Path) -> bool:
    """本机证据只接受指定路径本身，排除链接及目录联接。"""
    try:
        return path.resolve() == path
    except (OSError, RuntimeError):
        return False


def report_link(file: Path, report_dir: Path) -> str:
    """对已校验的本机路径生成可随项目迁移的 URL。"""
    relative = Path(os.path.relpath(file, report_dir)).as_posix()
    return quote(relative, safe="/")


def approved_directories(
    project: Path, run_dir: Path, phase_runs: dict[str, str], warnings: list[str],
) -> dict[str, Path]:
    approved = {}
    for phase, name in phase_run_names(run_dir.name).items():
        directory = project / "runs" / name / "cases"
        if phase_runs.get(phase) != name or not direct_path(directory):
            warnings.append(f"{phase} 未登记为本轮安全证据目录")
        else:
            approved[phase] = directory
    return approved


def _role(relative: Path) -> str:
    name = relative.name.lower()
    if name == "request.json":
        return _REQUEST
    if name in ("prepared-request.json", "request-body.bin"):
        return "实际请求"
    if name == "historical-case.json":
        return "历史缺陷关联"
    if name == "response.json":
        return _RESPONSE
    if name == "relation-result.json":
        return _RELATION
    if "rotation" in name and relative.suffix == ".json":
        return _EXPECTED if "expected" in name else _ROTATION
    if "oracle-result" in name:
        return _ORACLE
    if "expected" in name or "expected" in relative.parts or name == "if-ignored.manifest.json":
        return _EXPECTED
    if relative.suffix == ".bin":
        return _BODY
    if relative.suffix in (".pdf", ".zip"):
        if (relative.parts[0] in ("inputs", "input")
                or name in ("input.pdf", "unrotated.pdf", "second.pdf", "empty.pdf", "truncated.pdf")):
            return "输入文件"
        return _OUTPUT
    return "检查记录"


def _read_json(path: Path, warnings: list[str], label: str) -> Any:
    try:
        return json.loads(path.read_bytes())
    except (OSError, UnicodeError, ValueError) as exc:
        warnings.append(f"{label} 无法读取 JSON（{exc}）")
        return None


def _object(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _historical_issue(case_id: str, value: Any) -> dict | None:
    """读取本轮用例的上游关联，限定链接指向 Stirling PDF 仓库。"""
    record = _object(value)
    issue, pr = record.get("issue_number"), record.get("fix_pr_number")
    revision = record.get("fix_commit")
    if (record.get("case_id") != case_id or type(issue) is not int or issue < 1
            or type(pr) is not int or pr < 1 or record.get("upstream_status") != "FIX_MERGED"
            or not isinstance(revision, str) or re.fullmatch(r"[0-9a-f]{40}", revision) is None):
        return None
    return {
        "number": issue, "url": f"{_UPSTREAM}/issues/{issue}",
        "fix_pr_number": pr, "fix_pr_url": f"{_UPSTREAM}/pull/{pr}",
        "fix_commit": revision, "fix_commit_url": f"{_UPSTREAM}/commit/{revision}",
        "upstream_status": record["upstream_status"],
    }


def _response_body(response: dict, directory: Path, warnings: list[str]) -> Path | None:
    """响应中声明的正文路径只能在本操作的证据目录内查找。"""
    if "body" not in response:
        return None
    raw = response["body"]
    if not isinstance(raw, str) or not raw or ":" in raw or "\x00" in raw:
        warnings.append("响应正文引用不安全")
        return None
    rel = PurePosixPath(raw.replace("\\", "/"))
    if rel.is_absolute() or ".." in rel.parts:
        warnings.append("响应正文引用不安全")
        return None
    expected = directory.joinpath(*rel.parts)
    if not direct_path(expected):
        warnings.append("响应正文引用不安全")
        return None
    if not expected.is_file():
        warnings.append(f"响应正文未生成或缺失（{rel.as_posix()}）")
        return None
    byte_count = response.get("body_bytes")
    if type(byte_count) is int and expected.stat().st_size != byte_count:
        warnings.append(f"响应正文字节数与元数据不符（{rel.as_posix()}）")
        return None
    return expected


def _check_output_file(path: Path, label: str, warnings: list[str]) -> None:
    try:
        if path.suffix.lower() == ".zip" and not is_zipfile(path):
            warnings.append(f"输出 ZIP 结构不可读取（{label}）")
        if path.suffix.lower() == ".pdf":
            with path.open("rb") as file:
                if file.read(5) != b"%PDF-":
                    warnings.append(f"输出文件缺少 PDF 文件头（{label}）")
    except OSError as exc:
        warnings.append(f"输出文件不可读取（{label}，{exc}）")


def case_evidence(
    project: Path, report_dir: Path, directory: Path | None, case_id: str,
) -> tuple[dict, dict[str, Any]]:
    """只读取当前用例的文件，返回证据索引及供分析使用的已解析数据。"""
    result: dict = {"directory": None, "artifacts": [], "warnings": []}
    data: dict[str, Any] = {}
    warnings = result["warnings"]
    if directory is None or not _CASE_ID.fullmatch(case_id):
        warnings.append("本轮用例证据未登记")
        return result, data
    case_dir = directory / case_id
    if not direct_path(case_dir) or not case_dir.is_dir():
        warnings.append("本轮用例目录未生成、缺失或不可用")
        return result, data
    result["directory"] = case_dir.relative_to(project).as_posix()

    # 先检查目录归属，再遍历子目录。遇到联接或符号链接时跳过。
    files: list[Path] = []
    for parent, directories, names in case_dir.walk():
        directories[:] = [name for name in directories if direct_path(parent / name)]
        for name in names:
            item = parent / name
            if item.suffix.lower() in {".json", ".pdf", ".zip", ".bin", ".txt"}:
                if direct_path(item) and item.is_file():
                    files.append(item)
                else:
                    warnings.append(f"证据路径不安全或不可用（{item.relative_to(case_dir).as_posix()}）")
    for item in sorted(files):
        relative = item.relative_to(case_dir)
        label = relative.as_posix()
        kind = _role(relative)
        result["artifacts"].append({
            "kind": kind, "label": label, "path": item.relative_to(project).as_posix(),
            "href": report_link(item, report_dir),
        })
        if kind == _OUTPUT:
            _check_output_file(item, label, warnings)
        if item.suffix.lower() == ".json":
            data[label] = _read_json(item, warnings, label)
            if relative.name in _OBJECT_FILES and data[label] is not None and not isinstance(data[label], dict):
                warnings.append(f"{label} 需要 JSON 对象")
        if relative.name == "response.json":
            response = _object(data[label])
            # 蜕变用例的 operation 响应路径以 MR 用例根目录为基准。
            reference_dir = case_dir if case_id.startswith("MR-") else item.parent
            body = _response_body(response, reference_dir, warnings)
            if body is not None and relative.parent == Path("."):
                data["_body_file"] = body

    present = {item["kind"] for item in result["artifacts"]}
    required = {_REQUEST, _RESPONSE, _EXPECTED}
    if case_id.startswith("NEG-"):
        if "negative-result.json" not in data:
            warnings.append("异常判定记录未生成或缺失")
    else:
        required.update((_ORACLE, _OUTPUT))
    if case_id.startswith("ROT-"):
        required.add(_ROTATION)
    if case_id.startswith("MR-"):
        required.add(_RELATION)
    if case_id.startswith("HIST-"):
        history = _historical_issue(case_id, data.get("historical-case.json"))
        if history is None:
            warnings.append("历史缺陷关联记录缺失或无效")
        else:
            result["historical_issue"] = history
    warnings.extend(f"{kind}未生成或缺失" for kind in sorted(required - present))
    return result, data


def _negative_analysis(case_id: str, data: dict, warnings: list[str]) -> tuple[dict, bool]:
    expected = _object(data.get("expected-error.json"))
    result = _object(data.get("negative-result.json"))
    response = _object(data.get("response.json"))
    request = _object(data.get("request.json"))
    status = response.get("status_code")
    media = response.get("media_type")
    category = result.get("category")
    diagnostics = _object(result.get("error_fields"))
    checks = _object(result.get("checks"))
    actual = _http_details(response)
    actual["实际页号"] = result.get("actual_page_ids")

    body = data.get("_body_file")
    raw = {}
    if body is not None and media in ("application/json", "application/problem+json"):
        raw = _object(_read_json(body, warnings, body.name))
    actual["诊断"] = diagnostics or raw
    matches_record = result.get("status_code") == status and result.get("media_type") == media
    signature = False
    if case_id == "NEG-002":
        signature = (
            status == 400 and media == "application/problem+json"
            and category == "unexpected_status_or_error_format" and checks.get("diagnostic") is False
            and request.get("file_field") == "otherFile"
            and raw.get("type") == diagnostics.get("type") == "/errors/pdf-corrupted"
            and raw.get("title") == diagnostics.get("title") == "PDF File Corrupted"
            and raw.get("detail") == diagnostics.get("detail")
            and "PDF file appears to be corrupted or damaged" in str(raw.get("detail", ""))
        )
    elif case_id in ("NEG-003", "NEG-004"):
        signature = (
            status == 500 and media == "application/json" and category == "server_error"
            and raw.get("error") == diagnostics.get("error") == _MERGE_ERROR
        )
    elif case_id == "NEG-006" and status == 200 and media == "application/pdf" and body is not None:
        try:
            from docqa.rotation import check_rotation

            angle_check = check_rotation(body, [90, 90, 90])
        except ImportError as exc:
            warnings.append(f"无法读取旋转角度（{exc}）")
        else:
            actual["有效角度"] = angle_check["actual_degrees"]
            if angle_check["error"]:
                warnings.append(f"无法读取旋转角度（{angle_check['error']}）")
            signature = (
                angle_check["passed"] and category == "unexpected_success"
                and isinstance(request.get("form"), dict) and "angle" not in request["form"]
            )

    return ({
        "goal": expected.get("basis"),
        "expected": expected or None, "actual": actual, "category": category,
        "failed_checks": [name for name, checked in checks.items() if checked is False],
    }, matches_record and result.get("verdict") == "FAIL" and signature)


def _http_details(response: dict) -> dict:
    headers = _object(response.get("headers"))
    return {
        "HTTP": response.get("status_code"),
        "媒体类型": response.get("media_type") or headers.get("Content-Type"),
    }


def _transport_evidence(phase: str | None, data: dict) -> dict | None:
    """匹配各阶段捕获 Client 通信异常后写入的专用记录。"""
    failure = _object(data.get("failure.json"))
    request_error = _object(data.get("request-error.json"))
    record = None
    response_name = "response.json"
    if phase == "phase06" and failure.get("category") == "communication":
        if failure.get("error_type") in _TRANSPORT_TYPES:
            record = failure
    elif phase in ("phase07", "phase11") and failure.get("stage") == "communication":
        record = failure
    elif phase == "phase08":
        message = _object(data.get("relation-result.json")).get("failure")
        if isinstance(message, str):
            match = re.match(r"\[transport\] (\S+) (StirlingConnectionError|StirlingTimeoutError):", message)
            if match:
                response_name = f"{match[1]}/response.json"
                record = {"step": match[1], "error_type": match[2], "detail": message}
    elif phase == "phase09" and request_error.get("category") == "transport":
        record = request_error

    # 同一步收到 HTTP 响应时按响应判定。蜕变用例此前步骤的响应不影响本步。
    if type(_object(data.get(response_name)).get("status_code")) is int:
        return None
    return record


def analyze_case(row: dict, data: dict) -> None:
    """从证据提取实际判定。历史标记依赖本轮响应特征。"""
    failed = row["status"] in ("FAIL", "ERROR")
    row["known_failure"] = False
    if row["exploratory"]:
        observation = _object(data.get("negative-result.json"))
        response = _object(data.get("response.json"))
        body = data.get("_body_file")
        if (row["status"] == "PASS" and observation.get("verdict") == "OBSERVED"
                and "matches_expected" in observation and observation["matches_expected"] is None
                and isinstance(observation.get("status_code"), int)
                and observation["status_code"] == response.get("status_code")
                and observation.get("media_type") == response.get("media_type")
                and body is not None and observation.get("body") == body.name):
            row["observation"] = observation
            row["display_status"] = "OBSERVED"
        elif row["status"] == "PASS":
            row["display_status"] = "INCOMPLETE"
            row["evidence"]["warnings"].append("探索记录未生成或不可验证")
    if not failed:
        return
    if row["phase"] == "phase09" and row["case_id"].startswith("NEG-"):
        analysis, known = _negative_analysis(row["case_id"], data, row["evidence"]["warnings"])
        row["known_failure"] = row["status"] == "FAIL" and known
    else:
        expectations = {}
        inspections = {}
        failed_checks = []
        for name, value in data.items():
            if name.startswith("_") or not isinstance(value, dict):
                continue
            role = _role(Path(name))
            if role == _EXPECTED:
                expectations[name] = value
            if role == _RESPONSE:
                inspections[name] = _http_details(value)
            if role in (_ORACLE, _RELATION, _ROTATION) or name.endswith(("check.json", "failure.json")):
                inspections[name] = value
                failed_checks.extend(
                    f"{name} / {key}" for key, status in _object(value.get("checks")).items()
                    if status in ("FAIL", "ERROR") or status is False
                )
                if value.get("passed") is False and not value.get("checks"):
                    failed_checks.append(name)
        analysis = {
            "goal": None, "expected": expectations or None, "actual": inspections or None,
            "category": _object(data.get("failure.json")).get("stage"), "failed_checks": failed_checks,
        }
    row["goal"] = analysis["goal"] or row["name"]
    row["expected"] = analysis["expected"]
    row["actual"] = analysis["actual"]
    row["failed_checks"] = analysis["failed_checks"]
    transport = _transport_evidence(row["phase"], data)
    if transport is not None:
        row["failure_category"] = "transport"
        row["actual"] = {**(row["actual"] or {}), "通信异常": transport}
    else:
        request_error = _object(data.get("request-error.json"))
        categories = (request_error.get("category"), analysis["category"])
        row["failure_category"] = next(
            (category for category in categories if category and category not in ("transport", "communication")),
            "pytest_error" if row["status"] == "ERROR" else "assertion_failure",
        )
