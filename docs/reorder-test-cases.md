# PDF 页面重排测试用例

验证本机 Stirling PDF 3.5.0 对页面选择、逆序、保留全部页和重复指定页面的处理。五项使用各自生成的五页 PDF，页 ID 为 A001 至 A005，每页正文为 `<页面 ID>-CONTENT`。

## 接口与判定

本机 OpenAPI 声明 `POST /api/v1/general/rearrange-pages` 接收 multipart。上传字段为 `fileInput`，`pageNumbers` 可省略，默认 `all`。自定义模式按 `pageNumbers` 的顺序保留页面，移除未指定页，重复页号只保留一次。预置模式包含 `REVERSE_ORDER`，该用例省略可选的 `pageNumbers`。成功响应声明为 HTTP 200、`application/pdf`。[历史契约](api-contract.md) · [本机契约](../runs/phase09-20261211-132217-549936/openapi-contracts.json)

每项根据请求前固定的页 ID 顺序保存独立的输出 Manifest，输入另用完整五页 Manifest 检查。实际输出核对状态码、媒体类型、PDF 文件头以及 Oracle 五项检查。

| 用例 | 请求参数 | 独立预期输出 | 实际输出 | 结论 |
| --- | --- | --- | --- | --- |
| REORDER-001 自定义页序 | `CUSTOM`、`3,1,2` | 3 页，A003、A001、A002 | 3 页，A003、A001、A002 | PASS。[Oracle](../runs/phase09-20261211-132217-549936/cases/REORDER-001/output.oracle-result.json) |
| REORDER-002 逆序 | `REVERSE_ORDER`，省略 `pageNumbers` | 5 页，A005、A004、A003、A002、A001 | 5 页，A005、A004、A003、A002、A001 | PASS。[Oracle](../runs/phase09-20261211-132217-549936/cases/REORDER-002/output.oracle-result.json) |
| REORDER-003 保留子集 | `CUSTOM`、`2,4` | 2 页，A002、A004 | 2 页，A002、A004 | PASS。[Oracle](../runs/phase09-20261211-132217-549936/cases/REORDER-003/output.oracle-result.json) |
| REORDER-004 反复指定同一页 | `CUSTOM`、`3,1,3,2` | 3 页，A003、A001、A002 | 3 页，A003、A001、A002 | PASS。[Oracle](../runs/phase09-20261211-132217-549936/cases/REORDER-004/output.oracle-result.json) |
| REORDER-005 保留全部 | `CUSTOM`、`all` | 5 页，A001、A002、A003、A004、A005 | 5 页，A001、A002、A003、A004、A005 | PASS。[Oracle](../runs/phase09-20261211-132217-549936/cases/REORDER-005/output.oracle-result.json) |

五项均收到 HTTP 200、`application/pdf` 及有效 PDF 文件头。逐份输出的 Oracle 均通过。对未指定页的删除和重复页号的去重，实际结果均符合当前本机声明。

## 运行与范围

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/test_reorder.py -v
```

单独运行 `5 passed in 0.51s`，退出码 0。四接口契约、原始响应、输入和输出 Manifest、请求元数据及 Oracle 位于验收包及场景目录。[重排日志](../runs/phase09-20261211-132217-549936/pytest-reorder.txt) · [两轮证据回读](../runs/phase09-20261211-132217-549936/evidence-verification.json)

范围为上述固定五页的正常组合。范围表达式、数值函数和其他预置模式的实测结果尚未覆盖。越界页码的运行结果另见[异常用例](negative-test-cases.md)。
