"""用合成 PDF 回归 Stirling PDF 上游 Issue #4810 的文件顺序处理。"""

from pathlib import Path
from typing import NoReturn
from urllib.parse import parse_qs, urlsplit

import pytest
from requests import PreparedRequest, Response

from docqa.client import StirlingConnectionError, StirlingHttpError, StirlingPdfClient, StirlingTimeoutError
from phase09_evidence import (
    ORACLE_PASS, make_input, media_type, record_oracle, require_oracle_pass, write_json, write_manifest,
)

_ENDPOINT = "/api/v1/general/merge-pdfs"
_UPLOAD = ("B", "C", "A")
_VISIBLE_ORDER = ("C.pdf", "A.pdf", "B.pdf")
_EXPECTED_PAGES = ("C001", "A001", "B001")


def _fail(case: Path, stage: str, detail: str) -> NoReturn:
    write_json(case / "failure.json", {"stage": stage, "detail": detail})
    pytest.fail(f"{case.name} {detail}，见 {case}", pytrace=False)


def _save_prepared_request(case: Path, prepared: PreparedRequest | None) -> None:
    if prepared is None:
        return
    body = None
    if isinstance(prepared.body, bytes):
        body = "request-body.bin"
        (case / body).write_bytes(prepared.body)
    # 文件和正文均为合成数据，保存实际请求内容以核对传输顺序。
    write_json(case / "prepared-request.json", {
        "method": prepared.method, "url": prepared.url,
        "content_type": prepared.headers.get("Content-Type"),
        "content_length": prepared.headers.get("Content-Length"), "body": body,
    })


def _merge(
    case: Path, client: StirlingPdfClient, files: list[Path], query: dict[str, str], form: dict[str, str],
) -> tuple[Response, Path]:
    try:
        response = client.post_files(_ENDPOINT, files, "fileInput", params=query, data=form)
    except StirlingHttpError as exc:
        response = getattr(exc.__cause__, "response", None)
        if response is None:
            _fail(case, "missing_http_response", str(exc))
    except (StirlingConnectionError, StirlingTimeoutError) as exc:
        _save_prepared_request(case, getattr(exc.__cause__, "request", None))
        _fail(case, "communication", f"{type(exc).__name__}: {exc}")

    _save_prepared_request(case, response.request)
    media = media_type(response)
    body = case / ("merged.pdf" if response.status_code == 200 and media == "application/pdf" else "response.bin")
    body.write_bytes(response.content)
    write_json(case / "response.json", {
        "status_code": response.status_code, "media_type": media, "url": response.url,
        "headers": {name: response.headers[name] for name in ("Content-Type", "Content-Length", "Content-Disposition")
                    if name in response.headers},
        "body": body.name, "body_bytes": len(response.content),
    })
    return response, body


@pytest.mark.parametrize(("case_id", "separator", "sort_type"), [
    pytest.param("HIST-001", "\n", "orderProvided", id="HIST-001"),
    pytest.param("HIST-002", "\r\n", "orderProvided", id="HIST-002"),
    pytest.param("HIST-003", "\n", "byFileName", id="HIST-003"),
])
def test_historical_merge_order(
    case_id: str, separator: str, sort_type: str,
    historical_evidence_dir: Path, stirling_client: StirlingPdfClient, stirling_url: str,
) -> None:
    case = historical_evidence_dir / case_id
    case.mkdir()
    inputs = case / "inputs"
    inputs.mkdir()
    files = []
    for letter in _UPLOAD:
        pdf, manifest = make_input(inputs, letter, (f"{letter}001",))
        require_oracle_pass(pdf, record_oracle(pdf, manifest))
        files.append(pdf)

    expected = write_manifest(case / "expected-merged.manifest.json", "HIST_EXPECTED", _EXPECTED_PAGES)
    query = {"fileOrder": separator.join(_VISIBLE_ORDER)}
    form = {"sortType": sort_type, "removeCertSign": "true", "generateToc": "false"}
    write_json(case / "historical-case.json", {
        "case_id": case_id, "issue_number": 4810, "fix_pr_number": 4813,
        "fix_commit": "abd1ae1bf2d72f1d628f8cda640890159ff41aeb", "upstream_status": "FIX_MERGED",
        "historical_version": "1.5.0", "experiment": "current_http_regression",
    })
    write_json(case / "request.json", {
        "method": "POST", "url": stirling_url + _ENDPOINT, "file_field": "fileInput",
        "upload_order": [pdf.relative_to(case).as_posix() for pdf in files], "query": query, "form": form,
        "expected_manifest": expected.name,
    })

    response, body = _merge(case, stirling_client, files, query, form)
    if response.status_code != 200:
        _fail(case, "http_status", f"预期 HTTP 200，实际 HTTP {response.status_code}")
    if media_type(response) != "application/pdf" or not response.content.startswith(b"%PDF-"):
        _fail(case, "response_format", f"响应的媒体类型或 PDF 文件头不符（{media_type(response)}）")
    if (response.request is None or not (case / "request-body.bin").is_file()
            or parse_qs(urlsplit(response.request.url).query) != {"fileOrder": [query["fileOrder"]]}):
        _fail(case, "request_evidence", "实际请求正文缺失或 fileOrder 与预设值不符")

    result = record_oracle(body, expected)
    if not result["passed"] or result["checks"] != ORACLE_PASS:
        _fail(case, "oracle_mismatch", f"页序或内容与独立预期不符 {result['checks']}")
