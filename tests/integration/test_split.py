"""验证本机 Stirling PDF 的拆分分组及全部页面的完整性。"""

import json
from collections import Counter
from pathlib import Path
from typing import Never
from zipfile import is_zipfile

import pytest
import requests
from pypdf import PdfReader
from pypdf.errors import ParseError, PdfReadError

from docqa.client import (
    StirlingConnectionError,
    StirlingHttpError,
    StirlingPdfClient,
    StirlingTimeoutError,
)
from docqa.generator import generate_pdf
from docqa.oracle import validate_pdf
from docqa.split_zip import read_split_zip

_ENDPOINT = "/api/v1/general/split-pages"
_FILE_FIELD = "fileInput"
_PAGE_MARKER = "DOCQA_PAGE_ID:"
_ZIP_TYPES = {"application/zip", "application/octet-stream"}
_ORACLE_PASS = dict.fromkeys(("file_validity", "page_count", "page_identity", "page_order", "content"), "PASS")

# 输入文件、页面 ID 前缀、输入页数、请求切分点和预期各组页数。
_CASES = {
    "SPLIT-001": ("A.pdf", "A", 1, "all", (1,)),
    "SPLIT-002": ("A.pdf", "A", 4, "all", (1, 1, 1, 1)),
    "SPLIT-003": ("A.pdf", "A", 6, "2,4", (2, 2, 2)),
    "SPLIT-004": ("A.pdf", "A", 5, "2", (2, 3)),
    "SPLIT-005": ("A.pdf", "A", 6, "1,5", (1, 4, 1)),
    "SPLIT-006": ("中文拆分样本.pdf", "ZH", 3, "all", (1, 1, 1)),
}


def _write_json(path: Path, data: object) -> None:
    """以 UTF-8 写入一项拆分证据。"""
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _fail(case_dir: Path, stage: str, detail: str) -> Never:
    """保留失败位置，并在 Pytest 中指向该用例的证据目录。"""
    _write_json(case_dir / "failure.json", {"stage": stage, "detail": detail})
    pytest.fail(f"{case_dir.name} {stage} 失败（{detail}）；证据 {case_dir}", pytrace=False)


def _save_response(case_dir: Path, response: requests.Response) -> Path:
    """保留原始响应和文件相关元数据。"""
    body_path = case_dir / "response.bin"
    body_path.write_bytes(response.content)
    _write_json(case_dir / "response.json", {
        "status_code": response.status_code,
        "url": response.url,
        "headers": {
            name: response.headers[name]
            for name in ("Content-Type", "Content-Length", "Content-Disposition", "Content-Encoding")
            if name in response.headers
        },
        "request_content_type": (
            response.request.headers.get("Content-Type") if response.request is not None else None
        ),
        "body_bytes": len(response.content),
    })
    return body_path


def _write_expected_groups(
    case_dir: Path, pages: list[tuple[str, str]], group_sizes: tuple[int, ...]
) -> dict[tuple[str, ...], Path]:
    """按固定组大小保存独立 Manifest，并返回用于查找的分组索引。"""
    if sum(group_sizes) != len(pages) or not group_sizes or min(group_sizes) < 1:
        _fail(case_dir, "test_configuration", "预期分组页数与输入配置不一致")
    expected_dir = case_dir / "expected"
    expected_dir.mkdir()
    groups: dict[tuple[str, ...], Path] = {}
    group_list = []
    start = 0
    for index, size in enumerate(group_sizes, start=1):
        group_id = f"part-{index:03d}"
        part = pages[start:start + size]
        start += size
        page_ids = [page_id for page_id, _ in part]
        manifest = expected_dir / f"{group_id}.json"
        _write_json(manifest, {
            "schema_version": 1,
            "document_id": f"{case_dir.name}-{group_id}",
            "page_count": size,
            "pages": [{"page_id": page_id, "expected_text": f"DOCQA_BODY:{body}"} for page_id, body in part],
        })
        groups[tuple(sorted(page_ids))] = manifest
        group_list.append({
            "part": group_id, "page_ids": page_ids, "page_count": size,
            "manifest": manifest.relative_to(case_dir).as_posix(),
        })

    expected_ids = [page_id for page_id, _ in pages]
    _write_json(case_dir / "expected-groups.json", {
        "expected_pdf_count": len(group_list),
        "expected_page_count": len(expected_ids),
        "expected_page_ids": expected_ids,
        "expected_page_id_counts": dict(Counter(expected_ids)),
        "groups": group_list,
    })
    return groups


