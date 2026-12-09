"""PDF 质量校验器的文件级冒烟测试。"""

import json
from pathlib import Path

import pytest

from docqa.generator import generate_pdf
from docqa.oracle import validate_pdf


@pytest.fixture
def generated_sample(tmp_path: Path) -> tuple[Path, Path]:
    return generate_pdf(
        tmp_path / "sample.pdf", "DOC_A", [("A001", "First body"), ("A010", "Second body")]
    )


def test_generated_pdf_passes(generated_sample: tuple[Path, Path]) -> None:
    pdf, manifest = generated_sample
    result = validate_pdf(str(pdf), manifest)

    assert result == {
        "passed": True,
        "checks": {
            "file_validity": "PASS",
            "page_count": "PASS",
            "page_identity": "PASS",
            "page_order": "PASS",
            "content": "PASS",
        },
        "expected_page_count": 2,
        "actual_page_count": 2,
        "expected_page_ids": ["A001", "A010"],
        "actual_page_ids": ["A001", "A010"],
        "missing_page_ids": [],
        "duplicate_page_ids": [],
        "unexpected_page_ids": [],
        "page_id_errors": [],
        "content_errors": [],
        "content_not_checked_pages": [],
        "errors": [],
    }
    assert json.loads(json.dumps(result)) == result


def _assert_unreadable(result: dict, message: str) -> None:
    assert result["passed"] is False
    assert result["checks"] == {
        "file_validity": "FAIL",
        "page_count": "NOT_CHECKED",
        "page_identity": "NOT_CHECKED",
        "page_order": "NOT_CHECKED",
        "content": "NOT_CHECKED",
    }
    assert result["expected_page_count"] == 2
    assert result["expected_page_ids"] == ["A001", "A010"]
    assert result["actual_page_count"] is None
    assert result["actual_page_ids"] == []
    assert result["missing_page_ids"] == []
    assert message in result["errors"][0]
    assert json.loads(json.dumps(result)) == result


def test_missing_pdf_fails(generated_sample: tuple[Path, Path]) -> None:
    pdf, manifest = generated_sample
    result = validate_pdf(pdf.with_name("missing.pdf"), manifest)
    _assert_unreadable(result, "PDF 文件不存在")


@pytest.mark.parametrize(
    ("file_bytes", "message"),
    [
        pytest.param(b"", "PDF 文件为空", id="empty"),
        pytest.param(b"not a PDF", "PDF 无法读取或解析", id="corrupt"),
    ],
)
def test_unreadable_pdf_fails(
    tmp_path: Path, generated_sample: tuple[Path, Path], file_bytes: bytes, message: str
) -> None:
    _, manifest = generated_sample
    bad_pdf = tmp_path / "invalid.pdf"
    bad_pdf.write_bytes(file_bytes)

    result = validate_pdf(bad_pdf, manifest)

    _assert_unreadable(result, message)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        pytest.param("{", "Manifest JSON 无法解析", id="invalid-json"),
        pytest.param(
            '{"schema_version":1,"document_id":"DOC_A","page_count":2,'
            '"pages":[{"page_id":"A001","expected_text":"DOCQA_BODY:First body"}]}',
            "Manifest page_count 与 pages 长度不一致",
            id="wrong-page-count",
        ),
    ],
)
def test_invalid_manifest_raises(
    tmp_path: Path, generated_sample: tuple[Path, Path], text: str, message: str
) -> None:
    pdf, _ = generated_sample
    invalid_manifest = tmp_path / "invalid.json"
    invalid_manifest.write_text(text, encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        validate_pdf(pdf, invalid_manifest)
