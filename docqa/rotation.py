"""读取 PDF 页树的有效旋转角度，并与独立预期逐页比较。"""

from collections.abc import Sequence
from itertools import zip_longest
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import ParseError, PdfReadError


def expected_rotations(initial_degrees: Sequence[int], added_degrees: int) -> list[int]:
    """根据输入配置计算顺时针叠加后的预期角度。"""
    return [(angle + added_degrees) % 360 for angle in initial_degrees]


def read_page_rotations(pdf_path: str | Path) -> list[int]:
    """按物理页序读取有效角度，范围为 0 至 359 度。"""
    angles: list[int] = []
    with Path(pdf_path).open("rb") as stream:
        # pypdf 展开页树时传递父节点的 /Rotate。无此属性时 rotation 为 0。
        for number, page in enumerate(PdfReader(stream, strict=True).pages, start=1):
            angle = page.rotation
            if not isinstance(angle, int):
                raise ValueError(f"第 {number} 页的 /Rotate 不是整数")
            angles.append(angle % 360)
    return angles


def check_rotation(pdf_path: str | Path, expected_degrees: Sequence[int]) -> dict:
    """记录有效旋转角度和物理页差异，含缺页、多页及不可读文件。"""
    expected = list(expected_degrees)
    if not expected or any(type(angle) is not int or angle not in (0, 90, 180, 270) for angle in expected):
        raise ValueError("预期须包含每页独立确定的 0、90、180 或 270 度")

    try:
        actual = read_page_rotations(pdf_path)
    except (OSError, PdfReadError, ParseError, ValueError) as exc:
        return {
            "passed": False, "expected_degrees": expected, "actual_degrees": None,
            "differences": [], "error": f"{type(exc).__name__}: {exc}",
        }

    differences = [
        {"page_number": number, "expected": wanted, "actual": found}
        for number, (wanted, found) in enumerate(zip_longest(expected, actual), start=1)
        if wanted != found
    ]
    return {
        "passed": not differences, "expected_degrees": expected, "actual_degrees": actual,
        "differences": differences, "error": None,
    }
