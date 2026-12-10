"""封装 Stirling PDF 的 HTTP 请求和资源管理。"""

import re
from collections.abc import Mapping, Sequence
from contextlib import ExitStack
from math import inf
from pathlib import Path
from types import TracebackType
from typing import BinaryIO, Self
from urllib.parse import SplitResult, urlsplit

import requests
from urllib3.exceptions import ReadTimeoutError

type _Fields = Mapping[str, object] | Sequence[tuple[str, object]]
type _Upload = BinaryIO | tuple[str, BinaryIO] | tuple[str, BinaryIO, str]
type _Files = Mapping[str, _Upload] | Sequence[tuple[str, _Upload]]

_HTTP_METHOD = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")
_ERROR_PREVIEW_BYTES = 512


class StirlingPdfError(Exception):
    """Client 封装的 HTTP 或通信错误。"""


class StirlingHttpError(StirlingPdfError):
    """服务返回了 4xx 或 5xx 响应。"""

    def __init__(self, method: str, url: str, response: requests.Response) -> None:
        self.method = method
        self.url = url
        self.status_code = response.status_code
        self.content_type = response.headers.get("Content-Type")

        # 只解码响应体的前一段，避免把整个响应写进错误信息。
        body = response.content
        sample = b"" if body is None else body[:_ERROR_PREVIEW_BYTES]
        try:
            self.body_preview = sample.decode(response.encoding or "utf-8", errors="replace")
        except LookupError:
            self.body_preview = sample.decode("utf-8", errors="replace")
        if body is not None and len(body) > _ERROR_PREVIEW_BYTES:
            self.body_preview += "…"

        content_type = self.content_type if self.content_type is not None else "未提供"
        super().__init__(
            f"{method} {url} 返回 HTTP {self.status_code} "
            f"（Content-Type {content_type}），正文摘要 {self.body_preview!r}"
        )


class StirlingConnectionError(StirlingPdfError):
    """建立连接或通信时发生连接错误。"""


class StirlingTimeoutError(StirlingPdfError):
    """连接或等待响应数据超过指定时间。"""


def _parse_url(value: str, name: str) -> SplitResult:
    if not isinstance(value, str) or not value or any(
        char.isspace() or not char.isprintable() or char in "\\?#" for char in value
    ):
        raise ValueError(f"{name} 必须是非空地址或路径，不能含空白、控制字符、反斜杠、查询或片段")
    try:
        return urlsplit(value)
    except ValueError as exc:
        raise ValueError(f"{name} 格式无效") from exc


def _positive_timeout(timeout: float) -> float:
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout < inf:
        raise ValueError("timeout 必须是有限的正数，单位为秒")
    return timeout


class StirlingPdfClient:
    """在同一个 Session 上执行请求，并管理自己创建的 Session。"""

    def __init__(
        self,
        base_url: str = "http://localhost:8080",
        timeout: float = 30,
        session: requests.Session | None = None,
    ) -> None:
        base = _parse_url(base_url, "base_url")
        if base.scheme not in ("http", "https") or not base.hostname or base.username is not None:
            raise ValueError("base_url 必须是带主机名且无内嵌凭据的 HTTP(S) 地址")
        try:
            _ = base.port  # urlsplit 在读取 port 属性时才检查端口是否合法。
        except ValueError as exc:
            raise ValueError("base_url 的端口无效") from exc

        self._base_url = base_url.rstrip("/")
        self._timeout = _positive_timeout(timeout)
        self._owns_session = session is None
        self._session = requests.Session() if session is None else session
        self._closed = False

    def request(
        self,
        method: str,
        endpoint: str,
        *,
        params: _Fields | None = None,
        data: _Fields | None = None,
        files: _Files | None = None,
        timeout: float | None = None,
    ) -> requests.Response:
        """发送同一服务的请求，返回 Requests 的原始响应。"""
        if self._closed:
            raise RuntimeError("StirlingPdfClient 已关闭")
        if not isinstance(method, str) or not _HTTP_METHOD.fullmatch(method):
            raise ValueError("method 必须是有效的 HTTP 方法")
        parts = _parse_url(endpoint, "endpoint")
        if parts.scheme or parts.netloc or endpoint.startswith("//"):
            raise ValueError("endpoint 必须是当前服务的接口路径")

        # 只拼接路径，并禁用自动重定向，避免把上传发往其他服务。
        url = f"{self._base_url}/{endpoint.removeprefix('/')}"
        method = method.upper()
        request_timeout = self._timeout if timeout is None else _positive_timeout(timeout)
        try:
            response = self._session.request(
                method=method, url=url, params=params, data=data, files=files,
                timeout=request_timeout, allow_redirects=False,
            )
            response.raise_for_status()
        except (requests.Timeout, requests.ConnectionError) as exc:
            # Requests 读取正文时用 ConnectionError(e) 包装底层读取超时。
            if isinstance(exc, requests.Timeout) or (
                exc.args and isinstance(exc.args[0], ReadTimeoutError)
            ):
                raise StirlingTimeoutError(f"{method} {url} 请求超时（{request_timeout} 秒）") from exc
            raise StirlingConnectionError(f"{method} {url} 网络连接失败") from exc
        except requests.HTTPError as exc:
            if exc.response is None:
                raise
            raise StirlingHttpError(method, url, exc.response) from exc
        return response

    def post_files(
        self,
        endpoint: str,
        file_paths: Sequence[str | Path],
        field_name: str,
        *,
        params: _Fields | None = None,
        data: _Fields | None = None,
        timeout: float | None = None,
    ) -> requests.Response:
        """按输入顺序用同名字段上传文件，无论成功或失败都关闭文件。"""
        if isinstance(file_paths, (str, bytes)) or not isinstance(file_paths, Sequence) or not file_paths:
            raise ValueError("file_paths 必须是非空的文件路径序列")
        if not isinstance(field_name, str) or not field_name.strip() or not field_name.isprintable():
            raise ValueError("field_name 必须是非空的单行字段名")

        # 逐个登记文件。后续文件打开失败时，前面打开的文件也会关闭。
        with ExitStack() as files_to_close:
            uploads: list[tuple[str, tuple[str, BinaryIO, str]]] = []
            for file_path in file_paths:
                path = Path(file_path)
                if path.is_dir():
                    raise IsADirectoryError(f"上传路径不能是目录（{path}）")
                try:
                    stream = files_to_close.enter_context(path.open("rb"))
                except FileNotFoundError as exc:
                    raise FileNotFoundError(exc.errno, "上传文件不存在", str(path)) from exc
                uploads.append((field_name, (path.name, stream, "application/pdf")))
            return self.request(
                "POST", endpoint, params=params, data=data, files=uploads, timeout=timeout,
            )

    def close(self) -> None:
        """关闭 Client，自建 Session 同时关闭，外部 Session 仍由调用方管理。"""
        if self._closed:
            return
        self._closed = True
        if self._owns_session:
            self._session.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
