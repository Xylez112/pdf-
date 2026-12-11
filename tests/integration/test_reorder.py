"""验证 Stirling PDF 页面选择、重排、去重和逆序。"""

from pathlib import Path

import pytest

from docqa.client import StirlingPdfClient
from phase09_evidence import (
    make_input,
    post_and_record,
    record_oracle,
    require_oracle_pass,
    require_pdf_response,
    write_manifest,
)

_ENDPOINT = "/api/v1/general/rearrange-pages"
_PAGE_IDS = ("A001", "A002", "A003", "A004", "A005")


@pytest.mark.parametrize(
    ("case_id", "form", "expected_ids"),
    [
        pytest.param(
            "REORDER-001", {"customMode": "CUSTOM", "pageNumbers": "3,1,2"},
            ("A003", "A001", "A002"), id="REORDER-001",
        ),
        pytest.param(
            "REORDER-002", {"customMode": "REVERSE_ORDER"},
            ("A005", "A004", "A003", "A002", "A001"), id="REORDER-002",
        ),
        pytest.param(
            "REORDER-003", {"customMode": "CUSTOM", "pageNumbers": "2,4"},
            ("A002", "A004"), id="REORDER-003",
        ),
        pytest.param(
            "REORDER-004", {"customMode": "CUSTOM", "pageNumbers": "3,1,3,2"},
            ("A003", "A001", "A002"), id="REORDER-004",
        ),
        pytest.param(
            "REORDER-005", {"customMode": "CUSTOM", "pageNumbers": "all"},
            _PAGE_IDS, id="REORDER-005",
        ),
    ],
)
def test_reorder_pdf(
    case_id: str, form: dict[str, str], expected_ids: tuple[str, ...],
    phase09_evidence_dir: Path, stirling_client: StirlingPdfClient, stirling_url: str,
) -> None:
    case_dir = phase09_evidence_dir / case_id
    case_dir.mkdir()
    input_pdf, input_manifest = make_input(case_dir, "input", _PAGE_IDS)
    final_manifest = write_manifest(case_dir / "expected.manifest.json", case_id, expected_ids)
    require_oracle_pass(input_pdf, record_oracle(input_pdf, input_manifest))

    response, body = post_and_record(
        case_dir, stirling_client, stirling_url, _ENDPOINT, [input_pdf], form
    )
    require_pdf_response(response, body)
    require_oracle_pass(body, record_oracle(body, final_manifest))
