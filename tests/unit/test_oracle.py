"""用真实 PDF 验证校验器能识别页面、正文和 Manifest 错误。"""

import json
from pathlib import Path

import pytest
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from docqa.oracle import validate_pdf


def _page(page_id: str) -> list[str]:
    return [f"DOCQA_PAGE_ID:{page_id}", f"DOCQA_BODY:{page_id}-CONTENT"]


def _manifest(*expected_ids: str) -> dict:
    # 预期只来自用例给定的 ID，与实际 PDF 的内容无关。
    return {
        "schema_version": 1,
        "document_id": "DOC_ORACLE",
        "page_count": len(expected_ids),
        "pages": [
            {"page_id": page_id, "expected_text": f"DOCQA_BODY:{page_id}-CONTENT"}
            for page_id in expected_ids
        ],
    }


def _write_inputs(
    tmp_path: Path, manifest: dict, pdf_pages: list[list[str]]
) -> tuple[Path, Path]:
    """先保存独立预期，再生成 PDF 并回读验证测试数据。"""
    manifest_path = tmp_path / "expected.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    pdf_path = tmp_path / "actual.pdf"
    pdf = Canvas(str(pdf_path), pagesize=A4)
    for lines in pdf_pages:
        for index, line in enumerate(lines):
            pdf.drawString(48, A4[1] - 48 - 18 * index, line)
        pdf.showPage()
    pdf.save()

    # 逐页逐行确认故意写入的错误确实落在磁盘文件中。
    with pdf_path.open("rb") as stream:
        reader = PdfReader(stream, strict=True)
        actual_lines = [page.extract_text().splitlines() for page in reader.pages]
    assert actual_lines == pdf_pages
    return pdf_path, manifest_path


def _check_pdf(
    tmp_path: Path,
    expected_ids: tuple[str, ...],
    pdf_pages: list[list[str]],
    *,
    page_count: str = "PASS",
    page_identity: str = "PASS",
    page_order: str = "PASS",
    content: str = "PASS",
) -> dict:
    pdf, manifest = _write_inputs(tmp_path, _manifest(*expected_ids), pdf_pages)
    result = validate_pdf(pdf, manifest)
    checks = {
        "file_validity": "PASS",
        "page_count": page_count,
        "page_identity": page_identity,
        "page_order": page_order,
        "content": content,
    }

    assert result["checks"] == checks
    assert result["passed"] is all(status == "PASS" for status in checks.values())
    assert result["expected_page_ids"] == list(expected_ids)
    assert result["expected_page_count"] == len(expected_ids)
    assert result["actual_page_count"] == len(pdf_pages)
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    return result


def test_valid_pdf(tmp_path: Path) -> None:
    ids = ("A001", "A002", "B001", "B002")
    result = _check_pdf(tmp_path, ids, [_page(page_id) for page_id in ids])

    assert result["actual_page_ids"] == ["A001", "A002", "B001", "B002"]
    assert result["errors"] == []
    assert result["content_not_checked_pages"] == []


def test_missing_page(tmp_path: Path) -> None:
    result = _check_pdf(
        tmp_path, ("A001", "A002"), [_page("A001")],
        page_count="FAIL", page_identity="FAIL", page_order="FAIL", content="NOT_CHECKED",
    )

    assert result["actual_page_ids"] == ["A001"]
    assert result["missing_page_ids"] == ["A002"]
    assert "页数不符：预期 2 页，实际 1 页" in result["errors"]
    assert "缺失预期页面：A002" in result["errors"]


def test_duplicate_page(tmp_path: Path) -> None:
    result = _check_pdf(
        tmp_path, ("A001", "A002"), [_page("A001"), _page("A001")],
        page_identity="FAIL", page_order="FAIL", content="NOT_CHECKED",
    )

    assert result["actual_page_ids"] == ["A001", "A001"]
    assert result["duplicate_page_ids"] == ["A001"]
    assert result["missing_page_ids"] == ["A002"]
    assert result["content_not_checked_pages"] == [1, 2]
    assert "重复页面标识：A001（2 次）" in result["errors"]


def test_unexpected_page(tmp_path: Path) -> None:
    result = _check_pdf(
        tmp_path, ("A001", "A002"), [_page("A001"), _page("X999")],
        page_identity="FAIL", page_order="FAIL", content="NOT_CHECKED",
    )

    assert result["actual_page_ids"] == ["A001", "X999"]
    assert result["unexpected_page_ids"] == ["X999"]
    assert result["missing_page_ids"] == ["A002"]
    assert result["content_not_checked_pages"] == [2]
    assert "出现未预期页面：X999" in result["errors"]