def _read_page_ids(path: Path) -> list[str | None]:
    """按实际物理页序读取标识，仅用于找分组和统计实际页面。"""
    page_ids: list[str | None] = []
    with path.open("rb") as stream:
        for page in PdfReader(stream, strict=True).pages:
            markers = [
                line.removeprefix(_PAGE_MARKER)
                for line in page.extract_text().splitlines()
                if line.startswith(_PAGE_MARKER)
            ]
            page_ids.append(markers[0] if len(markers) == 1 and markers[0] else None)
    return page_ids


def _check_outputs(
    case_dir: Path, members: list[tuple[str, bytes]], expected_groups: dict[tuple[str, ...], Path],
    expected_ids: list[str],
) -> dict:
    """匹配原始预期分组，保存每份 Oracle 结果及全局页数和计数。"""
    output_dir = case_dir / "outputs"
    output_dir.mkdir()
    remaining = expected_groups.copy()
    outputs: list[dict] = []
    all_actual_ids: list[str | None] = []

    for index, (name, body) in enumerate(members, start=1):
        # 磁盘名由测试生成；ZIP 成员名只用于证据追踪。
        pdf = output_dir / f"actual-{index:03d}.pdf"
        pdf.write_bytes(body)
        record = {
            "zip_member": name, "file": pdf.relative_to(case_dir).as_posix(),
            "page_ids": None, "matched_part": None, "oracle_json": None, "oracle_passed": False,
        }
        outputs.append(record)
        try:
            if not body.startswith(b"%PDF-"):
                raise ValueError("缺少 %PDF- 文件头")
            actual_ids = _read_page_ids(pdf)
        except (OSError, ParseError, PdfReadError, ValueError) as exc:
            record["error"] = f"PDF 无法读取：{exc}"
            continue

        record["page_ids"] = actual_ids
        all_actual_ids.extend(actual_ids)
        if None in actual_ids:
            numbers = [i for i, page_id in enumerate(actual_ids, start=1) if page_id is None]
            record["error"] = f"无法唯一识别这些页的标识：{numbers}"
            continue

        # 只按页标识匹配成员集合；原始 Manifest 的页序交由 Oracle 校验。
        key = tuple(sorted(page_id for page_id in actual_ids if page_id is not None))
        manifest = remaining.pop(key, None)
        if manifest is None:
            record["error"] = "分组重复" if key in expected_groups else "无对应的预期分组"
            continue

        oracle_path = pdf.with_suffix(".oracle-result.json")
        result = validate_pdf(pdf, manifest)
        _write_json(oracle_path, result)
        record["matched_part"] = manifest.stem
        record["oracle_json"] = oracle_path.relative_to(case_dir).as_posix()
        record["oracle_passed"] = result["passed"] is True and result["checks"] == _ORACLE_PASS

    expected_counts = Counter(expected_ids)
    actual_counts = Counter(page_id for page_id in all_actual_ids if page_id is not None)
    actual_pdf_count = sum(record["page_ids"] is not None for record in outputs)
    all_readable = actual_pdf_count == len(members)
    checks = {
        "pdf_file_count": all_readable and actual_pdf_count == len(expected_groups),
        "all_members_are_pdfs": all_readable,
        "total_page_count": all_readable and len(all_actual_ids) == len(expected_ids),
        "page_id_counts": all_readable and None not in all_actual_ids and actual_counts == expected_counts,
        "groups_one_to_one": not remaining and all(record["matched_part"] for record in outputs),
        "per_file_oracle": all(record["oracle_passed"] for record in outputs),
    }
    return {
        "passed": all(checks.values()),
        "checks": {name: "PASS" if passed else "FAIL" for name, passed in checks.items()},
        "expected_pdf_count": len(expected_groups),
        "zip_member_count": len(members),
        "actual_pdf_count": actual_pdf_count,
        "expected_page_count": len(expected_ids),
        "actual_page_count": len(all_actual_ids) if all_readable else None,
        "expected_page_id_counts": dict(expected_counts),
        "actual_page_id_counts": dict(actual_counts),
        "missing_page_id_counts": dict(expected_counts - actual_counts),
        "duplicate_page_id_counts": {page_id: count for page_id, count in actual_counts.items() if count > 1},
        "unexpected_page_id_counts": {page_id: count for page_id, count in actual_counts.items() if page_id not in expected_counts},
        "unmatched_parts": [manifest.stem for manifest in remaining.values()],
        "outputs": outputs,
    }


