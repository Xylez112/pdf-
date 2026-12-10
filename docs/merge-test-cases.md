# PDF 合并接口自动化测试

## 目标和环境

通过本机 Stirling PDF 合并程序生成的 PDF，验证输出可解析，页数、页面身份、顺序和正文符合独立预期。

2026-12-10（北京时间）在 Windows 和 Docker Engine `29.10.1` 上执行。容器 `docqa-stirling` 使用 `ghcr.io/stirling-tools/stirling-pdf:3.5.0-ultra-lite`，宿主机绑定 `127.0.0.1:8080`。项目虚拟环境使用 Python `3.14.4`、Pytest `9.2.0`、Requests `2.34.2`、ReportLab `5.1.3` 和 pypdf `7.3.1`。[服务检查](../runs/phase06-20261210-183702-537961/service-ready.json)

## 已核实契约

本机 `GET /v1/api-docs` 实际返回 HTTP 200、`application/json`。OpenAPI 为 `3.0.3`，服务声明版本为 `3.5.0`。合并声明为 `POST /api/v1/general/merge-pdfs`，请求使用 `multipart/form-data`，`fileInput` 为二进制文件数组，成功响应声明为 `200 application/pdf`。[本机合并契约](../runs/phase06-20261210-183702-537961/merge-contract.json)

测试使用重复 `fileInput` 字段，显式发送 `removeCertSign=true` 和 `generateToc=false`。前五个场景使用 `sortType=orderProvided`，排序场景使用 OpenAPI 声明的 `byFileName`。文件名排序只对简单 ASCII 名称计算预期。

## 场景与实测

所有输入由生成器从固定配置生成，每个用例先用各自的 Manifest 验证输入。合并后的版本 1 Manifest 在发请求前根据固定页面、正文和预定排序写入。实际响应保存后，断言 HTTP 200、`application/pdf` 与 `%PDF-` 文件头，再让 Oracle 读取磁盘中的合并 PDF。

| 编号与目标 | 上传顺序 | 排序参数 | 预期页数及顺序 | 实测 HTTP、页数及顺序 | 结论 |
| --- | --- | --- | --- | --- | --- |
| MERGE-001 两个多页文件 | `A.pdf` → `B.pdf` | `orderProvided` | 4 页，A001、A002、B001、B002 | HTTP 200，4 页，A001、A002、B001、B002 | PASS |
| MERGE-002 交换上传顺序 | `B.pdf` → `A.pdf` | `orderProvided` | 4 页，B001、B002、A001、A002 | HTTP 200，4 页，B001、B002、A001、A002 | PASS |
| MERGE-003 三个多页文件 | `A.pdf` → `B.pdf` → `C.pdf` | `orderProvided` | 8 页，A001、A002、B001、B002、C001、C002、C003、C004 | HTTP 200，8 页，A001、A002、B001、B002、C001、C002、C003、C004 | PASS |
| MERGE-004 单页与多页 | `S.pdf` → `A.pdf` | `orderProvided` | 3 页，S001、A001、A002 | HTTP 200，3 页，S001、A001、A002 | PASS |
| MERGE-005 中文文件名 | `中文样本.pdf` → `B.pdf` | `orderProvided` | 4 页，ZH001、ZH002、B001、B002 | HTTP 200，4 页，ZH001、ZH002、B001、B002 | PASS |
| MERGE-006 按文件名排序 | `B.pdf` → `A.pdf` | `byFileName` | 4 页，A001、A002、B001、B002 | HTTP 200，4 页，A001、A002、B001、B002 | PASS |

六个响应的媒体类型均为 `application/pdf`。每个输出的文件有效性、页数、页面身份、页序和正文均为 `PASS`，`passed=true`。其中 `MERGE-002` 和 `MERGE-006` 的上传顺序相同，实测输出分别按上传顺序和文件名顺序排列。

## 执行方式

在项目根目录分别执行单元测试和本机集成测试。集成测试连接 `http://localhost:8080`。证据目录与本机 Client 由集成目录的会话级 fixture 提供。[Pytest fixture 作用域](https://docs.pytest.org/en/stable/how-to/fixtures.html#fixture-scopes)

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit -v
.\.venv\Scripts\python.exe -m pytest tests/integration/test_merge.py -v
```

集成测试直接执行时会创建新的 `runs/phase06-*` 目录。要同时保留完整控制台输出，可预建本次运行目录，通过进程级 `DOCQA_PHASE06_RUN` 将测试证据和日志写到同一处。

```powershell
$docqaTime = [TimeZoneInfo]::ConvertTimeBySystemTimeZoneId([DateTimeOffset]::UtcNow, 'China Standard Time')
$docqaRunName = 'phase06-' + $docqaTime.ToString('yyyyMMdd-HHmmss-ffffff')
$docqaRun = New-Item -ItemType Directory -Path (Join-Path 'runs' $docqaRunName)
$docqaPreviousRun = $env:DOCQA_PHASE06_RUN
$env:DOCQA_PHASE06_RUN = $docqaRunName
try {
    .\.venv\Scripts\python.exe -m pytest tests/integration/test_merge.py -v 2>&1 |
        Tee-Object -FilePath (Join-Path $docqaRun.FullName 'pytest-integration.txt')
    $docqaExit = $LASTEXITCODE
} finally {
    $env:DOCQA_PHASE06_RUN = $docqaPreviousRun
}
Write-Output "Pytest 退出码 $docqaExit"
```

本次单测为 `93 passed in 1.00s`，集成为 `6 passed in 1.14s`，两者退出码均为 `0`。[单测完整日志](../runs/phase06-20261210-183702-537961/pytest-unit.txt) · [真实集成完整日志](../runs/phase06-20261210-183702-537961/pytest-integration.txt)

## 证据与失败定位

运行目录为 `runs/phase06-20261210-183702-537961/`。其中 `cases/MERGE-001` 至 `cases/MERGE-006` 分别保存 `inputs/` 下的 PDF、Manifest 和输入 Oracle 结果，以及合并预期 `expected.manifest.json`、`request.json`、`response.json`、`merged.pdf` 和完整 `oracle-result.json`。`response.json` 记录实际状态码、文件相关的响应头和 Requests 生成的 multipart Content-Type。测试只生成并上传合成样本。

HTTP 异常从 Client 保留的原始响应提取状态、文件相关响应头和正文。状态、媒体类型或文件头不符合预期时，已取得的正文保留为 `response.bin`。通信异常写入 `failure.json`，用于区分本机连通性或超时问题与收到服务响应后的功能判断。

初次环境检查时 Docker Desktop 未运行，Docker Linux 引擎管道不存在，8080 无法连接。启动已安装的 Docker Desktop 和原有容器后，本机契约可读取，六次实际合并请求均通过。本次未发现已覆盖场景中的接口行为偏差。[初查证据](../runs/phase06-20261210-183702-537961/service-preflight.json) · [完整验收包](../runs/phase06-20261210-183702-537961/review-package.txt)

## 覆盖范围

本次验证使用小型 ASCII 标记 PDF。中文场景覆盖文件名和上传过程，页内仍是 ASCII 文本。`byFileName` 仅实测 `A.pdf`、`B.pdf` 的逆序上传。签名移除、目录生成、其他排序规则、超大文件及异常响应未纳入本次业务场景。