def test_reordered_pages_only_fail_order(tmp_path: Path) -> None:
    result = _check_pdf(
        tmp_path, ("A001", "A002"), [_page("A002"), _page("A001")], page_order="FAIL"
    )

    assert result["actual_page_ids"] == ["A002", "A001"]
    assert result["errors"] == ["第 1 页顺序不符：预期 A001，实际 A002"]
    assert result["content_errors"] == []
    assert result["content_not_checked_pages"] == []


@pytest.mark.parametrize(
    ("markers", "reason"),
    [
        pytest.param([], "缺少页面标识", id="missing"),
        pytest.param(
            ["DOCQA_PAGE_ID:A001", "DOCQA_PAGE_ID:A002"],
            "存在 2 行页面标识",
            id="multiple",
        ),
        pytest.param(
            ["DOCQA_PAGE_ID:A001 EXTRA"],
            "页面标识格式错误：'DOCQA_PAGE_ID:A001 EXTRA'",
            id="malformed",
        ),
    ],
)
def test_unusable_marker(tmp_path: Path, markers: list[str], reason: str) -> None:
    result = _check_pdf(
        tmp_path, ("A001",), [[*markers, "DOCQA_BODY:A001-CONTENT"]],
        page_identity="FAIL", page_order="FAIL", content="NOT_CHECKED",
    )

    assert result["actual_page_ids"] == [None]
    assert result["missing_page_ids"] == ["A001"]
    assert result["page_id_errors"] == [{"page_number": 1, "reason": reason}]
    assert result["content_not_checked_pages"] == [1]


@pytest.mark.parametrize(
    "body_lines",
    [[], ["DOCQA_BODY:A001-CONTENT-EXTRA"]],
    ids=["missing", "partial"],
)
def test_body_requires_full_line(tmp_path: Path, body_lines: list[str]) -> None:
    result = _check_pdf(
        tmp_path, ("A001",), [["DOCQA_PAGE_ID:A001", *body_lines]], content="FAIL"
    )

    assert result["actual_page_ids"] == ["A001"]
    assert result["content_errors"] == [
        {"page_number": 1, "page_id": "A001", "expected_text": "DOCQA_BODY:A001-CONTENT"}
    ]
    assert result["content_not_checked_pages"] == []


def test_similar_page_id_is_distinct(tmp_path: Path) -> None:
    result = _check_pdf(
        tmp_path, ("A001",), [_page("A010")],
        page_identity="FAIL", page_order="FAIL", content="NOT_CHECKED",
    )

    assert result["actual_page_ids"] == ["A010"]
    assert result["missing_page_ids"] == ["A001"]
    assert result["unexpected_page_ids"] == ["A010"]
    assert result["page_id_errors"] == []
    assert result["content_not_checked_pages"] == [1]


@pytest.mark.parametrize(
    ("manifest", "message"),
    [
        pytest.param(_manifest("A001", "A001"), "page_id 重复：A001", id="duplicate-id"),
        pytest.param(
            {**_manifest("A001"), "page_count": 2},
            "page_count 与 pages 长度不一致",
            id="wrong-page-count",
        ),
        pytest.param(
            {**_manifest("A001"), "schema_version": 2},
            "schema_version 必须是整数 1",
            id="unsupported-version",
        ),
        pytest.param(_manifest("A001 EXTRA"), "page_id 必须完整匹配", id="invalid-page-id"),
        pytest.param(
            {**_manifest("A001"), "pages": [{"page_id": "A001", "expected_text": ""}]},
            "expected_text 必须是非空的单行字符串",
            id="empty-expected-text",
        ),
        pytest.param(
            {**_manifest("A001"), "document_id": "DOC:ORACLE"},
            "document_id 必须完整匹配",
            id="invalid-document-id",
        ),
        pytest.param(
            {**_manifest("A001"), "schema_version": True},
            "schema_version 必须是整数 1",
            id="boolean-version",
        ),
        pytest.param(
            {**_manifest("A001"), "page_count": True},
            "page_count 必须是正整数",
            id="boolean-count",
        ),
    ],
)
def test_invalid_manifest_raises(tmp_path: Path, manifest: dict, message: str) -> None:
    pdf, manifest_path = _write_inputs(tmp_path, manifest, [_page("A001")])

    with pytest.raises(ValueError, match=message):
        validate_pdf(pdf, manifest_path)
