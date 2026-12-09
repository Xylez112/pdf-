"""使用 pypdf 读取生成器实际写出的 PDF。"""

import json
from pathlib import Path

import pytest
from pypdf import PdfReader

from docqa.generator import generate_pdf


def _pdf_lines(path: Path) -> list[list[str]]:
    return [page.extract_text().splitlines() for page in PdfReader(path, strict=True).pages]


def test_single_page_pdf(tmp_path: Path) -> None:
    output = tmp_path / "single.pdf"
    pdf_path, manifest_path = generate_pdf(output, "DOC_A", [("A001", "A001-CONTENT")])

    assert pdf_path == output
    assert manifest_path == tmp_path / "single.manifest.json"
    reader = PdfReader(pdf_path, strict=True)
    assert len(reader.pages) == 1
    assert reader.metadata is not None
    assert reader.metadata.title == "DOC_A"
    page = reader.pages[0]
    assert float(page.mediabox.width) == pytest.approx(595.276, abs=0.01)
    assert float(page.mediabox.height) == pytest.approx(841.890, abs=0.01)
    assert page.extract_text().splitlines() == ["DOCQA_PAGE_ID:A001", "DOCQA_BODY:A001-CONTENT"]


def test_multi_page_pdf_and_manifest_keep_input_order(tmp_path: Path) -> None:
    pdf_path, manifest_path = generate_pdf(
        tmp_path / "ordered.pdf", "DOC_A", [("A002", "Second body"), ("A001", "First body")]
    )

    # 按调用顺序对整行比较，页数、页序和正文同时得到验证。
    assert _pdf_lines(pdf_path) == [
        ["DOCQA_PAGE_ID:A002", "DOCQA_BODY:Second body"],
        ["DOCQA_PAGE_ID:A001", "DOCQA_BODY:First body"],
    ]
    assert json.loads(manifest_path.read_text(encoding="utf-8")) == {
        "schema_version": 1,
        "document_id": "DOC_A",
        "page_count": 2,
        "pages": [
            {"page_id": "A002", "expected_text": "DOCQA_BODY:Second body"},
            {"page_id": "A001", "expected_text": "DOCQA_BODY:First body"},
        ],
    }


def test_similar_page_ids_are_distinct(tmp_path: Path) -> None:
    pdf_path, _ = generate_pdf(
        tmp_path / "similar.pdf", "DOC_A", [("A001", "one"), ("A010", "ten")]
    )

    assert _pdf_lines(pdf_path) == [
        ["DOCQA_PAGE_ID:A001", "DOCQA_BODY:one"],
        ["DOCQA_PAGE_ID:A010", "DOCQA_BODY:ten"],
    ]


def test_empty_page_list_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="页面列表不能为空"):
        generate_pdf(tmp_path / "empty.pdf", "DOC_A", [])

    assert list(tmp_path.iterdir()) == []


def test_duplicate_page_id_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="重复页面 ID.*A001"):
        generate_pdf(tmp_path / "duplicate.pdf", "DOC_A", [("A001", "one"), ("A001", "two")])

    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "pages",
    [
        pytest.param(["A1"], id="string"),
        pytest.param([("A001",)], id="one-item-tuple"),
        pytest.param([("A001", "body", "extra")], id="three-item-tuple"),
        pytest.param([None], id="none"),
        pytest.param([(123, "body")], id="non-string-id"),
        pytest.param([("A001", "body"), ("A002", 123)], id="non-string-body-after-valid"),
    ],
)
def test_invalid_page_config_is_rejected(tmp_path: Path, pages: list[object]) -> None:
    with pytest.raises(ValueError, match="页面配置必须包含两个字符串：页面 ID 和正文"):
        generate_pdf(tmp_path / "invalid.pdf", "DOC_A", pages)  # type: ignore[arg-type]

    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("page_id", ["", "A:001", "A001\n"])
def test_invalid_page_id_is_rejected(tmp_path: Path, page_id: str) -> None:
    with pytest.raises(ValueError, match="页面 ID 必须"):
        generate_pdf(tmp_path / "invalid.pdf", "DOC_A", [(page_id, "Body")])

    assert list(tmp_path.iterdir()) == []


def test_invalid_document_id_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="文档 ID 必须"):
        generate_pdf(tmp_path / "invalid.pdf", "DOC:A", [("A001", "Body")])


@pytest.mark.parametrize("body", ["", "two\nlines", "正文"])
def test_body_requires_printable_ascii_on_one_line(tmp_path: Path, body: str) -> None:
    with pytest.raises(ValueError, match="单行可打印 ASCII"):
        generate_pdf(tmp_path / "invalid.pdf", "DOC_A", [("A001", body)])


def test_rejects_text_that_does_not_fit_on_a4(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="超出 A4 单行宽度"):
        generate_pdf(tmp_path / "wide.pdf", "DOC_A", [("A001", "X" * 100)])


def test_chinese_output_path(tmp_path: Path) -> None:
    output = tmp_path / "中文目录" / "样本.pdf"
    pdf_path, manifest_path = generate_pdf(str(output), "DOC_C", [("C001", "C001-CONTENT")])

    assert pdf_path == output
    assert manifest_path == output.with_suffix(".manifest.json")
    assert manifest_path.is_file()
    assert _pdf_lines(pdf_path) == [["DOCQA_PAGE_ID:C001", "DOCQA_BODY:C001-CONTENT"]]


def test_regeneration_has_same_semantics(tmp_path: Path) -> None:
    pages = [("B001", "B001-CONTENT"), ("B002", "B002-CONTENT")]
    first_pdf, first_manifest = generate_pdf(tmp_path / "first.pdf", "DOC_B", pages)
    second_pdf, second_manifest = generate_pdf(tmp_path / "second.pdf", "DOC_B", pages)
    expected = [
        ["DOCQA_PAGE_ID:B001", "DOCQA_BODY:B001-CONTENT"],
        ["DOCQA_PAGE_ID:B002", "DOCQA_BODY:B002-CONTENT"],
    ]

    assert _pdf_lines(first_pdf) == expected
    assert _pdf_lines(second_pdf) == expected
    assert json.loads(first_manifest.read_text(encoding="utf-8")) == json.loads(
        second_manifest.read_text(encoding="utf-8")
    )


@pytest.mark.parametrize("suffix", [".pdf", ".manifest.json"])
def test_does_not_overwrite_existing_files(tmp_path: Path, suffix: str) -> None:
    pdf_path = tmp_path / "existing.pdf"
    occupied = pdf_path.with_suffix(suffix)
    occupied.write_bytes(b"original content")

    with pytest.raises(FileExistsError):
        generate_pdf(pdf_path, "DOC_A", [("A001", "Body")])

    assert occupied.read_bytes() == b"original content"
    assert list(tmp_path.iterdir()) == [occupied]


def test_output_requires_pdf_extension(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="输出路径必须以 .pdf 结尾"):
        generate_pdf(tmp_path / "output.txt", "DOC_A", [("A001", "Body")])
