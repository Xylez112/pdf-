"""在不访问网络的情况下检查 Client 传参、错误与资源管理。"""

from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from typing import Any, BinaryIO

import pytest
import requests
from urllib3.exceptions import ReadTimeoutError

from docqa.client import (
    StirlingConnectionError,
    StirlingHttpError,
    StirlingPdfClient,
    StirlingTimeoutError,
)


def _response(status: int = 200, body: bytes = b"ok") -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response.raw = BytesIO(body)
    response.encoding = "utf-8"
    return response


class RecordingSession(requests.Session):
    """保存实际收到的参数，并在请求期间从真实文件句柄读数据。"""

    def __init__(self) -> None:
        super().__init__()
        self.response = _response()
        self.error: requests.RequestException | None = None
        self.calls: list[dict[str, Any]] = []
        self.upload_contents: list[bytes] = []
        self.close_count = 0

    def request(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        self.calls.append({"method": method, "url": url, **kwargs})
        for _, (_, stream, _) in kwargs.get("files") or []:
            self.upload_contents.append(stream.read())
        if self.error is not None:
            raise self.error
        self.response.url = url
        return self.response

    def close(self) -> None:
        self.close_count += 1
        super().close()


@pytest.fixture(autouse=True)
def block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_send(*args: Any, **kwargs: Any) -> None:
        pytest.fail("Client 单元测试不得调用真实网络")

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fail_send)


def test_default_url_and_timeout() -> None:
    session = RecordingSession()
    client = StirlingPdfClient(session=session)

    assert client.request("GET", "/v1/api-docs") is session.response
    assert session.calls[0]["url"] == "http://localhost:8080/v1/api-docs"
    assert session.calls[0]["timeout"] == 30


@pytest.mark.parametrize("endpoint", ["/api/example", "api/example"])
def test_custom_url_keeps_the_base_path(endpoint: str) -> None:
    session = RecordingSession()
    client = StirlingPdfClient("https://stirling.example.test:8443/proxy///", session=session)

    client.request("GET", endpoint)

    assert session.calls[0]["url"] == "https://stirling.example.test:8443/proxy/api/example"


def test_request_passes_parameters_and_overrides_timeout_for_one_call() -> None:
    session = RecordingSession()
    client = StirlingPdfClient(timeout=7, session=session)
    params = [("tag", "A"), ("tag", "B")]
    data = {"mode": "preview"}
    with BytesIO(b"payload") as stream:
        files = [("upload", ("sample.pdf", stream, "application/pdf"))]
        response = client.request("post", "/api/example", params=params, data=data, files=files, timeout=1.5)
        assert not stream.closed
    client.request("GET", "/api/example")

    assert response is session.response
    assert session.calls[0] == {
        "method": "POST",
        "url": "http://localhost:8080/api/example",
        "params": params,
        "data": data,
        "files": files,
        "timeout": 1.5,
        "allow_redirects": False,
    }
    assert session.calls[1]["timeout"] == 7


@pytest.mark.parametrize(
    ("names", "field_name"),
    [(["样本.pdf"], "upload"), (["样本.pdf", "other.pdf"], "documents")],
    ids=["single", "multiple"],
)
def test_post_files_passes_real_handles_in_order_and_closes_them(
    tmp_path: Path, names: list[str], field_name: str
) -> None:
    folder = tmp_path / "中文目录"
    folder.mkdir()
    paths = [folder / name for name in names]
    expected = [f"%PDF-1.4\nexample {index}".encode("ascii") for index in range(len(paths))]
    for path, content in zip(paths, expected, strict=True):
        path.write_bytes(content)

    session = RecordingSession()
    client = StirlingPdfClient(session=session)
    response = client.post_files(
        "/api/example", [str(paths[0]), *paths[1:]], field_name,
        params={"mode": "local"}, data={"option": "yes"}, timeout=3,
    )

    assert response is session.response
    call = session.calls[0]
    assert (call["method"], call["params"], call["data"], call["timeout"]) == (
        "POST", {"mode": "local"}, {"option": "yes"}, 3,
    )
    assert [(field, name, mime) for field, (name, _, mime) in call["files"]] == [
        (field_name, name, "application/pdf") for name in names
    ]
    assert [Path(stream.name) for _, (_, stream, _) in call["files"]] == paths
    assert all(stream.closed for _, (_, stream, _) in call["files"])
    assert session.upload_contents == expected


