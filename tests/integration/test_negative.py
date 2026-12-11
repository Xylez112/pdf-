"""验证真实服务的拒绝行为，另记录尚无确定契约的越界页码。"""

from dataclasses import dataclass
from pathlib import Path

import pytest
from pypdf import PdfReader
from pypdf.errors import ParseError, PdfReadError
from requests import Response
from requests.exceptions import JSONDecodeError

from docqa.client import StirlingPdfClient
from docqa.rotation import read_page_rotations
from phase09_evidence import (
    make_input,
    media_type,
    post_and_record,
    record_oracle,
    require_oracle_pass,
    write_json,
    write_manifest,
)

_MERGE = "/api/v1/general/merge-pdfs"
_SPLIT = "/api/v1/general/split-pages"
_ROTATE = "/api/v1/general/rotate-pdf"
_REORDER = "/api/v1/general/rearrange-pages"
_MERGE_FORM = {"sortType": "orderProvided", "removeCertSign": "true", "generateToc": "false"}
_ERROR_MEDIA = ("application/json", "application/problem+json")
_DIAGNOSTIC_FIELDS = ("detail", "message", "error", "errors", "title")


@dataclass(frozen=True)
class _Rejection:
    endpoint: str
    form: dict[str, str]
    category: str
    basis: str
    diagnostic_groups: tuple[tuple[str, ...], ...]
    diagnostic_fields: tuple[str, ...] = _DIAGNOSTIC_FIELDS


# 每组至少命中一个诊断词，所有组都要命中。预期固定于首个 HTTP 请求之前。
_REJECTIONS = {
    "NEG-001": _Rejection(
        _MERGE, {**_MERGE_FORM, "removeCertSign": "turse"}, "contract",
        "removeCertSign 为布尔值，阶段 01 实测 400 和包含非法布尔值的 detail",
        (("boolean",), ("turse",)), ("detail",),
    ),
    "NEG-002": _Rejection(
        _MERGE, _MERGE_FORM, "contract",
        "合并请求的 fileInput 为必填，缺少输入属于无效请求参数",
        (
            ("fileinput", "file input", "input file", "no files", "files to merge"),
            ("missing", "required", "not present", "no input", "null", "empty", "at least", "no files", "select"),
        ),
    ),
    "NEG-003": _Rejection(
        _MERGE, _MERGE_FORM, "robustness",
        "空文件无法构成 PDF，根据本机 400 描述要求可诊断的客户端拒绝",
        (("empty", "0 bytes", "zero bytes", "no pages", "invalid pdf", "pdf header", "pdf format"),),
    ),
    "NEG-004": _Rejection(
        _MERGE, _MERGE_FORM, "robustness",
        "严格解析失败的输入属于无效 PDF，根据本机 400 描述要求可诊断的客户端拒绝",
        (("invalid pdf", "corrupt", "truncat", "damaged", "parse", "pdf header", "eof", "pdf structure", "pdf format"),),
    ),
    "NEG-005": _Rejection(
        _ROTATE, {"angle": "45"}, "contract",
        "本机角度枚举仅包含 0、90、180、270，45 不在允许值中",
        (("angle", "rotation"), ("invalid", "unsupported", "multiple of 90", "45", "must be one")),
    ),
    "NEG-006": _Rejection(
        _ROTATE, {}, "contract",
        "本机 schema 将 angle 列为必填且无默认值",
        (("angle",), ("missing", "required", "not present", "must not be null")),
    ),
    "NEG-007": _Rejection(
        _SPLIT, {"pageNumbers": "not_a_page"}, "contract",
        "not_a_page 不符合本机声明的页码、范围、all 或数值函数语法",
        (
            ("pagenumbers", "page number", "page expression", "page range", "not_a_page", "no pages", "no valid page"),
            ("invalid", "not valid", "format", "syntax", "parse", "not_a_page", "no pages", "no valid page"),
        ),
    ),
}


def _valid_input(case_dir: Path, name: str, ids: tuple[str, ...]) -> Path:
    pdf, manifest = make_input(case_dir, name, ids)
    require_oracle_pass(pdf, record_oracle(pdf, manifest))
    return pdf


def _inputs(case_dir: Path, case_id: str) -> list[Path]:
    valid = _valid_input(case_dir, "input", ("A001", "A002", "A003"))
    if case_id in ("NEG-001", "NEG-002"):
        return [valid, _valid_input(case_dir, "second", ("B001", "B002"))]
    if case_id == "NEG-003":
        empty = case_dir / "empty.pdf"
        empty.write_bytes(b"")
        write_json(case_dir / "invalid-input-check.json", {"file": empty.name, "bytes": empty.stat().st_size})
        return [valid, empty]
    if case_id == "NEG-004":
        broken = case_dir / "truncated.pdf"
        broken.write_bytes(b"%PDF-1.4\n")
        try:
            len(PdfReader(broken, strict=True).pages)
        except (PdfReadError, ParseError) as exc:
            write_json(case_dir / "invalid-input-check.json", {
                "file": broken.name, "bytes": broken.stat().st_size,
                "parseable": False, "detail": f"{type(exc).__name__}: {exc}",
            })
        else:
            pytest.fail("损坏样本未能在 pypdf 严格模式下复现解析失败", pytrace=False)
        return [valid, broken]
    return [valid]


