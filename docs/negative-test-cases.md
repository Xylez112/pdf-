# PDF 异常输入测试用例

使用合成小样本验证 Stirling PDF 对错误输入的处理。所有请求发往本机实例。每项预期在请求前保存，异常证据来自 Client 保留的原始 HTTP 响应。[本机 OpenAPI 契约](../runs/phase09-20261211-132217-549936/openapi-contracts.json)

## 请求前确定的判定依据

本机四个接口把无效 PDF 或参数归为 HTTP 400，声明错误媒体类型为 `application/json`。阶段 01 的非法布尔值请求实测为 HTTP 400、`application/problem+json`，且 `detail` 包含非法布尔值 `turse`。七项断言要求明确的 400、可解析 JSON 对象和与输入问题对应的诊断。接收上述两种 JSON 媒体类型，记录实测类型和字段，保留声明与实测的差异。[阶段 01 契约与实测](api-contract.md)

| 用例 | 输入和参数 | 请求前预期与依据 |
| --- | --- | --- |
| NEG-001 非法布尔值 | 合并两份有效 PDF，`removeCertSign=turse` | HTTP 400，`detail` 同时指出布尔值和 `turse`。合并字段声明为布尔类型，阶段 01 已实测相同错误。 |
| NEG-002 缺少文件字段 | 在不同的 multipart 字段中上传有效 PDF，省略 `fileInput` | HTTP 400，诊断指出缺少输入文件或必填文件字段。OpenAPI 将 `fileInput` 列为必填。 |
| NEG-003 空 PDF | 合并 0 字节文件和一份有效 PDF | HTTP 400，诊断应指向空文件、无页面或无效 PDF。空文件不是可处理的 PDF，这是基于 400 描述制定的合理拒绝要求。 |
| NEG-004 损坏 PDF | 合并只有 PDF 文件头的短文件和一份有效 PDF | HTTP 400，诊断应指向无效、截断或无法解析的 PDF。先用 pypdf 严格模式证实损坏样本不可解析。 |
| NEG-005 非法旋转角度 | 上传有效 PDF，`angle=45` | HTTP 400，诊断指出角度非法。当前角度枚举为 0、90、180、270。若返回 PDF，保留其有效旋转角度供差异分析。 |
| NEG-006 旋转缺参 | 上传有效 PDF，省略 `angle` | HTTP 400，诊断指出 `angle` 缺失或必填。当前 schema 将其列为必填且无声明默认值。 |
| NEG-007 非法拆分表达式 | 上传有效多页 PDF，`pageNumbers=not_a_page` | HTTP 400，诊断指向非法页码、表达式或没有可选页。输入不属于声明的页码、范围、`all` 或数值函数语法。 |
| NEG-008 重排页码越界 | 五页 PDF，`CUSTOM` 与 `pageNumbers=1,6` | 探索场景。契约没有定义越界策略，保留响应并区分拒绝、忽略越界页和其他输出。以预先保存的单页 Manifest 检查「忽略第 6 页」这一分支。 |

## 实际结果

