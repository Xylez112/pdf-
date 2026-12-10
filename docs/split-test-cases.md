# PDF 拆分接口自动化测试

## 目标与环境

验证正常 PDF 经过本机 Stirling PDF 拆分后，输出文件数量、分组、组内页序和正文均符合独立预期，并检查所有输出合计没有丢页、重复页或未知页面。

2026-12-10（北京时间）在 Windows、Python `3.14.4` 和 Pytest `9.2.0` 下运行。容器 `docqa-stirling` 使用 `ghcr.io/stirling-tools/stirling-pdf:3.5.0-ultra-lite`，绑定 `127.0.0.1:8080`。本机 `GET /v1/api-docs` 实际返回 HTTP 200 和 `application/json`，OpenAPI 版本为 `3.0.3`。[运行环境](../runs/phase07-20261210-191312-022557/service-check.json)

## 本机契约与响应记录

| 来源 | 结果 |
| --- | --- |
| 本机 OpenAPI 声明 | `POST /api/v1/general/split-pages` 使用 `multipart/form-data`，支持一个二进制 `fileInput`。必填字符串 `pageNumbers` 表示在哪些页之后切开，支持 `all`、页码、逗号列表、范围及表达式。成功媒体类型列为 `application/pdf`、`application/zip`、`image/png`、`image/jpeg`。 |
| 阶段 01 历史实测 | 单页和两页 PDF 分别以 `pageNumbers=all` 请求，均返回 HTTP 200 和 `application/octet-stream`，实际为含一份、两份 PDF 的 ZIP。 |
| 阶段 07 本次实测 | 六个响应均为 HTTP 200、`application/octet-stream`，正文均为经结构与成员校验的 ZIP。单页 `all` 仍返回一个 PDF 成员的 ZIP。`application/octet-stream` 未列入本机 OpenAPI 的成功媒体类型。 |

[本机拆分契约](../runs/phase07-20261210-191312-022557/split-contract.json) · [阶段 01 单页响应](../runs/phase01-20261208-234318-312/split-one-page.response.json) · [阶段 01 两页响应](../runs/phase01-20261208-234318-312/split-two-pages.response.json)

## 场景与实测

每个场景单独生成输入 PDF 和 Manifest。Oracle 校验输入通过后，测试根据预先指定的输入页号和分组大小生成每份输出的版本 1 Manifest，并保存全局预期页号及次数。上述证据都在发送 HTTP 请求之前写入。

下表用 `/` 区分预期的不同文件，文件内部按表中页序验证。实测分组按匹配到的预期组展示。

| 编号与目标 | 输入 | `pageNumbers` | 预期分组 | 实测状态、文件数和分组 | 结论 |
| --- | --- | --- | --- | --- | --- |
| SPLIT-001 单页边界 | `A.pdf`，1 页 | `all` | A001 | HTTP 200，1 份 / 1 页，A001 | PASS |
| SPLIT-002 逐页拆分 | `A.pdf`，4 页 | `all` | A001 / A002 / A003 / A004 | HTTP 200，4 份 / 4 页，A001 / A002 / A003 / A004 | PASS |
| SPLIT-003 多个切分点 | `A.pdf`，6 页 | `2,4` | A001、A002 / A003、A004 / A005、A006 | HTTP 200，3 份 / 6 页，A001、A002 / A003、A004 / A005、A006 | PASS |
| SPLIT-004 不等长分组 | `A.pdf`，5 页 | `2` | A001、A002 / A003、A004、A005 | HTTP 200，2 份 / 5 页，A001、A002 / A003、A004、A005 | PASS |
| SPLIT-005 首尾边界 | `A.pdf`，6 页 | `1,5` | A001 / A002、A003、A004、A005 / A006 | HTTP 200，3 份 / 6 页，A001 / A002、A003、A004、A005 / A006 | PASS |
| SPLIT-006 中文文件名 | `中文拆分样本.pdf`，3 页 | `all` | ZH001 / ZH002 / ZH003 | HTTP 200，3 份 / 3 页，ZH001 / ZH002 / ZH003 | PASS |

共核对 16 份输出 PDF 和 25 页。所有逐文件 Oracle 五项检查和六个场景的全局完整性检查均通过。

## ZIP 校验

