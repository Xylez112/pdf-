"""验证 Stirling PDF 批量旋转后各页角度与语义。"""

from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter

from docqa.client import StirlingPdfClient
from docqa.rotation import check_rotation, expected_rotations
from phase09_evidence import (
    make_input,
    post_and_record,
    record_oracle,
    require_oracle_pass,
    require_pdf_response,
    write_json,
    write_manifest,
)

_ENDPOINT = "/api/v1/general/rotate-pdf"
_PAGE_IDS = ("R001", "R002", "R003")


@pytest.mark.parametrize(
    ("case_id", "initial", "requested"),
    [
        pytest.param("ROT-001", 0, 0, id="ROT-001"),
        pytest.param("ROT-002", 0, 90, id="ROT-002"),
        pytest.param("ROT-003", 0, 180, id="ROT-003"),
        pytest.param("ROT-004", 0, 270, id="ROT-004"),
        pytest.param("ROT-005", 90, 270, id="ROT-005"),
    ],
)
def test_rotate_pdf(
    case_id: str, initial: int, requested: int,
    phase09_evidence_dir: Path, stirling_client: StirlingPdfClient, stirling_url: str,
) -> None:
    case_dir = phase09_evidence_dir / case_id
    case_dir.mkdir()
    input_pdf, input_manifest = make_input(case_dir, "unrotated" if initial else "input", _PAGE_IDS)
    if initial:
        # pypdf 只用来制造预旋转输入。最终输出来自真实接口。
        with input_pdf.open("rb") as stream:
            writer = PdfWriter()
            writer.clone_document_from_reader(PdfReader(stream, strict=True))
            for page in writer.pages:
                page.rotate(initial)
            input_pdf = case_dir / "input.pdf"
            writer.write(input_pdf)

    initial_angles = [initial] * len(_PAGE_IDS)
    final_angles = expected_rotations(initial_angles, requested)
    write_json(case_dir / "rotation-expected.json", {
        "requested_degrees": requested,
        "pages": [
            {"page_id": page_id, "initial_degrees": original, "expected_degrees": expected}
            for page_id, original, expected in zip(_PAGE_IDS, initial_angles, final_angles, strict=True)
        ],
    })
    final_manifest = write_manifest(case_dir / "expected.manifest.json", case_id, _PAGE_IDS)
    input_oracle = record_oracle(input_pdf, input_manifest)
    input_rotation = check_rotation(input_pdf, initial_angles)
    write_json(case_dir / "input-rotation.json", input_rotation)
    require_oracle_pass(input_pdf, input_oracle)
    assert input_rotation["passed"] is True, f"输入旋转角度不符，见 {case_dir / 'input-rotation.json'}"

    response, body = post_and_record(
        case_dir, stirling_client, stirling_url, _ENDPOINT, [input_pdf], {"angle": str(requested)}
    )
    require_pdf_response(response, body)
    output_oracle = record_oracle(body, final_manifest)
    output_rotation = check_rotation(body, final_angles)
    write_json(case_dir / "output-rotation.json", output_rotation)
    require_oracle_pass(body, output_oracle)
    assert output_rotation["passed"] is True, (
        f"{case_id} 有效旋转角度不符合独立预期，见 {case_dir / 'output-rotation.json'}"
    )
