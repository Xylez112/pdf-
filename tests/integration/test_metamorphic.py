"""用本机 Stirling PDF 验证拆分重建、合并结合律和分组重排。"""

import json
from collections import Counter
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from zipfile import is_zipfile

import pytest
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

_MERGE = "/api/v1/general/merge-pdfs"
_SPLIT = "/api/v1/general/split-pages"
_MERGE_FORM = {"sortType": "orderProvided", "removeCertSign": "true", "generateToc": "false"}
_PAGE_MARKER = "DOCQA_PAGE_ID:"
_ORACLE_PASS = dict.fromkeys(
    ("file_validity", "page_count", "page_identity", "page_order", "content"), "PASS"
)


def _write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


@contextmanager
def _case(
    root: Path, relation_id: str, url: str, source: str, follow_up: str
) -> Iterator[tuple[Path, dict]]:
    """用例提前退出时也写出已经执行的步骤及证据路径。"""
    case_dir = root / relation_id
    case_dir.mkdir()
    (case_dir / "expected").mkdir()
    report = {
        "relation_id": relation_id,
        "base_url": url,
        "source_test": source,
        "follow_up_test": follow_up,
        "inputs": {},
        "expected": {},
        "operations": [],
        "actual": {},
        "checks": {"relation": "NOT_CHECKED"},
        "passed": False,
    }
    try:
        yield case_dir, report
    except pytest.fail.Exception as exc:
        report["failure"] = str(exc)
        raise
    except Exception as exc:
        report["failure"] = f"[test_configuration_or_code] {exc!r}"
        raise
    finally:
        report["request_attempt_count"] = len(report["operations"])
        report["http_response_count"] = sum("status_code" in op for op in report["operations"])
        _write_json(case_dir / "relation-result.json", report)


def _ids(prefix: str, count: int) -> tuple[str, ...]:
    return tuple(f"{prefix}{number:03d}" for number in range(1, count + 1))


def _record_oracle(case_dir: Path, pdf: Path, manifest: Path) -> dict:
    result = validate_pdf(pdf, manifest)
    oracle_path = pdf.with_suffix(".oracle-result.json")
    _write_json(oracle_path, result)
    return {
        "file": pdf.relative_to(case_dir).as_posix(),
        "manifest": manifest.relative_to(case_dir).as_posix(),
        "oracle": oracle_path.relative_to(case_dir).as_posix(),
        "page_ids": result["actual_page_ids"],
        "page_count": result["actual_page_count"],
        "checks": result["checks"],
        "passed": result["passed"] is True and result["checks"] == _ORACLE_PASS,
    }


def _make_input(
    case_dir: Path, report: dict, name: str, page_ids: tuple[str, ...]
) -> tuple[Path, Path]:
    pdf, manifest = generate_pdf(
        case_dir / "inputs" / f"{name}.pdf", name,
        [(page_id, f"{page_id}-CONTENT") for page_id in page_ids],
    )
    record = _record_oracle(case_dir, pdf, manifest)
    report["inputs"][name] = record
    if not record["passed"]:
        pytest.fail(f"[input_pdf] {case_dir / record['oracle']}", pytrace=False)
    return pdf, manifest


def _expect(case_dir: Path, report: dict, name: str, page_ids: tuple[str, ...]) -> Path:
    """只从固定页面配置和操作规则生成预期。"""
    path = case_dir / "expected" / f"{name}.manifest.json"
    _write_json(path, {
        "schema_version": 1,
        "document_id": name,
        "page_count": len(page_ids),
        "pages": [
            {"page_id": page_id, "expected_text": f"DOCQA_BODY:{page_id}-CONTENT"}
            for page_id in page_ids
        ],
    })
    report["expected"][name] = {
        "manifest": path.relative_to(case_dir).as_posix(), "page_ids": page_ids,
    }
    return path


def _expect_groups(
    case_dir: Path, report: dict, page_ids: tuple[str, ...], sizes: tuple[int, ...]
) -> list[Path]:
    if not sizes or min(sizes) < 1 or sum(sizes) != len(page_ids):
        raise ValueError("分组大小必须为正且合计与源页数一致")
    manifests = []
    start = 0
    for index, size in enumerate(sizes, start=1):
        manifests.append(_expect(case_dir, report, f"P{index:02d}", page_ids[start:start + size]))
        start += size
    return manifests


