"""生成用于回归测试的 A4 PDF 及预期结果 Manifest。"""

import json
import re
from collections.abc import Sequence
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_PAGE_PREFIX = "DOCQA_PAGE_ID:"
_FONT = "Courier"
_FONT_SIZE = 12
_MARGIN = 48


def generate_pdf(
    output_path: str | Path,
    document_id: str,
    pages: Sequence[tuple[str, str]],
) -> tuple[Path, Path]:
    """按顺序写入页面，返回 PDF 和同目录的 .manifest.json 路径。

    pages 的每项是 (页面 ID, 正文)，正文应为不带标记前缀的单行 ASCII。
    无效配置抛出 ValueError。任一目标文件已存在时抛出 FileExistsError。
    """
    pdf_path = Path(output_path)
    if pdf_path.suffix.lower() != ".pdf":
        raise ValueError("输出路径必须以 .pdf 结尾")
    if not isinstance(document_id, str) or not _ID_PATTERN.fullmatch(document_id):
        raise ValueError(f"文档 ID 必须匹配 {_ID_PATTERN.pattern}：{document_id!r}")
    if not pages:
        raise ValueError("页面列表不能为空")

    # Manifest 只由输入构建。先检查全部页面，再绘制 PDF。
    expected_pages: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for page_config in pages:
        if (
            not isinstance(page_config, tuple)
            or len(page_config) != 2
            or not all(isinstance(value, str) for value in page_config)
        ):
            raise ValueError("页面配置必须包含两个字符串：页面 ID 和正文")

        page_id, body = page_config
        if not _ID_PATTERN.fullmatch(page_id):
            raise ValueError(f"页面 ID 必须匹配 {_ID_PATTERN.pattern}：{page_id!r}")
        if page_id in seen_ids:
            raise ValueError(f"重复页面 ID：{page_id}")
        if not body.strip() or not body.isascii() or not body.isprintable():
            raise ValueError(f"页面 {page_id} 的正文必须为非空的单行可打印 ASCII 文本")

        expected_text = f"DOCQA_BODY:{body}"
        lines = (f"{_PAGE_PREFIX}{page_id}", expected_text)
        if any(stringWidth(line, _FONT, _FONT_SIZE) > A4[0] - 2 * _MARGIN for line in lines):
            raise ValueError(f"页面 {page_id} 的标识或正文超出 A4 单行宽度")
        seen_ids.add(page_id)
        expected_pages.append({"page_id": page_id, "expected_text": expected_text})

    manifest = {
        "schema_version": 1,
        "document_id": document_id,
        "page_count": len(expected_pages),
        "pages": expected_pages,
    }
    manifest_text = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    manifest_path = pdf_path.with_suffix(".manifest.json")

    pdf = Canvas(str(pdf_path), pagesize=A4)
    pdf.setTitle(document_id)
    top = A4[1] - _MARGIN
    for page in expected_pages:
        pdf.setFont(_FONT, _FONT_SIZE)
        pdf.drawString(_MARGIN, top, f"{_PAGE_PREFIX}{page['page_id']}")
        pdf.drawString(_MARGIN, top - 18, page["expected_text"])
        pdf.showPage()
    pdf_data = pdf.getpdfdata()

    # 独占创建保护现有文件。写入失败时，只清理本次已创建的文件。
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_file = pdf_path.open("xb")
    manifest_created = False
    try:
        with pdf_file:
            pdf_file.write(pdf_data)
        with manifest_path.open("x", encoding="utf-8", newline="\n") as manifest_file:
            manifest_created = True
            manifest_file.write(manifest_text)
    except OSError:
        if manifest_created:
            manifest_path.unlink(missing_ok=True)
        pdf_path.unlink(missing_ok=True)
        raise

    return pdf_path, manifest_path
