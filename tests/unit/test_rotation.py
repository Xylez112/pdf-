"""用独立构造的 PDF 验证有效旋转角度读取和比较。"""

from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, NumberObject

from docqa.rotation import check_rotation, expected_rotations, read_page_rotations


def _write_pdf(
    path: Path, angles: list[int | None], *, inherited: int | None = None
) -> None:
    writer = PdfWriter()
    for angle in angles:
        page = writer.add_blank_page(width=200, height=300)
        if angle is not None:
            # 直接写测试值，避开 pypdf setter 的舍入和归一化。
            page[NameObject("/Rotate")] = NumberObject(angle)
    if inherited is not None:
        writer.root_object["/Pages"][NameObject("/Rotate")] = NumberObject(inherited)
    writer.write(path)


def test_missing_rotate_defaults_to_zero(tmp_path: Path) -> None:
    pdf = tmp_path / "default.pdf"
    _write_pdf(pdf, [None])
    assert read_page_rotations(pdf) == [0]


@pytest.mark.parametrize("angle", [90, 180, 270])
def test_reads_quarter_turns(tmp_path: Path, angle: int) -> None:
    pdf = tmp_path / "rotated.pdf"
    _write_pdf(pdf, [angle])
    assert read_page_rotations(pdf) == [angle]


def test_normalizes_rotations_per_page(tmp_path: Path) -> None:
    pdf = tmp_path / "different.pdf"
    _write_pdf(pdf, [450, -90, 360])
    assert read_page_rotations(pdf) == [90, 270, 0]


def test_inherits_rotate_and_respects_page_override(tmp_path: Path) -> None:
    pdf = tmp_path / "inherited.pdf"
    _write_pdf(pdf, [None, 180], inherited=90)

    # 读取原始页树，确认第一页确实只从父节点继承。
    pages = PdfReader(pdf, strict=True).root_object["/Pages"]
    assert pages["/Rotate"] == 90
    assert "/Rotate" not in pages["/Kids"][0].get_object()
    result = check_rotation(pdf, [90, 180])
    assert result["actual_degrees"] == [90, 180]
    assert result["passed"] is True
    assert result["differences"] == []


def test_expected_angles_add_and_wrap() -> None:
    assert expected_rotations([0, 90, 270], 270) == [270, 0, 180]


def test_reports_the_page_with_a_wrong_rotation(tmp_path: Path) -> None:
    pdf = tmp_path / "wrong.pdf"
    _write_pdf(pdf, [90, 270])
    result = check_rotation(pdf, [90, 180])
    assert result["passed"] is False
    assert result["actual_degrees"] == [90, 270]
    assert result["differences"] == [{"page_number": 2, "expected": 180, "actual": 270}]


def test_reports_a_missing_page_angle(tmp_path: Path) -> None:
    pdf = tmp_path / "short.pdf"
    _write_pdf(pdf, [90])
    result = check_rotation(pdf, [90, 180])
    assert result["passed"] is False
    assert result["differences"] == [{"page_number": 2, "expected": 180, "actual": None}]


@pytest.mark.parametrize("damaged", [False, True], ids=["missing", "truncated"])
def test_unreadable_file_is_reported(tmp_path: Path, damaged: bool) -> None:
    pdf = tmp_path / "unreadable.pdf"
    if damaged:
        pdf.write_bytes(b"%PDF-1.4\n")
    result = check_rotation(pdf, [0])
    assert result["passed"] is False
    assert result["actual_degrees"] is None
    assert result["error"]
