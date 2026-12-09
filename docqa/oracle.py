"""依据独立 Manifest 校验 PDF 的页面身份、顺序与正文。"""

import json
import re
from collections import Counter
from itertools import zip_longest
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import EmptyFileError, ParseError, PdfReadError

_ID_FORMAT = r"[A-Za-z0-9][A-Za-z0-9_-]*"
_PAGE_ID_PREFIX = "DOCQA_PAGE_ID:"
_PAGE_ID_LINE = re.compile(rf"{_PAGE_ID_PREFIX}({_ID_FORMAT})")


def _load_manifest(path: Path) -> dict[str, str]:
    """先验证测试配置，再按 Manifest 顺序返回页面 ID 与预期正文。"""
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"Manifest JSON 无法解析：{exc}") from exc
    if not isinstance(manifest, dict):
        raise ValueError("Manifest 根节点必须是 JSON 对象")

    # JSON 的 true 会解析为布尔值，不能当作整数 1。
    version = manifest.get("schema_version")
    if type(version) is not int or version != 1:
        raise ValueError(f"Manifest schema_version 必须是整数 1，实际为 {version!r}")
    document_id = manifest.get("document_id")
    if not isinstance(document_id, str) or not re.fullmatch(_ID_FORMAT, document_id):
        raise ValueError(f"Manifest document_id 必须完整匹配 {_ID_FORMAT}")
    page_count = manifest.get("page_count")
    if type(page_count) is not int or page_count < 1:
        raise ValueError("Manifest page_count 必须是正整数")
    pages = manifest.get("pages")
    if not isinstance(pages, list):
        raise ValueError("Manifest pages 必须是列表")
    if page_count != len(pages):
        raise ValueError(
            f"Manifest page_count 与 pages 长度不一致：{page_count} != {len(pages)}"
        )

    expected: dict[str, str] = {}
    for number, page in enumerate(pages, start=1):
        if not isinstance(page, dict):
            raise ValueError(f"Manifest 第 {number} 项页面必须是对象")
        page_id = page.get("page_id")
        if not isinstance(page_id, str) or not re.fullmatch(_ID_FORMAT, page_id):
            raise ValueError(f"Manifest 第 {number} 项 page_id 必须完整匹配 {_ID_FORMAT}")
        if page_id in expected:
            raise ValueError(f"Manifest 第 {number} 项 page_id 重复：{page_id}")
        text = page.get("expected_text")
        if not isinstance(text, str) or not text.strip() or text.splitlines() != [text]:
            raise ValueError(f"Manifest 第 {number} 项 expected_text 必须是非空的单行字符串")
        expected[page_id] = text
    return expected


def _extract_page_id(lines: list[str]) -> tuple[str | None, str | None]:
    """返回唯一页面 ID，或无法确定 ID 的原因。"""
    markers = [line for line in lines if line.startswith(_PAGE_ID_PREFIX)]
    if not markers:
        return None, "缺少页面标识"
    if len(markers) != 1:
        return None, f"存在 {len(markers)} 行页面标识"
    # 整行匹配，保留标识中的每个字符。
    match = _PAGE_ID_LINE.fullmatch(markers[0])
    if match is None:
        return None, f"页面标识格式错误：{markers[0]!r}"
    return match.group(1), None


