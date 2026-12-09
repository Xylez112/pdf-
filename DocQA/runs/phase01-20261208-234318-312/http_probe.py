"""阶段 01 本地 HTTP 诊断。仅在本目录保存请求和响应证据。"""

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pymupdf
import requests

RUN = Path(__file__).resolve().parent
PROJECT = RUN.parent.parent
LOCAL_URL = "http://localhost:8080/api/v1/general"
CHINA_TZ = timezone(timedelta(hours=8))


def write_json(path: Path, data: dict) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def probe(
    session: requests.Session,
    case: str,
    endpoint: str,
    fields: list[tuple[str, str]],
    files: list[Path],
) -> None:
    """保存实际发送的请求信息及原始响应体，不重复保存样本内容。"""
    form_files = []
    file_info = []
    for path in files:
        data = path.read_bytes()
        form_files.append(("fileInput", (path.name, data, "application/pdf")))
        file_info.append({
            "field": "fileInput",
            "path": path.relative_to(PROJECT).as_posix(),
            "content_type": "application/pdf",
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        })

    request = requests.Request(
        "POST", f"{LOCAL_URL}/{endpoint}", data=fields, files=form_files,
        headers={"Accept-Encoding": "identity"},
    )
    prepared = session.prepare_request(request)
    write_json(RUN / f"{case}.request.json", {
        "sent_at": datetime.now(CHINA_TZ).isoformat(timespec="seconds"),
        "method": prepared.method,
        "url": prepared.url,
        "headers": dict(prepared.headers),
        "fields": fields,
        "files": file_info,
        "encoded_body_sha256": hashlib.sha256(prepared.body).hexdigest(),
    })

    with session.send(prepared, timeout=(5, 30), allow_redirects=False) as response:
        body = response.content
        mime = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
        suffix = {"application/pdf": "pdf", "application/zip": "zip",
                  "application/json": "json"}.get(mime, "bin")
        body_path = RUN / f"{case}.body.{suffix}"
        with body_path.open("xb") as stream:
            stream.write(body)
        write_json(RUN / f"{case}.response.json", {
            "status": response.status_code,
            "reason": response.reason,
            "headers": dict(response.headers),
            "body_file": body_path.name,
            "bytes": len(body),
            "sha256": hashlib.sha256(body).hexdigest(),
        })
        print(f"{case}: HTTP {response.status_code} {mime} ({len(body)} bytes)", flush=True)


def main() -> None:
    samples = [PROJECT / "samples" / name for name in ("1.pdf", "2.pdf")]
    split_input = RUN / "split-input-2-pages.pdf"
    # 仅为区分单份 PDF 和多份结果的响应格式，独立制备两页临时输入。
    with pymupdf.open() as document:
        for page_number in (1, 2):
            document.new_page().insert_text((72, 72), f"Split probe page {page_number}")
        with split_input.open("xb") as stream:
            stream.write(document.tobytes())

    base_fields = [("sortType", "orderProvided"), ("generateToc", "false")]
    with requests.Session() as session:
        session.trust_env = False
        probe(session, "merge-ok", "merge-pdfs", base_fields + [("removeCertSign", "true")], samples)
        probe(session, "merge-invalid-bool", "merge-pdfs",
              base_fields + [("removeCertSign", "turse")], samples)
        probe(session, "split-one-page", "split-pages", [("pageNumbers", "all")], [samples[0]])
        probe(session, "split-two-pages", "split-pages", [("pageNumbers", "all")], [split_input])


if __name__ == "__main__":
    main()