def test_requests_prepares_multipart_without_following_redirect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = tmp_path / "first.pdf"
    second = tmp_path / "second.pdf"
    first.write_bytes(b"%PDF-1.4\nfirst")
    second.write_bytes(b"%PDF-1.4\nsecond")
    sent: list[requests.PreparedRequest] = []

    def capture_send(
        adapter: requests.adapters.HTTPAdapter, request: requests.PreparedRequest, **kwargs: Any
    ) -> requests.Response:
        sent.append(request)
        response = _response(307)
        response.url = request.url
        response.request = request
        response.headers["Location"] = "https://other.example.test/upload"
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", capture_send)
    with StirlingPdfClient() as client:
        response = client.post_files("/api/example", [first, second], "parts", data={"mode": "test"})

    assert response.status_code == 307
    assert len(sent) == 1
    request = sent[0]
    assert request.url == "http://localhost:8080/api/example"
    mime, separator, boundary = request.headers["Content-Type"].partition("; boundary=")
    assert mime == "multipart/form-data" and separator and boundary
    assert isinstance(request.body, bytes)
    assert request.body.startswith(b"--" + boundary.encode("ascii") + b"\r\n")
    assert request.body.count(b'name="parts"') == 2
    assert request.body.index(b"%PDF-1.4\nfirst") < request.body.index(b"%PDF-1.4\nsecond")
    assert b'name="mode"\r\n\r\ntest\r\n' in request.body


def test_file_handles_close_after_http_failure(tmp_path: Path) -> None:
    path = tmp_path / "sample.pdf"
    path.write_bytes(b"%PDF-1.4\nexample")
    session = RecordingSession()
    session.response = _response(500, b"failed")
    client = StirlingPdfClient(session=session)

    with pytest.raises(StirlingHttpError, match="HTTP 500"):
        client.post_files("/api/example", [path, path], "parts")

    assert all(stream.closed for _, (_, stream, _) in session.calls[0]["files"])


def test_missing_file_reports_path_and_closes_previous_handle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    existing = tmp_path / "exists.pdf"
    existing.write_bytes(b"%PDF-1.4\nexample")
    missing = tmp_path / "missing.pdf"
    original_open = Path.open
    opened: list[BinaryIO] = []

    def track_open(path: Path, mode: str = "r", **kwargs: Any) -> Any:
        stream = original_open(path, mode, **kwargs)
        if path == existing:
            opened.append(stream)
        return stream

    monkeypatch.setattr(Path, "open", track_open)
    session = RecordingSession()
    client = StirlingPdfClient(session=session)

    with pytest.raises(FileNotFoundError, match="上传文件不存在") as error:
        client.post_files("/api/example", [existing, missing], "parts")

    assert Path(error.value.filename) == missing
    assert isinstance(error.value.__cause__, FileNotFoundError)
    assert len(opened) == 1 and opened[0].closed
    assert session.calls == []


def test_directory_cannot_be_uploaded(tmp_path: Path) -> None:
    session = RecordingSession()
    client = StirlingPdfClient(session=session)

    with pytest.raises(IsADirectoryError, match="不能是目录") as error:
        client.post_files("/api/example", [tmp_path], "parts")

    assert str(tmp_path) in str(error.value)
    assert session.calls == []


def test_empty_file_list_is_rejected() -> None:
    session = RecordingSession()
    client = StirlingPdfClient(session=session)

    with pytest.raises(ValueError, match="file_paths.*非空"):
        client.post_files("/api/example", [], "parts")

    assert session.calls == []


def test_empty_field_name_is_rejected(tmp_path: Path) -> None:
    session = RecordingSession()
    client = StirlingPdfClient(session=session)

    with pytest.raises(ValueError, match="field_name.*非空"):
        client.post_files("/api/example", [tmp_path / "sample.pdf"], " ")

    assert session.calls == []


@pytest.mark.parametrize(("status", "mime"), [(400, "application/problem+json"), (500, "text/plain")])
def test_http_error_includes_context_and_a_bounded_preview(status: int, mime: str) -> None:
    session = RecordingSession()
    session.response = _response(status, b"server detail\n" + b"x" * 2000 + b"end of response")
    session.response.headers["Content-Type"] = mime
    client = StirlingPdfClient(session=session)

    with pytest.raises(StirlingHttpError, match=f"POST .* HTTP {status}") as error:
        client.request("POST", "/api/example")

    failure = error.value
    assert (failure.method, failure.url) == ("POST", "http://localhost:8080/api/example")
    assert (failure.status_code, failure.content_type) == (status, mime)
    assert mime in str(failure)
    assert failure.body_preview.startswith("server detail\n") and failure.body_preview.endswith("…")
    assert len(failure.body_preview) == 513
    assert "end of response" not in str(failure)
    assert isinstance(failure.__cause__, requests.HTTPError)
    assert failure.__cause__.response is session.response


@pytest.mark.parametrize(
    ("original", "expected", "message"),
    [
        (requests.ConnectionError("offline"), StirlingConnectionError, "连接失败"),
        (requests.ReadTimeout("read"), StirlingTimeoutError, "超时"),
        (requests.ConnectTimeout("connect"), StirlingTimeoutError, "超时"),
    ],
    ids=["connection", "read-timeout", "connect-timeout"],
)
def test_transport_errors_preserve_the_cause(
    original: requests.RequestException, expected: type[Exception], message: str
) -> None:
    session = RecordingSession()
    session.error = original
    client = StirlingPdfClient(session=session)

    with pytest.raises(expected, match=rf"GET http://localhost:8080/api/example.*{message}") as error:
        client.request("GET", "/api/example")

    assert error.value.__cause__ is original