Client 返回响应后先保存原始正文、状态码及文件相关响应头。4xx 和 5xx 尝试从原始异常链提取响应。状态码必须是 200，ZIP 的媒体类型须为 `application/zip` 或 `application/octet-stream`。单页 `all` 收到裸 PDF 会记录与历史实测的差异。其余五例都预期多个输出，裸 PDF 无法满足文件数要求。

解析器先检查归档和成员元数据，再按成员读取。它拒绝危险路径、重复或大小写冲突的原始名称、目录及其他非普通成员。成员读取有界，并由 `zipfile` 校验结构和 CRC。服务器成员名仅写入证据，输出文件使用测试控制的 `outputs/actual-NNN.pdf` 路径。[Python ZIP 读取文档](https://docs.python.org/3.14/library/zipfile.html#zipfile.ZipFile.open)

测试工具支持未压缩和 DEFLATE 成员，归档原件上限为 8 MiB，成员数量上限为 32，单成员解压上限为 2 MiB，总解压上限为 8 MiB。这些是本项目小样本取证的保护限制，Stirling PDF 的产品限制另行考虑。HTTP 正文由现有 Client 先读取，ZIP 限制作用于保存后的归档。

## 输出匹配与全局检查

读取每份实际 PDF 的页面标识，以保留重复次数的排序标识元组寻找预期组。匹配后从候选组移除该项，禁止重用。ZIP 成员顺序及文件名与分组匹配无关。用原始 Manifest 执行 Oracle，对组内物理页序及正文分别验收。

全局检查以 `Counter` 统计输入预期与实际输出的页面 ID 次数，结合文件数、总页数、可读性、一对一匹配和逐文件 Oracle 结果判断通过。`global-check.json` 记录缺失、重复、未知标识以及实际文件对应的预期组。

## 运行方法与证据

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit -v
.\.venv\Scripts\python.exe -m pytest tests/integration/test_merge.py -v
.\.venv\Scripts\python.exe -m pytest tests/integration/test_split.py -v
```

拆分 fixture 默认创建新的 `runs/phase07-YYYYMMDD-HHMMSS-ffffff/`。如需控制台完整日志和证据同目录，可先创建该目录，将名称设为本次进程的 `DOCQA_PHASE07_RUN`，并通过 `Tee-Object -FilePath` 保存拆分命令的输出。合并回归仍使用独立的阶段 06 目录。

| 验证 | 实测结果 | 退出码 |
| --- | --- | ---: |
| 最终全部单测 | `111 passed in 1.53s`，含原有 93 项和新增 ZIP 单测 18 项。[完整日志](../runs/phase07-20261210-191312-022557/pytest-unit.txt) | 0 |
| 原有真实合并回归 | `6 passed in 0.81s`。[完整日志](../runs/phase07-20261210-191312-022557/pytest-merge.txt) | 0 |
| 真实拆分 | `6 passed in 1.13s`。[完整日志](../runs/phase07-20261210-191312-022557/pytest-split.txt) | 0 |

本次拆分证据位于 `runs/phase07-20261210-191312-022557/cases/`，包含输入及其 Oracle 结果、独立 Manifest、请求和响应 JSON、原始 ZIP、成员清单、实际 PDF、逐输出 Oracle JSON 和全局检查。开发前与最终的合并证据各自保留。[开发前合并证据](../runs/phase06-20261210-191418-764586/) · [最终合并证据](../runs/phase06-20261210-192013-814742/) · [阶段 07 验收包](../runs/phase07-20261210-191312-022557/review-package.txt)

## 失败分析与范围

ZIP 离线单测首跑有一项造数问题。Windows 的 ZIP 写入器将反斜杠规范化为正斜杠，修正测试数据并核对 `orig_filename` 后，18 项离线检查全部通过。六个真实拆分场景未观察到分组、页序或正文失败。[离线首跑](../runs/phase07-20261210-191312-022557/pytest-zip.txt) · [离线复跑](../runs/phase07-20261210-191312-022557/pytest-zip-final.txt)

当前验证范围是指定的正常拆分场景。中文场景覆盖文件名上传和拆分。页内正文为 ASCII 标记，图片、`fileId`、其他切分页码表达式、裸 PDF 和产品错误响应均未纳入本次实测。