def _error_fields(response: Response) -> dict | None:
    if media_type(response) not in _ERROR_MEDIA:
        return None
    try:
        payload = response.json()
    except JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    return {
        name: payload[name]
        for name in ("status", "type", "title", "detail", "message", "error", "errors", "path", "instance")
        if name in payload
    }


def _record_unexpected_rotation(case_dir: Path, response: Response, body: Path) -> None:
    observation: dict = {"actual_degrees": None, "quarter_turns": None}
    if not response.content.startswith(b"%PDF-"):
        observation["error"] = "响应缺少 PDF 文件头"
    else:
        try:
            angles = read_page_rotations(body)
        except (OSError, PdfReadError, ParseError, ValueError) as exc:
            observation["error"] = f"{type(exc).__name__}: {exc}"
        else:
            observation["actual_degrees"] = angles
            observation["quarter_turns"] = [angle % 90 == 0 for angle in angles]
            record_oracle(body, case_dir / "input.manifest.json")
    write_json(case_dir / "rotation-observation.json", observation)


@pytest.mark.parametrize("case_id", tuple(_REJECTIONS))
def test_invalid_input_rejection(
    case_id: str, phase09_evidence_dir: Path, stirling_client: StirlingPdfClient, stirling_url: str,
) -> None:
    case_dir = phase09_evidence_dir / case_id
    case_dir.mkdir()
    expectation = _REJECTIONS[case_id]
    write_json(case_dir / "expected-error.json", {
        "case_id": case_id, "category": expectation.category, "basis": expectation.basis,
        "status_code": 400, "media_types": _ERROR_MEDIA,
        "diagnostic_fields": expectation.diagnostic_fields, "diagnostic_groups": expectation.diagnostic_groups,
    })

    files = _inputs(case_dir, case_id)
    # 用其他字段名上传正常 PDF，让服务端收到合法 multipart 并发现必填字段缺失。
    file_field = "otherFile" if case_id == "NEG-002" else "fileInput"
    response, body = post_and_record(
        case_dir, stirling_client, stirling_url, expectation.endpoint,
        files, expectation.form, file_field=file_field,
    )
    fields = _error_fields(response)
    diagnostic = " ".join(
        str(fields[name]) for name in expectation.diagnostic_fields if fields is not None and name in fields
    ).casefold()
    checks = {
        "status": response.status_code == 400,
        "media_type": media_type(response) in _ERROR_MEDIA,
        "error_object": bool(fields)
        and ("status" not in fields or fields["status"] == response.status_code),
        "diagnostic": all(any(word in diagnostic for word in group) for group in expectation.diagnostic_groups),
    }
    passed = all(checks.values())
    if passed:
        outcome = "invalid_input_rejected"
    elif 500 <= response.status_code < 600:
        outcome = "server_error"
    elif 200 <= response.status_code < 300:
        outcome = "unexpected_success"
    else:
        outcome = "unexpected_status_or_error_format"
    write_json(case_dir / "negative-result.json", {
        "case_id": case_id, "expectation_category": expectation.category,
        "status_code": response.status_code, "media_type": media_type(response),
        "error_fields": fields, "body": body.name, "checks": checks,
        "category": outcome, "matches_expected": passed,
        "verdict": "PASS" if passed else "FAIL",
    })
    if case_id == "NEG-005" and response.status_code == 200:
        _record_unexpected_rotation(case_dir, response, body)
    assert passed, f"{case_id} 收到 HTTP {response.status_code}，判定 {outcome}，见 {case_dir / 'negative-result.json'}"


def test_explore_reorder_out_of_range(
    phase09_evidence_dir: Path, stirling_client: StirlingPdfClient, stirling_url: str,
) -> None:
    case_dir = phase09_evidence_dir / "NEG-008"
    case_dir.mkdir()
    pdf = _valid_input(case_dir, "input", ("A001", "A002", "A003", "A004", "A005"))
    ignored_manifest = write_manifest(case_dir / "if-ignored.manifest.json", "NEG-008-ignored", ("A001",))
    write_json(case_dir / "expected-error.json", {
        "case_id": "NEG-008", "category": "exploratory",
        "basis": "本机契约未定义第 6 页越界时拒绝、忽略或其他处理",
        "expected_status": None,
        "ignored_page_hypothesis": ignored_manifest.name,
    })
    response, body = post_and_record(
        case_dir, stirling_client, stirling_url, _REORDER, [pdf],
        {"customMode": "CUSTOM", "pageNumbers": "1,6"},
    )
    observed_ids = None
    if response.status_code == 200 and response.content.startswith(b"%PDF-"):
        result = record_oracle(body, ignored_manifest)
        observed_ids = result["actual_page_ids"]
        observation = "ignored_out_of_range_page" if result["passed"] else "other_pdf_output"
    elif 400 <= response.status_code < 500:
        observation = "client_error_response"
    elif 500 <= response.status_code < 600:
        observation = "server_error"
    else:
        observation = "other_response"
    write_json(case_dir / "negative-result.json", {
        "case_id": "NEG-008", "expectation_category": "exploratory",
        "status_code": response.status_code, "media_type": media_type(response),
        "error_fields": _error_fields(response), "body": body.name, "actual_page_ids": observed_ids,
        "category": observation, "matches_expected": None, "verdict": "OBSERVED",
    })
    if observation == "server_error":
        pytest.fail(f"越界探索收到服务端错误，见 {case_dir / 'negative-result.json'}", pytrace=False)
