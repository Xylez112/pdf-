"""通过本机 Stirling PDF 执行合并并用预先定义的 Manifest 校验结果。"""

import json
from pathlib import Path

import pytest
import requests

from docqa.client import (
    StirlingConnectionError,
    StirlingHttpError,
    StirlingPdfClient,
    StirlingTimeoutError,
)
from docqa.generator import generate_pdf
from docqa.oracle import validate_pdf

_MERGE_ENDPOINT = "/api/v1/general/merge-pdfs"
_FILE_FIELD = "fileInput"
_DOCUMENTS = {
    "A.pdf": ("DOC_A", (("A001", "A001-CONTENT"), ("A002", "A002-CONTENT"))),
    "B.pdf": ("DOC_B", (("B001", "B001-CONTENT"), ("B002", "B002-CONTENT"))),
    "C.pdf": ("DOC_C", (
        ("C001", "C001-CONTENT"), ("C002", "C002-CONTENT"),
        ("C003", "C003-CONTENT"), ("C004", "C004-CONTENT"),
    )),
    "S.pdf": ("DOC_S", (("S001", "S001-CONTENT"),)),
    "中文样本.pdf": ("DOC_ZH", (("ZH001", "ZH001-CONTENT"), ("ZH002", "ZH002-CONTENT"))),
}
_CASES = {
    "MERGE-001": (("A.pdf", "B.pdf"), "orderProvided"),
    "MERGE-002": (("B.pdf", "A.pdf"), "orderProvided"),
    "MERGE-003": (("A.pdf", "B.pdf", "C.pdf"), "orderProvided"),
    "MERGE-004": (("S.pdf", "A.pdf"), "orderProvided"),
    "MERGE-005": (("中文样本.pdf", "B.pdf"), "orderProvided"),
    "MERGE-006": (("B.pdf", "A.pdf"), "byFileName"),
}
_PASS_CHECKS = {
    "file_validity": "PASS",
    "page_count": "PASS",
    "page_identity": "PASS",
    "page_order": "PASS",
    "content": "PASS",
}


def _write_json(path: Path, data: object) -> None:
    """以 UTF-8 写入一项可复查的证据。"""
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _save_response(case_dir: Path, response: requests.Response) -> Path:
    """保留响应正文和用于诊断的 HTTP 元数据。"""
    # 只保留文件相关响应头，避免把 Cookie、认证或重定向信息写入证据。
    headers = {
        name: response.headers[name]
        for name in ("Content-Type", "Content-Length", "Content-Disposition", "Content-Encoding")
        if name in response.headers
    }
    prepared_request = response.request
    _write_json(case_dir / "response.json", {
        "status_code": response.status_code,
        "url": response.url,
        "headers": headers,
        "request_content_type": (
            prepared_request.headers.get("Content-Type") if prepared_request is not None else None
        ),
        "body_bytes": len(response.content),
    })
    body_path = case_dir / "response.bin"
    body_path.write_bytes(response.content)
    return body_path


@pytest.mark.parametrize("case_id", tuple(_CASES))
def test_merge_pdf(
    case_id: str, merge_evidence_dir: Path, stirling_client: StirlingPdfClient, stirling_url: str
) -> None:
    """生成并核对输入，调用合并接口，再检查实际 PDF 的五项质量指标。"""
    case_dir = merge_evidence_dir / case_id
    case_dir.mkdir()
    upload_order, sort_type = _CASES[case_id]
    input_files: list[Path] = []
    for file_name in upload_order:
        document_id, pages = _DOCUMENTS[file_name]
        pdf_path, input_manifest = generate_pdf(case_dir / "inputs" / file_name, document_id, pages)
        input_result = validate_pdf(pdf_path, input_manifest)
        _write_json(pdf_path.with_suffix(".oracle-result.json"), input_result)
        assert input_result["passed"] is True, (
            f"{case_id} 输入数据 {file_name} 校验失败：{input_result['errors']}；证据 {case_dir}"
        )
        input_files.append(pdf_path)

    # 预期取自固定页面配置和本次排序规则，在发送请求之前保存。
    expected_order = sorted(upload_order) if sort_type == "byFileName" else upload_order
    expected_pages = [
        {"page_id": page_id, "expected_text": f"DOCQA_BODY:{body}"}
        for file_name in expected_order
        for page_id, body in _DOCUMENTS[file_name][1]
    ]
    assert len({page["page_id"] for page in expected_pages}) == len(expected_pages), (
        f"{case_id} 的测试配置含重复页面 ID"
    )
    expected_manifest = case_dir / "expected.manifest.json"
    _write_json(expected_manifest, {
        "schema_version": 1,
        "document_id": case_id,
        "page_count": len(expected_pages),
        "pages": expected_pages,
    })
    form = {"sortType": sort_type, "removeCertSign": "true", "generateToc": "false"}
    _write_json(case_dir / "request.json", {
        "method": "POST",
        "url": stirling_url + _MERGE_ENDPOINT,
        "content_type": "multipart/form-data",
        "file_field": _FILE_FIELD,
        "upload_order": upload_order,
        "form": form,
    })

    try:
        response = stirling_client.post_files(_MERGE_ENDPOINT, input_files, _FILE_FIELD, data=form)
    except StirlingHttpError as exc:
        cause = exc.__cause__
        if isinstance(cause, requests.HTTPError) and cause.response is not None:
            _save_response(case_dir, cause.response)
        _write_json(case_dir / "failure.json", {"category": "http_response", "status": exc.status_code})
        pytest.fail(f"{case_id} 预期 HTTP 200，实际 HTTP {exc.status_code}；证据 {case_dir}", pytrace=False)
    except (StirlingConnectionError, StirlingTimeoutError) as exc:
        _write_json(case_dir / "failure.json", {
            "category": "communication", "error_type": type(exc).__name__, "message": str(exc),
        })
        pytest.fail(f"{case_id} 本机服务通信失败（{exc}）；证据 {case_dir}", pytrace=False)

    response_body = _save_response(case_dir, response)
    assert response.status_code == 200, (
        f"{case_id} 预期 HTTP 200，实际 HTTP {response.status_code}；证据 {case_dir}"
    )
    content_type = response.headers.get("Content-Type")
    assert content_type is not None and content_type.split(";", 1)[0].strip().lower() == "application/pdf", (
        f"{case_id} 预期 application/pdf，实际 Content-Type 为 {content_type!r}；证据 {case_dir}"
    )
    assert response.content.startswith(b"%PDF-"), f"{case_id} 响应缺少 %PDF- 文件头；证据 {case_dir}"

    merged_pdf = response_body.rename(case_dir / "merged.pdf")
    result = validate_pdf(merged_pdf, expected_manifest)
    _write_json(case_dir / "oracle-result.json", result)
    diagnosis = (
        f"{case_id} 预期页序 {result['expected_page_ids']}，实际页序 {result['actual_page_ids']}，"
        f"Oracle 检查 {result['checks']}，错误 {result['errors']}；证据 {case_dir}"
    )
    assert result["checks"] == _PASS_CHECKS, diagnosis
    assert result["passed"] is True, diagnosis