def test_response_body_read_timeout_preserves_the_chain(monkeypatch: pytest.MonkeyPatch) -> None:
    original = ReadTimeoutError(None, "/api/example", "response body timed out")
    sent_urls: list[str | None] = []

    class TimedOutBody:
        def stream(self, chunk_size: int, *, decode_content: bool) -> Iterator[bytes]:
            yield b"partial response"
            raise original

    def send_with_timed_out_body(
        adapter: requests.adapters.HTTPAdapter, request: requests.PreparedRequest, **kwargs: Any
    ) -> requests.Response:
        sent_urls.append(request.url)
        response = requests.Response()
        response.status_code = 200
        response.url = request.url
        response.request = request
        response.raw = TimedOutBody()
        return response

    # 只替换底层发送。Session 仍通过真实的 Response.iter_content() 读正文。
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send_with_timed_out_body)
    with StirlingPdfClient(timeout=2.5) as client, pytest.raises(StirlingTimeoutError) as error:
        client.request("GET", "/api/example")

    assert str(error.value) == "GET http://localhost:8080/api/example 请求超时（2.5 秒）"
    wrapped = error.value.__cause__
    assert isinstance(wrapped, requests.ConnectionError)
    assert wrapped.args == (original,)
    assert wrapped.__context__ is original
    assert sent_urls == ["http://localhost:8080/api/example"]


def test_owned_session_is_reused_and_closed_once(monkeypatch: pytest.MonkeyPatch) -> None:
    session = RecordingSession()
    created: list[RecordingSession] = []

    def make_session() -> RecordingSession:
        created.append(session)
        return session

    monkeypatch.setattr(requests, "Session", make_session)
    client = StirlingPdfClient()
    client.request("GET", "/first")
    client.request("GET", "/second")
    client.close()
    client.close()

    assert created == [session]
    assert [call["url"] for call in session.calls] == [
        "http://localhost:8080/first", "http://localhost:8080/second",
    ]
    assert session.close_count == 1
    with pytest.raises(RuntimeError, match="已关闭"):
        client.request("GET", "/third")
    assert len(session.calls) == 2


def test_context_manager_closes_owned_session_when_body_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    session = RecordingSession()
    monkeypatch.setattr(requests, "Session", lambda: session)
    client = StirlingPdfClient()

    with pytest.raises(RuntimeError, match="调用方异常"):
        with client as entered:
            assert entered is client
            assert entered.request("GET", "/probe") is session.response
            raise RuntimeError("调用方异常")

    assert session.close_count == 1


def test_client_leaves_borrowed_session_open() -> None:
    with RecordingSession() as session:
        with StirlingPdfClient(session=session) as client:
            client.request("GET", "/probe")
        assert session.close_count == 0

    assert session.close_count == 1


@pytest.mark.parametrize(
    "timeout", [True, False, 0, -1, float("inf"), float("nan"), pytest.param("3", id="numeric-string")]
)
def test_invalid_timeout_rejected_before_request(timeout: object) -> None:
    session = RecordingSession()
    with pytest.raises(ValueError, match="timeout.*有限的正数"):
        StirlingPdfClient(timeout=timeout, session=session)  # type: ignore[arg-type]

    client = StirlingPdfClient(session=session)
    with pytest.raises(ValueError, match="timeout.*有限的正数"):
        client.request("GET", "/probe", timeout=timeout)  # type: ignore[arg-type]

    assert session.calls == []


@pytest.mark.parametrize(
    "base_url",
    ["", "localhost:8080", "ftp://localhost", "http:///api", "http://localhost:wrong",
     "https://user@example.test", "http://localhost?x=y"],
)
def test_invalid_base_url_rejected(base_url: str) -> None:
    with pytest.raises(ValueError, match="base_url"):
        StirlingPdfClient(base_url, session=RecordingSession())


@pytest.mark.parametrize(
    "endpoint",
    ["", "https://other.example.test/path", "//other.example.test/path", "///other.example.test",
     r"\other.example.test\path", "/path?q=x", "/path#fragment", "\n/path"],
)
def test_invalid_endpoints_do_not_reach_the_session(endpoint: str) -> None:
    session = RecordingSession()
    client = StirlingPdfClient(session=session)

    with pytest.raises(ValueError, match="endpoint"):
        client.request("GET", endpoint)

    assert session.calls == []


def test_invalid_http_method_rejected() -> None:
    session = RecordingSession()
    client = StirlingPdfClient(session=session)

    with pytest.raises(ValueError, match="method.*HTTP"):
        client.request("GET\nPOST", "/probe")

    assert session.calls == []