def _post(
    case_dir: Path, report: dict, step: str, client: StirlingPdfClient,
    endpoint: str, files: Sequence[Path], form: dict[str, str],
    output_name: str, media_types: tuple[str, ...],
) -> Path:
    """保存请求及收到的正文，再检查响应状态与媒体类型。"""
    step_dir = case_dir / step
    step_dir.mkdir(parents=True)
    request_path = step_dir / "request.json"
    _write_json(request_path, {
        "method": "POST",
        "url": report["base_url"] + endpoint,
        "content_type": "multipart/form-data",
        "file_field": "fileInput",
        "upload_order": [file.relative_to(case_dir).as_posix() for file in files],
        "form": form,
    })
    operation: dict[str, str | int] = {
        "step": step, "request": request_path.relative_to(case_dir).as_posix(),
    }
    report["operations"].append(operation)
    try:
        response = client.post_files(endpoint, files, field_name="fileInput", data=form)
    except StirlingHttpError as exc:
        response = getattr(exc.__cause__, "response", None)
        if response is None:
            pytest.fail(f"[http_status] {step} {exc}", pytrace=False)
    except (StirlingConnectionError, StirlingTimeoutError) as exc:
        pytest.fail(f"[transport] {step} {type(exc).__name__}: {exc}", pytrace=False)

    media = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
    expected_envelope = response.status_code == 200 and media in media_types
    body_path = step_dir / (output_name if expected_envelope else "response.bin")
    body_path.write_bytes(response.content)
    response_path = step_dir / "response.json"
    _write_json(response_path, {
        "status_code": response.status_code,
        "url": response.url,
        "request_method": response.request.method if response.request is not None else None,
        "headers": {
            name: response.headers[name]
            for name in ("Content-Type", "Content-Length", "Content-Disposition", "Content-Encoding")
            if name in response.headers
        },
        "request_content_type": (
            response.request.headers.get("Content-Type") if response.request is not None else None
        ),
        "body_bytes": len(response.content),
        "body": body_path.relative_to(case_dir).as_posix(),
    })
    operation.update(
        status_code=response.status_code, media_type=media,
        response=response_path.relative_to(case_dir).as_posix(),
        body=body_path.relative_to(case_dir).as_posix(),
    )
    if response.status_code != 200:
        pytest.fail(f"[http_status] {step} HTTP {response.status_code}，见 {response_path}", pytrace=False)
    if media not in media_types:
        pytest.fail(f"[response_format] {step} 媒体类型 {media!r}，见 {response_path}", pytrace=False)
    return body_path


def _merge(
    case_dir: Path, report: dict, client: StirlingPdfClient, step: str,
    files: Sequence[Path], manifest: Path, name: str, *, intermediate: bool = False,
) -> Path:
    pdf = _post(case_dir, report, step, client, _MERGE, files, _MERGE_FORM, name, ("application/pdf",))
    with pdf.open("rb") as stream:
        if stream.read(5) != b"%PDF-":
            pytest.fail(f"[response_format] 缺少 PDF 文件头，见 {pdf}", pytrace=False)
    record = _record_oracle(case_dir, pdf, manifest)
    report["actual"][step] = record
    if not record["passed"]:
        category = "intermediate_pdf" if intermediate else "final_pdf"
        pytest.fail(f"[{category}] {case_dir / record['oracle']}", pytrace=False)
    return pdf


def _read_part_ids(pdf: Path) -> list[str | None]:
    """实际标识仅用于查找分组。Oracle 仍检查匹配分组的完整语义。"""
    actual = []
    with pdf.open("rb") as stream:
        if stream.read(5) != b"%PDF-":
            raise ValueError("缺少 PDF 文件头")
        stream.seek(0)
        for page in PdfReader(stream, strict=True).pages:
            markers = [
                line.removeprefix(_PAGE_MARKER) for line in page.extract_text().splitlines()
                if line.startswith(_PAGE_MARKER)
            ]
            actual.append(markers[0] if len(markers) == 1 and markers[0] else None)
    return actual


