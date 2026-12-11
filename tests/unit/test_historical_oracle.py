"""人工故障注入，验证 Oracle 能发现历史用例关注的页序错误。"""

import json
from pathlib import Path

from docqa.generator import generate_pdf
from docqa.oracle import validate_pdf


def test_synthetic_wrong_merge_order(tmp_path: Path) -> None:
    """在页数、身份和正文均正确时，人工调换页序仍应触发失败。"""
    expected_ids = ["C001", "A001", "B001"]
    actual_ids = ["A001", "B001", "C001"]
    manifest = tmp_path / "expected-merged.manifest.json"
    manifest.write_text(json.dumps({
        "schema_version": 1, "document_id": "HIST_EXPECTED", "page_count": 3,
        "pages": [{"page_id": page, "expected_text": f"DOCQA_BODY:{page}-CONTENT"} for page in expected_ids],
    }, indent=2) + "\n", encoding="utf-8")
    wrong_pdf, _ = generate_pdf(
        tmp_path / "synthetic-wrong-order.pdf", "HIST_SYNTHETIC", [(page, f"{page}-CONTENT") for page in actual_ids],
    )
    result = validate_pdf(wrong_pdf, manifest)
    evidence = {
        "experiment": "synthetic_fault_injection", "upstream_issue": 4810,
        "note": "人工故障注入，不是 Stirling PDF 的真实运行缺陷。",
        "output": wrong_pdf.name, "expected_manifest": manifest.name, "oracle": result,
    }
    (tmp_path / "fault-injection-result.json").write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    assert result["passed"] is False
    assert result["checks"] == {
        "file_validity": "PASS", "page_count": "PASS", "page_identity": "PASS", "page_order": "FAIL", "content": "PASS",
    }
    assert result["expected_page_ids"] == expected_ids and result["actual_page_ids"] == actual_ids