def validate_pdf(pdf_path: str | Path, manifest_path: str | Path) -> dict:
    """检查 PDF 并返回可序列化的结果。Manifest 配置错误直接抛给调用方。"""
    expected = _load_manifest(Path(manifest_path))
    expected_ids = list(expected)
    checks = dict.fromkeys(
        ("file_validity", "page_count", "page_identity", "page_order", "content"),
        "NOT_CHECKED",
    )
    result: dict = {
        "passed": False,
        "checks": checks,
        "expected_page_count": len(expected_ids),
        "actual_page_count": None,
        "expected_page_ids": expected_ids,
        "actual_page_ids": [],
        "missing_page_ids": [],
        "duplicate_page_ids": [],
        "unexpected_page_ids": [],
        "page_id_errors": [],
        "content_errors": [],
        "content_not_checked_pages": [],
        "errors": [],
    }
    errors: list[str] = result["errors"]

    try:
        with Path(pdf_path).open("rb") as stream:
            reader = PdfReader(stream, strict=True)
            page_lines = [page.extract_text().splitlines() for page in reader.pages]
    except (OSError, PdfReadError, ParseError) as exc:
        checks["file_validity"] = "FAIL"
        if isinstance(exc, FileNotFoundError):
            errors.append(f"PDF 文件不存在：{pdf_path}")
        elif isinstance(exc, EmptyFileError):
            errors.append(f"PDF 文件为空：{pdf_path}")
        else:
            errors.append(f"PDF 无法读取或解析：{exc}")
        return result

    checks["file_validity"] = "PASS"
    result["actual_page_count"] = len(page_lines)
    checks["page_count"] = "PASS" if len(page_lines) == len(expected_ids) else "FAIL"
    if checks["page_count"] == "FAIL":
        errors.append(f"页数不符：预期 {len(expected_ids)} 页，实际 {len(page_lines)} 页")

    actual_ids: list[str | None] = result["actual_page_ids"]
    for number, lines in enumerate(page_lines, start=1):
        page_id, issue = _extract_page_id(lines)
        actual_ids.append(page_id)
        if issue is not None:
            result["page_id_errors"].append({"page_number": number, "reason": issue})
            errors.append(f"第 {number} 页：{issue}")

    # 保留出现次数。缺页沿用预期顺序，重复页和意外页沿用首次出现顺序。
    counts = Counter(page_id for page_id in actual_ids if page_id is not None)
    missing = [page_id for page_id in expected_ids if counts[page_id] == 0]
    duplicate = [page_id for page_id, count in counts.items() if count > 1]
    unexpected = [page_id for page_id in counts if page_id not in expected]
    result["missing_page_ids"] = missing
    result["duplicate_page_ids"] = duplicate
    result["unexpected_page_ids"] = unexpected
    checks["page_identity"] = (
        "FAIL" if missing or duplicate or unexpected or result["page_id_errors"] else "PASS"
    )
    if missing:
        errors.append("缺失预期页面：" + "、".join(missing))
    if duplicate:
        counts_text = "、".join(f"{page_id}（{counts[page_id]} 次）" for page_id in duplicate)
        errors.append("重复页面标识：" + counts_text)
    if unexpected:
        errors.append("出现未预期页面：" + "、".join(unexpected))

    checks["page_order"] = "PASS" if actual_ids == expected_ids else "FAIL"
    if checks["page_order"] == "FAIL":
        aligned = zip_longest(expected_ids, actual_ids, fillvalue="无此页")
        for number, (expected_id, actual_id) in enumerate(aligned, start=1):
            if actual_id != expected_id:
                actual_label = "无法识别唯一页面 ID" if actual_id is None else actual_id
                errors.append(f"第 {number} 页顺序不符：预期 {expected_id}，实际 {actual_label}")
                break

    content_errors = result["content_errors"]
    not_checked = result["content_not_checked_pages"]
    for number, (page_id, lines) in enumerate(zip(actual_ids, page_lines, strict=True), start=1):
        if page_id is None or page_id not in expected or counts[page_id] > 1:
            not_checked.append(number)
            continue
        expected_text = expected[page_id]
        # 列表成员比较要求整行相等，正文按页面 ID 对应。
        if expected_text not in lines:
            content_errors.append(
                {"page_number": number, "page_id": page_id, "expected_text": expected_text}
            )
            errors.append(f"第 {number} 页（{page_id}）缺少完整正文标记：{expected_text!r}")

    if content_errors:
        checks["content"] = "FAIL"
    elif not missing and not not_checked:
        checks["content"] = "PASS"

    result["passed"] = all(status == "PASS" for status in checks.values())
    return result