def _split(
    case_dir: Path, report: dict, client: StirlingPdfClient,
    source: Path, page_numbers: str, manifests: list[Path],
) -> list[Path]:
    """校验全部拆分产物，按预期分组顺序返回实际分片路径。"""
    groups = [
        tuple(page["page_id"] for page in json.loads(manifest.read_text(encoding="utf-8"))["pages"])
        for manifest in manifests
    ]
    pending = {tuple(sorted(ids)): i for i, ids in enumerate(groups)}
    expected_counts = Counter(page_id for ids in groups for page_id in ids)
    archive = _post(
        case_dir, report, "split", client, _SPLIT, [source], {"pageNumbers": page_numbers},
        "parts.zip", ("application/zip", "application/octet-stream"),
    )
    if not is_zipfile(archive):
        pytest.fail(f"[response_format] 正文不是 ZIP，见 {archive}", pytrace=False)
    try:
        members = read_split_zip(archive)
    except ValueError as exc:
        pytest.fail(f"[zip_parse] {exc}，见 {archive}", pytrace=False)

    part_dir = archive.parent / "parts"
    part_dir.mkdir()
    outputs: list[dict] = []
    matched: dict[int, Path] = {}
    actual_ids: list[str | None] = []
    for index, (member_name, content) in enumerate(members, start=1):
        # ZIP 文件名只用于证据记录。实际落盘名由测试生成。
        pdf = part_dir / f"part-{index:02d}.pdf"
        pdf.write_bytes(content)
        record = {
            "zip_member": member_name, "file": pdf.relative_to(case_dir).as_posix(),
            "bytes": len(content), "passed": False,
        }
        outputs.append(record)
        try:
            ids = _read_part_ids(pdf)
        except (OSError, ParseError, PdfReadError, ValueError) as exc:
            record["error"] = f"无法读取 PDF：{exc}"
            continue
        record["page_ids"] = ids
        actual_ids.extend(ids)
        if None in ids:
            record["error"] = "有页面缺少唯一标识"
            continue
        # 匹配时忽略组内顺序，组内实际顺序和正文由 Oracle 核对。
        group_index = pending.pop(tuple(sorted(page_id for page_id in ids if page_id is not None)), None)
        if group_index is None:
            record["error"] = "无对应预期分组，或该分组已匹配"
            continue
        matched[group_index] = pdf
        record.update(_record_oracle(case_dir, pdf, manifests[group_index]))

    readable_count = sum("page_ids" in item for item in outputs)
    actual_counts = Counter(page_id for page_id in actual_ids if page_id is not None)
    all_readable = readable_count == len(members)
    checks = {
        "pdf_count": all_readable and readable_count == len(manifests),
        "groups_one_to_one": not pending and len(matched) == len(manifests) == len(members),
        "total_page_count": all_readable and len(actual_ids) == expected_counts.total(),
        "page_id_counts": all_readable and None not in actual_ids and actual_counts == expected_counts,
        "per_file_oracle": all(item["passed"] for item in outputs),
    }
    ordered_parts = [matched[index] for index in sorted(matched)]
    check_path = archive.parent / "split-check.json"
    check_status = {name: "PASS" if passed else "FAIL" for name, passed in checks.items()}
    _write_json(check_path, {
        "passed": all(checks.values()), "checks": check_status,
        "expected_pdf_count": len(manifests), "actual_pdf_count": readable_count,
        "expected_page_count": expected_counts.total(),
        "actual_page_count": len(actual_ids) if all_readable else None,
        "expected_page_id_counts": dict(expected_counts), "actual_page_id_counts": dict(actual_counts),
        "unmatched_manifests": [manifests[i].relative_to(case_dir).as_posix() for i in pending.values()],
        "outputs": outputs,
        "original_group_order": [pdf.relative_to(case_dir).as_posix() for pdf in ordered_parts],
    })
    report["actual"]["split"] = {
        "check": check_path.relative_to(case_dir).as_posix(), "checks": check_status,
    }
    if not all(checks.values()):
        pytest.fail(f"[intermediate_pdf] 拆分检查失败 {check_status}，见 {check_path}", pytrace=False)
    return ordered_parts


def _finish(report: dict, **checks: bool) -> None:
    report["checks"] = {name: "PASS" if passed else "FAIL" for name, passed in checks.items()}
    report["passed"] = all(checks.values())
    if not report["passed"]:
        pytest.fail(f"[relation] {report['relation_id']} {report['checks']}", pytrace=False)


