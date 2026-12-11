"""供阶段 09 的三组集成测试共用的输入与 HTTP 取证函数。"""

import json
from collections.abc import Sequence
from pathlib import Path

import pytest
from requests import Response

from docqa.client import (
    StirlingConnectionError,
    StirlingHttpError,
    StirlingPdfClient,
    StirlingTimeoutError,
)
from docqa.generator import generate_pdf
from docqa.oracle import validate_pdf

ORACLE_PASS = dict.fromkeys(
    ("file_validity", "page_count", "page_identity", "page_order", "content"), "PASS"
)


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def make_input(case_dir: Path, name: str, page_ids: Sequence[str]) -> tuple[Path, Path]:
    return generate_pdf(
        case_dir / f"{name}.pdf", f"{case_dir.name}-{name}",
        [(page_id, f"{page_id}-CONTENT") for page_id in page_ids],
    )


def write_manifest(path: Path, document_id: str, page_ids: Sequence[str]) -> Path:
    """使用请求前固定的页号和正文构建独立 Manifest。"""
    write_json(path, {
        "schema_version": 1,
        "document_id": document_id,
        "page_count": len(page_ids),
        "pages": [
            {"page_id": page_id, "expected_text": f"DOCQA_BODY:{page_id}-CONTENT"}
            for page_id in page_ids
        ],
    })
    return path


def record_oracle(pdf: Path, manifest: Path) -> dict:
    result = validate_pdf(pdf, manifest)
    write_json(pdf.with_suffix(".oracle-result.json"), result)
    return result


def require_oracle_pass(pdf: Path, result: dict) -> None:
    assert result["passed"] is True and result["checks"] == ORACLE_PASS, (
        f"{pdf.name} Oracle 检查失败 {result['checks']}，见 {pdf.with_suffix('.oracle-result.json')}"
    )


def media_type(response: Response) -> str:
    return response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()


def post_and_record(
    case_dir: Path, client: StirlingPdfClient, base_url: str, endpoint: str,
    files: Sequence[Path], form: dict[str, str], *, file_field: str = "fileInput",
) -> tuple[Response, Path]:
    """先保存请求，再保存实际 HTTP 响应，包括 Client 包装的错误响应。"""
    write_json(case_dir / "request.json", {
        "method": "POST", "url": base_url + endpoint,
        "content_type": "multipart/form-data", "file_field": file_field,
        "upload_order": [file.relative_to(case_dir).as_posix() for file in files],
        "form": form,
    })
    try:
        response = client.post_files(endpoint, files, field_name=file_field, data=form)
    except StirlingHttpError as exc:
        response = getattr(exc.__cause__, "response", None)
        if response is None:
            write_json(case_dir / "request-error.json", {"category": "missing_http_response", "detail": str(exc)})
            pytest.fail(f"HTTP 异常没有原始响应，见 {case_dir}", pytrace=False)
    except (StirlingConnectionError, StirlingTimeoutError) as exc:
        write_json(case_dir / "request-error.json", {"category": "transport", "detail": str(exc)})
        pytest.fail(f"通信失败 {type(exc).__name__}，见 {case_dir}", pytrace=False)

    media = media_type(response)
    file_name = "output.pdf" if response.status_code == 200 and media == "application/pdf" else "response.bin"
    body = case_dir / file_name
    body.write_bytes(response.content)
    prepared = response.request
    write_json(case_dir / "response.json", {
        "status_code": response.status_code, "media_type": media, "url": response.url,
        "headers": {
            field: response.headers[field]
            for field in ("Content-Type", "Content-Length", "Content-Disposition", "Content-Encoding")
            if field in response.headers
        },
        "request_method": prepared.method if prepared is not None else None,
        "request_content_type": prepared.headers.get("Content-Type") if prepared is not None else None,
        "body": file_name, "body_bytes": len(response.content),
    })
    return response, body


def require_pdf_response(response: Response, body: Path) -> None:
    evidence = body.parent
    assert response.status_code == 200, f"收到 HTTP {response.status_code}，见 {evidence}"
    assert media_type(response) == "application/pdf", f"响应媒体类型不符，见 {evidence}"
    with body.open("rb") as stream:
        assert stream.read(5) == b"%PDF-", f"缺少 PDF 文件头，见 {evidence}"