| 用例 | 实际 HTTP 与媒体类型 | 诊断或实际输出 | 结论 |
| --- | --- | --- | --- |
| NEG-001 | 400 `application/problem+json` | `detail` 指向 `removeCertSign` 的非法布尔值 `turse`，与阶段 01 历史响应一致。 | PASS。[结果](../runs/phase09-20261211-132217-549936/cases/NEG-001/negative-result.json) |
| NEG-002 | 400 `application/problem+json` | 真实 multipart 已到达服务，`fileInput` 未发送。响应为 `/errors/pdf-corrupted` 并建议修复 PDF，缺少所需文件字段的诊断未出现。仅含表单的独立请求也得到相同诊断。 | FAIL，状态码符合预期，诊断未达预期。[结果](../runs/phase09-20261211-132217-549936/cases/NEG-002/negative-result.json) · [独立响应](../runs/phase09-20261211-132217-549936/independent-reproduction/NEG-002-text-only/response.json) |
| NEG-003 | 500 `application/json` | 0 字节输入得到 `Job failed: java.io.IOException: JPDFium merge failed`。 | FAIL，合理拒绝要求未满足。[结果](../runs/phase09-20261211-132217-549936/cases/NEG-003/negative-result.json) · [独立响应](../runs/phase09-20261211-132217-549936/independent-reproduction/NEG-003/response.json) |
| NEG-004 | 500 `application/json` | pypdf 严格模式已确认截断文件不可解析。服务返回相同的 `JPDFium merge failed`。 | FAIL，合理拒绝要求未满足。[结果](../runs/phase09-20261211-132217-549936/cases/NEG-004/negative-result.json) · [独立响应](../runs/phase09-20261211-132217-549936/independent-reproduction/NEG-004/response.json) |
| NEG-005 | 400 `application/problem+json` | `detail` 为 `Angle must be a multiple of 90`。 | PASS。[结果](../runs/phase09-20261211-132217-549936/cases/NEG-005/negative-result.json) |
| NEG-006 | 200 `application/pdf` | 省略 `angle` 后仍输出有效三页 PDF。两轮 Pytest 和独立 curl 输出的页面标记、正文均保留，每页有效角度均为 90°。 | FAIL，运行行为与必填声明不一致。[结果](../runs/phase09-20261211-132217-549936/cases/NEG-006/negative-result.json) · [独立响应](../runs/phase09-20261211-132217-549936/independent-reproduction/NEG-006/response.json) |
| NEG-007 | 400 `application/problem+json` | `detail` 明确拒绝 `not_a_page`，指出有效页号为 1 至 3。 | PASS。[结果](../runs/phase09-20261211-132217-549936/cases/NEG-007/negative-result.json) |
| NEG-008 | 200 `application/pdf` | 只返回 A001，忽略越界页 6。实际 PDF 通过预先保存的「忽略越界页」单页 Manifest。 | OBSERVED，单独计为探索。[结果](../runs/phase09-20261211-132217-549936/cases/NEG-008/negative-result.json) |

## 复核与限制

四项失败在单独运行、完整集成回归和独立 curl 请求中复现。NEG-002 属于诊断问题，NEG-006 属于必填契约与运行行为的差异。NEG-003 和 NEG-004 是疑似错误输入处理缺陷。curl 使用两份有效 PDF 的合并对照返回 HTTP 200，回读得到正确的五页，容器继续运行且本机 OpenAPI 在异常请求后返回 200。现有证据将这两次 500 定位到服务处理无效输入的路径，JPDFium 内部根因尚未核实。[独立响应清单和 PDF 回读](../runs/phase09-20261211-132217-549936/evidence-verification.json) · [服务健康检查](../runs/phase09-20261211-132217-549936/service-health-after-tests.txt) · [有效输入对照](../runs/phase09-20261211-132217-549936/independent-reproduction/MERGE-CONTROL/response.json)

四个 HTTP 400 响应实测均为 `application/problem+json`，本机 OpenAPI 在该状态下声明 `application/json`。HTTP 500 的实测媒体类型为 `application/json`，错误对象仅提供 `error` 字段，详情见原始正文。413、422 和大文件压力场景尚未覆盖。越界页码当前观察只适用于本轮 `CUSTOM` 与 `1,6` 的测试输入。

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/test_negative.py -v
```

单独运行的 Pytest 原始结果为 `4 failed, 4 passed in 0.91s`，退出码 1。四个 Pytest 通过项包含成功采集证据的 NEG-008。异常回归实际为 3 项通过、4 项失败，另有 1 项探索。[异常日志](../runs/phase09-20261211-132217-549936/pytest-negative.txt) · [完整集成日志](../runs/phase09-20261211-132217-549936/pytest-integration.txt)