@pytest.mark.parametrize("case_id", tuple(_CASES))
def test_split_pdf(
    case_id: str, split_evidence_dir: Path, stirling_client: StirlingPdfClient, stirling_url: str
) -> None:
    """生成可校验的独立预期，执行真实拆分并检查所有页。"""
    case_dir = split_evidence_dir / case_id
    case_dir.mkdir()
    filename, prefix, page_count, page_numbers, group_sizes = _CASES[case_id]
    page_ids = [f"{prefix}{index:03d}" for index in range(1, page_count + 1)]
    pages = [(page_id, f"{page_id}-CONTENT") for page_id in page_ids]
    source, input_manifest = generate_pdf(case_dir / "input" / filename, case_id, pages)
    input_result = validate_pdf(source, input_manifest)
    _write_json(case_dir / "input-oracle-result.json", input_result)
    if input_result["passed"] is not True:
        _fail(case_dir, "input_pdf", str(input_result["errors"]))

    expected_groups = _write_expected_groups(case_dir, pages, group_sizes)
    form = {"pageNumbers": page_numbers}
    _write_json(case_dir / "request.json", {
        "method": "POST", "url": stirling_url + _ENDPOINT,
        "content_type": "multipart/form-data", "file_field": _FILE_FIELD,
        "file": source.relative_to(case_dir).as_posix(), "form": form,
    })
    try:
        response = stirling_client.post_files(_ENDPOINT, [source], _FILE_FIELD, data=form)
    except StirlingHttpError as exc:
        cause = exc.__cause__
        if isinstance(cause, requests.HTTPError) and cause.response is not None:
            _save_response(case_dir, cause.response)
        _fail(case_dir, "http_status", f"预期 HTTP 200，实际 HTTP {exc.status_code}")
    except (StirlingConnectionError, StirlingTimeoutError) as exc:
        _fail(case_dir, "communication", f"{type(exc).__name__}: {exc}")

    body = _save_response(case_dir, response)
    if response.status_code != 200:
        _fail(case_dir, "http_status", f"预期 HTTP 200，实际 HTTP {response.status_code}")
    content_type = response.headers.get("Content-Type")
    if not is_zipfile(body):
        if response.content.startswith(b"%PDF-"):
            expected = (
                "单页 all 的阶段 01 实测为包含一份 PDF 的 ZIP"
                if case_id == "SPLIT-001" else f"本场景预期 {len(expected_groups)} 份 PDF"
            )
            _fail(case_dir, "response_format", f"{expected}，本次收到裸 PDF（{content_type!r}）")
        _fail(case_dir, "response_format", f"响应未识别为 ZIP（Content-Type 为 {content_type!r}）")

    archive = body.rename(case_dir / "response.zip")
    media_type = content_type.split(";", 1)[0].strip().lower() if content_type is not None else None
    if media_type not in _ZIP_TYPES:
        _fail(case_dir, "response_media_type", f"ZIP 响应的 Content-Type 为 {content_type!r}")
    try:
        members = read_split_zip(archive)
    except ValueError as exc:
        _fail(case_dir, "zip_members", str(exc))

    _write_json(case_dir / "zip-members.json", [
        {"index": index, "name": name, "bytes": len(content)}
        for index, (name, content) in enumerate(members, start=1)
    ])
    report = _check_outputs(case_dir, members, expected_groups, page_ids)
    _write_json(case_dir / "global-check.json", report)
    if report["passed"] is not True:
        failed_checks = [name for name, result in report["checks"].items() if result == "FAIL"]
        _fail(case_dir, "global_integrity", f"检查未通过：{failed_checks}，详见 global-check.json")
