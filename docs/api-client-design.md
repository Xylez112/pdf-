# Stirling PDF API Client 设计

## 职责

`StirlingPdfClient` 集中处理 URL、超时、表单上传和错误。调用方提供接口路径、文件字段和参数，并决定如何检查状态码、识别响应格式、保存产物或校验 PDF。接口的业务参数和响应约定记录在本机实测契约中。[Stirling PDF API 契约](api-contract.md)

## 调用接口

| 接口 | 用途 |
| --- | --- |
| `StirlingPdfClient(base_url, timeout, session)` | 默认连接 `http://localhost:8080`，使用 30 秒超时。可传入已配置的 Requests Session。 |
| `request(method, endpoint, *, params, data, files, timeout)` | `params` 是查询参数，`data` 是表单数据，`files` 接受 Requests 格式的文件字段。返回 `requests.Response`。 |
| `post_files(endpoint, file_paths, field_name, *, params, data, timeout)` | 用调用方给出的字段名上传一个或多个 PDF，返回 `requests.Response`。 |
| `close()` 或 `with` | 结束 Client 生命周期。Client 负责关闭自建 Session，外部注入的 Session 由调用方关闭。 |

`base_url` 使用含主机的 HTTP(S) 地址，可带反向代理的路径前缀。`endpoint` 只接收接口路径，开头的 `/` 可省略。查询参数通过 `params` 传入。为了让请求留在配置的服务地址上，Client 拒绝完整 URL 和 `//` 开头的路径，收到重定向时直接返回 `3xx` 响应。业务测试必须断言契约规定的预期状态码。若接口预期 `200`，收到 `3xx` 时应判为失败。

下面的调用读取本地服务的 OpenAPI。

```python
from docqa.client import StirlingPdfClient

with StirlingPdfClient() as client:
    response = client.request("GET", "/v1/api-docs", timeout=5)
    print(response.json()["info"]["version"])
```

## Session、超时和上传

- 同一个 Client 复用一个 Session。Requests 可以复用连接，并保留该 Session 的 Cookie 和请求配置。显式关闭和离开 `with` 都会释放自建 Session 的资源。关闭后的 Client 拒绝新请求。[Requests Session 文档](https://requests.readthedocs.io/en/latest/user/advanced/#session-objects)
- `timeout` 使用有限的正数秒数，拒绝布尔值。单次请求可以覆盖默认值。这个值控制连接和等待响应数据的超时，整个请求的总用时可能更长。[Requests 超时文档](https://requests.readthedocs.io/en/latest/user/quickstart/#timeouts)
- `post_files` 按输入顺序用二进制模式打开路径。每个文件保留文件名，以 `application/pdf` 作为该部分的媒体类型。多个文件使用同名字段，由 Requests 编码 multipart 并生成 boundary。`ExitStack` 在请求结束或打开后续文件失败时关闭所有已打开的句柄。直接用 `request(files=...)` 时，传入的句柄仍由调用方关闭。[Requests 多文件上传文档](https://requests.readthedocs.io/en/latest/user/advanced/#post-multiple-multipart-encoded-files)

## 错误如何报告

| 情况 | 异常 | 调用方能看到的证据 |
| --- | --- | --- |
| 收到 HTTP 4xx 或 5xx | `StirlingHttpError` | 方法、接口 URL、状态码、Content-Type 和取自正文前 512 字节的摘要。结构化属性为 `method`、`url`、`status_code`、`content_type` 和 `body_preview`。 |
| 普通 Requests 连接错误 | `StirlingConnectionError` | 方法、URL 和原始连接异常。 |
| Requests 报告超时，或连接异常的首个参数是底层 `ReadTimeoutError` | `StirlingTimeoutError` | 方法、URL、请求使用的秒数及异常链。 |
| 本地参数或文件有问题 | `ValueError`、`FileNotFoundError`、`IsADirectoryError` 等 | 参数名或文件路径，可在修正输入后再请求。 |

封装后的通信异常保留 `__cause__`。HTTP 错误表示服务已返回响应，网络异常通常需要检查服务、连接或超时设置。

### 正文读取超时

本机 Requests `2.34.2` 的 `Session.send()` 默认读取 `response.content`。`Response.iter_content()` 捕获 urllib3 的 `ReadTimeoutError` 后抛出 `ConnectionError(e)`，将原异常放在 `args[0]` 并保留为异常上下文。Client 按类型识别这层包装，再用 `raise ... from exc` 保留整条异常链。由于直接导入了 `urllib3.exceptions.ReadTimeoutError`，项目把已安装的 `urllib3==2.8.0` 声明为直接依赖。

2026-12-10（北京时间）。新增离线用例只替换适配器发送层，让真实的 `Response.iter_content()` 读取一段正文后遇到底层超时。修复前实际抛出 `StirlingConnectionError`，修复后抛出 `StirlingTimeoutError`。用例还核对了两层原始异常和适配器只调用一次。普通连接错误、`ConnectTimeout` 和 `ReadTimeout` 的原有用例均通过。[修复前日志](../runs/phase05-timeout-fix-20261210-181612-205/pytest-before.txt) · [Client 回归日志](../runs/phase05-timeout-fix-20261210-181612-205/pytest-client.txt) · [完整回归日志](../runs/phase05-timeout-fix-20261210-181612-205/pytest.txt)

## 离线验证与限制

注入测试 Session 可以检查实际传入的参数和文件句柄，也能模拟 HTTP 错误、连接失败和超时。另一个用例运行真实的 Requests 请求准备过程，只在发送层截获请求，核对 multipart 的 boundary、文件顺序和重定向行为。

本阶段覆盖同步 HTTP 传输。Requests 的默认 multipart 编码会组装完整请求体，适用于本项目的小样本。Client 未实现大文件流式上传、自动重试、响应落盘、PDF 内容校验或合并及拆分业务操作。

异常转换只覆盖 Client 调用期间抛出的异常。调用方若在收到响应后自行读取流，需要处理该读取操作的异常。目前只进行了离线通信验证，尚未联调 Stirling PDF 的真实接口。