@pytest.mark.parametrize(
    ("relation_id", "prefix", "page_ids", "page_numbers", "sizes"),
    [
        pytest.param("MR-001", "A", _ids("A", 12), "all", (1,) * 12, id="MR-001"),
        pytest.param("MR-002", "B", _ids("B", 6), "1,5", (1, 4, 1), id="MR-002"),
    ],
)
def test_split_then_rebuild(
    relation_id: str, prefix: str, page_ids: tuple[str, ...], page_numbers: str, sizes: tuple[int, ...],
    metamorphic_evidence_dir: Path, stirling_client: StirlingPdfClient, stirling_url: str,
) -> None:
    """逐页和不等长拆分的实际分片，按预期分组顺序重建原文。"""
    with _case(
        metamorphic_evidence_dir, relation_id, stirling_url,
        f"读取源文档 {prefix}.pdf", "拆分源文档 → 按原分组顺序合并",
    ) as (case_dir, report):
        source, original = _make_input(case_dir, report, prefix, page_ids)
        group_manifests = _expect_groups(case_dir, report, page_ids, sizes)
        report["expected"]["rebuilt"] = {
            "manifest": original.relative_to(case_dir).as_posix(), "page_ids": page_ids,
        }
        parts = _split(case_dir, report, stirling_client, source, page_numbers, group_manifests)
        _merge(case_dir, report, stirling_client, "merge", parts, original, "rebuilt.pdf")

        before, after = report["inputs"][prefix], report["actual"]["merge"]
        _finish(
            report, same_page_count=before["page_count"] == after["page_count"],
            same_id_counts=Counter(before["page_ids"]) == Counter(after["page_ids"]),
            same_page_order=before["page_ids"] == after["page_ids"],
            expected_text_preserved=before["checks"]["content"] == after["checks"]["content"] == "PASS",
        )


def test_merge_associativity(
    metamorphic_evidence_dir: Path, stirling_client: StirlingPdfClient, stirling_url: str,
) -> None:
    """两种合并次序的每个产物独立校验，最后比较实际页序。"""
    with _case(
        metamorphic_evidence_dir, "MR-003", stirling_url,
        "合并 A 与 B → 合并 AB 与 C", "合并 B 与 C → 合并 A 与 BC",
    ) as (case_dir, report):
        a_ids, b_ids, c_ids = _ids("A", 2), _ids("B", 2), _ids("C", 3)
        a, _ = _make_input(case_dir, report, "A", a_ids)
        b, _ = _make_input(case_dir, report, "B", b_ids)
        c, _ = _make_input(case_dir, report, "C", c_ids)
        expected_ab = _expect(case_dir, report, "AB", a_ids + b_ids)
        expected_bc = _expect(case_dir, report, "BC", b_ids + c_ids)
        final = _expect(case_dir, report, "ABC", a_ids + b_ids + c_ids)

        ab = _merge(case_dir, report, stirling_client, "left/ab", [a, b], expected_ab, "AB.pdf", intermediate=True)
        _merge(case_dir, report, stirling_client, "left/final", [ab, c], final, "Left.pdf")
        bc = _merge(case_dir, report, stirling_client, "right/bc", [b, c], expected_bc, "BC.pdf", intermediate=True)
        _merge(case_dir, report, stirling_client, "right/final", [a, bc], final, "Right.pdf")

        left, right = report["actual"]["left/final"], report["actual"]["right/final"]
        _finish(
            report, same_page_count=left["page_count"] == right["page_count"],
            same_page_order=left["page_ids"] == right["page_ids"],
            common_expected_text=left["checks"]["content"] == right["checks"]["content"] == "PASS",
            both_match_final_manifest=left["passed"] and right["passed"],
        )


def test_merge_reordered_parts(
    metamorphic_evidence_dir: Path, stirling_client: StirlingPdfClient, stirling_url: str,
) -> None:
    """改变分组上传顺序，核对响应的整体顺序和分组内顺序。"""
    with _case(
        metamorphic_evidence_dir, "MR-004", stirling_url,
        "拆分 D → 合并 P1、P2、P3", "复用同次拆分的分片 → 合并 P3、P1、P2",
    ) as (case_dir, report):
        page_ids = _ids("D", 6)
        source, _ = _make_input(case_dir, report, "D", page_ids)
        groups = _expect_groups(case_dir, report, page_ids, (2, 2, 2))
        original = _expect(case_dir, report, "ORIGINAL", page_ids)
        changed = _expect(case_dir, report, "CHANGED", page_ids[4:] + page_ids[:4])

        p1, p2, p3 = _split(case_dir, report, stirling_client, source, "2,4", groups)
        _merge(case_dir, report, stirling_client, "original-order", [p1, p2, p3], original, "Original.pdf")
        _merge(case_dir, report, stirling_client, "changed-order", [p3, p1, p2], changed, "Changed.pdf")

        before, after = report["actual"]["original-order"], report["actual"]["changed-order"]
        original_ids, changed_ids = before["page_ids"], after["page_ids"]
        _finish(
            report, both_six_pages=before["page_count"] == after["page_count"] == 6,
            same_id_counts=Counter(original_ids) == Counter(changed_ids),
            overall_order_changed=original_ids != changed_ids,
            group_order_and_internal_order=changed_ids == original_ids[4:] + original_ids[:4],
            expected_text_preserved=before["checks"]["content"] == after["checks"]["content"] == "PASS",
        )
