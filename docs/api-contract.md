# Stirling PDF API 契约

核实日期为 2026-12-08（北京时间）。服务地址为 `http://localhost:8080`。

- **文档声明**来自本机 Swagger 配置指向的 [GET /v1/api-docs](http://localhost:8080/v1/api-docs)。本次返回 HTTP 200 和 `application/json`，`openapi=3.0.3`，`info.version=3.5.0`。原件为 [openapi.json](../runs/phase01-20261208-234318-312/openapi.json)。
- **本次实测**来自本机 HTTP 诊断。请求参数、响应头、原始响应体和文件检查结果见[本次证据](../runs/phase01-20261208-234318-312/README.md)。
- **UNKNOWN**表示本机文档未明确声明或本次未实测。表内「未声明」专指 OpenAPI 未给出对应键。必填、默认值与枚举列分别按 `required`、`default` 和 `enum` 记录。

四个操作均声明 `requestBody.required=true`，请求正文为 `multipart/form-data`。OpenAPI 全局声明名为 `X-API-KEY` 的 API key 请求头。本次四条诊断请求未发送该请求头，也未发生身份校验错误。其他部署的鉴权行为为 **UNKNOWN**。

## 已声明的公共错误响应

四个操作均声明以下状态。各操作的成功响应在下文列出。

| 状态码 | Content-Type | 响应结构和含义 |
| --- | --- | --- |
| `400` | `application/json` | `ErrorResponse`，请求参数或 PDF 无效。 |
| `413` | `application/json` | 内联 JSON 对象，含 `status`、`error`、`message`、`timestamp`、`path`，请求文件过大。 |
| `422` | `application/json` | 内联 JSON 对象，字段同 413，文件有效但无法处理。 |
| `500` | `application/json` | `ErrorResponse`，服务器处理错误。 |

`ErrorResponse` 的 OpenAPI 属性为 `status`、`message`、`timestamp`、`path`。本次只观察到合并的 400 错误，见下文实际结构，其余错误响应的运行行为为 **UNKNOWN**。

## PDF 合并

**文档声明**：`POST /api/v1/general/merge-pdfs`，`multipart/form-data`，正文模型为 `MergePdfsRequest`。`200` 返回 `application/pdf` 二进制。还声明 `400 / 413 / 422 / 500`。

| 参数 | 位置 | 类型 | 必填 | 默认值 | 枚举或用途 |
| --- | --- | --- | --- | --- | --- |
| `fileInput` | 表单 | 数组，元素为 `string/binary` | 是 | 未声明 | 需要上传的文件。 |
| `sortType` | 表单 | `string` | 是 | `orderProvided` | `orderProvided`、`byFileName`、`byDateModified`、`byDateCreated`、`byPDFTitle`。 |
| `removeCertSign` | 表单 | `boolean` | 是 | `true` | 未声明枚举。控制是否移除认证签名。 |
| `generateToc` | 表单 | `boolean` | 否 | `false` | 未声明枚举。开启后文档描述以文件名生成目录。 |
| `clientFileIds` | 表单 | `string` | 否 | 未声明 | JSON 数组的字符串，ID 顺序对应上传文件顺序。 |
| `fileOrder` | 查询 | `string` | 否 | 未声明 | 未声明枚举、格式或与 `sortType` 的优先级。 |

**本次实测**：按 `samples/1.pdf`、`samples/2.pdf` 顺序发送两个同名 `fileInput`，并显式发送 `sortType=orderProvided`、`removeCertSign=true`、`generateToc=false`。返回 HTTP 200、`application/pdf`，响应文件有 `%PDF-` 文件头，`pdfinfo` 读取为 2 页。两份输入各 1 页，独立计得预期 2 页。实测证据为 `merge-ok.*`。

仅把 `removeCertSign` 改成 `turse` 后，返回 HTTP 400、`application/problem+json`，正文可解析为 JSON，`detail` 含 `Invalid boolean value [turse]`。正文包含 `detail`、`instance`、`status`、`title`、`type`、`timestamp`、`path`、`errors`、`hints`、`actionRequired`，与文档所列 400 的媒体类型和结构有差异。实测证据为 `merge-invalid-bool.*`。

**UNKNOWN**：实际输出页序和正文、其他排序值、参数省略时的行为、`fileOrder` 与 `clientFileIds`、图像输入、签名移除和目录生成的实际效果。

## PDF 拆分

**文档声明**：`POST /api/v1/general/split-pages`，`multipart/form-data`，正文模型为 `SplitPagesRequest`。`200` 声明二进制媒体类型 `application/pdf`、`application/zip`、`image/png`、`image/jpeg`，描述为单文件或包含多个输出文件的 ZIP。还声明 `400 / 413 / 422 / 500`。

| 表单参数 | 类型 | 必填 | 默认值 | 枚举或用途 |
| --- | --- | --- | --- | --- |
| `fileInput` | `string/binary` | 否 | 未声明 | 上传 PDF。 |
| `fileId` | `string` | 否 | 未声明 | 文档描述为异步处理已有文件后的服务端文件 ID，可替代上传。 |
| `pageNumbers` | `string` | 是 | `all` | 未声明枚举。表示从哪些页之后切开，支持页码、逗号列表、范围、`all` 和 `2n+1` 等表达式。 |

**本次实测**：上传 1 页的 `samples/1.pdf` 及独立生成的 2 页临时 PDF，各发送一次 `pageNumbers=all`。两条都返回 HTTP 200，响应头为 `application/octet-stream`。下载名以 `_split.zip` 结尾，原始响应均可读取为 ZIP，分别含 1 个和 2 个可读取的一页 PDF。两条均未返回裸 PDF。实测证据为 `split-one-page.*` 和 `split-two-pages.*`。

**UNKNOWN**：文档列举的其他响应媒体类型的实际触发条件、其他切分语法、`pageNumbers` 省略后的行为、`fileId` 及两种文件输入的运行时要求。实测只覆盖 `pageNumbers=all` 的两组输入。

## PDF 旋转

**文档声明**：`POST /api/v1/general/rotate-pdf`，`multipart/form-data`，正文模型为 `RotatePDFRequest`。`200` 返回 `application/pdf` 二进制。还声明 `400 / 413 / 422 / 500`。文档描述为将同一个顺时针角度叠加到每一页。

| 表单参数 | 类型 | 必填 | 默认值 | 枚举或用途 |
| --- | --- | --- | --- | --- |
| `fileInput` | `string/binary` | 否 | 未声明 | 上传 PDF。 |
| `fileId` | `string` | 否 | 未声明 | 文档描述为异步处理已有文件后的服务端文件 ID，可替代上传。 |
| `angle` | `integer/int32` | 是 | 未声明 | `0`、`90`、`180`、`270`。 |

**本次实测**：未发送旋转请求。

**UNKNOWN**：实际成功响应、已有旋转角度的叠加结果、枚举以外的角度及缺参时的响应、`fileId` 的实际行为。

## PDF 页面重排

**文档声明**：`POST /api/v1/general/rearrange-pages`，`multipart/form-data`，正文模型为 `RearrangePagesRequest`。`200` 返回 `application/pdf` 二进制。还声明 `400 / 413 / 422 / 500`。

| 表单参数 | 类型 | 必填 | 默认值 | 枚举或用途 |
| --- | --- | --- | --- | --- |
| `fileInput` | `string/binary` | 否 | 未声明 | 上传 PDF。 |
| `fileId` | `string` | 否 | 未声明 | 文档描述为异步处理已有文件后的服务端文件 ID，可替代上传。 |
| `pageNumbers` | `string` | 否 | `all` | 未声明枚举。支持页码列表、范围、`all` 和页码表达式。 |
| `customMode` | `string` | 否 | 未声明 | `CUSTOM`、`REVERSE_ORDER`、`DUPLEX_SORT`、`BOOKLET_SORT`、`SIDE_STITCH_BOOKLET_SORT`、`ODD_EVEN_SPLIT`、`ODD_EVEN_MERGE`、`REMOVE_FIRST`、`REMOVE_LAST`、`REMOVE_FIRST_AND_LAST`、`DUPLICATE`。 |

文档说明省略 `customMode` 或使用 `CUSTOM` 时，按 `pageNumbers` 给出的顺序保留页，未指定的页被移除，重复指定同一页只保留一次。选择 `DUPLICATE` 时，`pageNumbers` 表示每页的复制份数，描述中的默认份数为 2。该数字属于模式说明，参数 schema 的 `default` 仍为 `all`。

**本次实测**：未发送重排请求。

**UNKNOWN**：实际页序、重复页处理、预置模式、缺参或越界页码的响应，以及 `fileId` 的实际行为。

## 历史人工测试

[原有 Postman 记录](day01-test-report.md)记载合并返回 HTTP 200、非法布尔值返回 HTTP 400。上面的「本次实测」只使用 2026-12-08 的新请求及其证据。
