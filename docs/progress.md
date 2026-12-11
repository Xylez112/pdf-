# DocQA 项目进度

## 当前阶段

阶段11「真实历史缺陷研究与回归测试」正式验收通过，阶段12待开始。

## 阶段 01 验收记录

阶段 01「工程初始化与接口契约核实」于 2026-12-08 执行，2026-12-09 经用户验收通过（北京时间）。

## 环境与已完成工作

| 检查 | 实际结果 |
| --- | --- |
| 目录和文件 | `Get-Location` 为 `D:\项目\测试\DocQA`。检查前已有 `docs/`、`postman/`、`runs/`、`samples/`、`.gitignore`、`compose.yaml`。保留两份样本、原手工报告和原合并输出。 |
| Git | `git status --porcelain=v1 --branch --untracked-files=all` 显示 `master` 尚无提交。检查前已有项目文件为未跟踪或已忽略。 |
| Python | `py -0p` 定位到 `C:\Users\11\AppData\Local\Python\pythoncore-3.14-64\python.exe`。该解释器实际执行 `--version` 返回 Python 3.14.4。 |
| 虚拟环境 | `VIRTUAL_ENV` 和 `CONDA_PREFIX` 均未设置。`sys.prefix == sys.base_prefix`。项目搜索未找到 `pyvenv.cfg`，根目录也没有 `.venv/`、`venv/` 或 `env/`。 |
| Docker 与 Compose | `docker inspect docqa-stirling` 显示 `state=running`、`running=true`，未报告 Health 状态。`compose.yaml` 配置与运行实例同为 `ghcr.io/stirling-tools/stirling-pdf:3.5.0-ultra-lite`，宿主机绑定 `127.0.0.1:8080`，容器端口 `8080/tcp`。 |
| 服务与文档 | 首页、Swagger UI、`/v1/api-docs/swagger-config` 和 `/v1/api-docs` 返回 200，后二者为 JSON。OpenAPI 自报版本 `3.5.0`，规范版本 `3.0.3`。 |
| 工程文档 | 建立根目录 `AGENTS.md`、[需求](requirements.md)、[API 契约](api-contract.md)和本进度记录。 |
| 忽略规则 | 现有六条规则覆盖要求。`git check-ignore -v` 命中根目录和嵌套目录的 `__pycache__/`，以及其余五类路径。 |

查看[环境命令和输出](../runs/phase01-20261208-234318-312/environment.txt)及[原文件哈希基线](../runs/phase01-20261208-234318-312/original-files.json)。全部 HTTP 诊断证据位于 [本次 runs 子目录](../runs/phase01-20261208-234318-312/README.md)。[原有 Postman 报告](day01-test-report.md)保留为历史记录。

## 本次实际验证

- 合并正常请求一次：HTTP 200、`application/pdf`。两份原始输入各 1 页，合并响应实际可读取为 2 页。
- 合并非法布尔值请求一次：`removeCertSign=turse` 返回 HTTP 400、`application/problem+json`，正文含 `Invalid boolean value [turse]`。
- 拆分请求两次：`pageNumbers=all`。分别使用原有单页样本和独立两页临时 PDF，均返回 HTTP 200 和 `application/octet-stream`，响应为分别含 1 个和 2 个一页 PDF 的 ZIP。
- 旋转、重排已记录本机 OpenAPI 声明。运行行为标为 `UNKNOWN`。
- 阶段 01 的 Python 诊断和临时数据仅位于本次被忽略的 `runs/` 子目录。

## 已发现问题

- 生效的 OpenAPI URL 是 `/v1/api-docs`。常见的 `/v3/api-docs` 在当前实例返回 200 HTML，仅看状态码会误判契约获取成功。
- 实测合并 400 的 `application/problem+json` 和拆分 200 的 `application/octet-stream` 与 OpenAPI 对应媒体类型有差异。后续断言需使用对应运行证据。拆分产物可以结合文件签名及 ZIP 结构识别。
- 当前 Shell 的 PATH 找不到 Docker CLI，且默认沙箱不能连接 Docker Engine 命名管道。使用实际安装路径和只读容器检查已核实运行状态。
- 当前 Python 解释器能找到 `requests`，未找到 `pytest`、`reportlab`、`pypdf`。本阶段未安装依赖。

## 尚未确认

- 合并的页序、页内正文及省略参数时的行为。现有响应只核对了格式、可解析性和页数。
- 拆分其他选项和响应格式的触发条件。旋转、重排的运行时参数、输出和错误响应。
- OpenAPI 声明的 413、422、500 未实测。当前记录没有认定产品缺陷。

## 下一阶段及前置条件

阶段 01 验收后，再进入阶段 02 的 PDF 数据生成器。先确认 ReportLab、pypdf 与选定 Python 版本的兼容性并建立项目专用虚拟环境。确定页标记、预设正文和 Manifest 字段，明确生成目录与两份原有样本分开。以能独立复查页数、页标记、页序和正文作为生成器验收条件。

## 阶段 02「PDF 测试数据生成器」

2026-12-09（北京时间）执行。项目 `.venv` 使用 Python `3.14.4`。`requirements.txt` 固定了实际导入和运行通过的三个直接依赖 `reportlab==5.1.3`、`pypdf==7.3.1`、`pytest==9.2.0`。`pip check` 返回 `No broken requirements found.`

默认沙箱的临时目录权限阻止了 `ensurepip` 和 Pytest 的 `tmp_path`。使用允许的权限及项目内临时目录完成安装和测试，系统 Python 未变更。完整错误与安装结果见[环境记录](../runs/phase02-20261209-175515-816/environment.txt)。

### 生成函数

`generate_pdf(output_path, document_id, pages)` 接收 `str | Path` 类型的 PDF 目标路径、文档 ID 和有序的 `(页面 ID, 正文)` 序列。返回 `(pdf_path, manifest_path)` 两个 `Path`。文档 ID 写入 PDF 标题，正文参数由调用者传入原文，函数添加 `DOCQA_BODY:` 前缀。页面标签和正文分别写为独立行。

```python
from docqa.generator import generate_pdf

pdf_path, manifest_path = generate_pdf(
    "runs/phase02-example/A.pdf",
    "DOC_A",
    [("A001", "A001-CONTENT"), ("A002", "A002-CONTENT")],
)
```

文档及页面 ID 必须完整匹配 `[A-Za-z0-9][A-Za-z0-9_-]*`，页面 ID 在同一文档内唯一。正文使用非空的单行可打印 ASCII，需能放入 A4 单行。无效配置抛出 `ValueError`，PDF 或 Manifest 已存在时抛出 `FileExistsError`。相同配置可生成到新的路径。

### Manifest 契约

同目录生成 UTF-8 JSON `<文件名>.manifest.json`。绘制 PDF 前按输入构建全部字段。

| 字段 | 含义 |
| --- | --- |
| `schema_version` | 整数，当前为 `1`。 |
| `document_id` | 调用者提供的文档 ID。 |
| `page_count` | 整数，与 `pages` 的长度相同。 |
| `pages` | 按调用输入顺序排列的数组。每项含 `page_id` 和 `expected_text`，后者是含 `DOCQA_BODY:` 前缀的完整正文行。 |

### 实际验证

- 执行 `.\.venv\Scripts\python.exe -m pytest tests/unit/test_generator.py -v`，收集并通过 18 项，退出码 0。测试使用 `tmp_path` 和实际 PDF，并覆盖 A4、非法输入、相似标识、中文目录、复现语义和文件防覆盖。[完整输出](../runs/phase02-20261209-175515-816/pytest.txt)
- 用 pypdf 严格模式读取固定样本，页数分别为 A 2 页、B 2 页、C 4 页。八页的 ID 整行、正文整行和顺序均匹配预先保存的固定预期，三份 Manifest 也逐字段匹配。已查看八页顶部渲染图，两个标记均清晰可读。[样本与证据索引](../runs/phase02-20261209-175515-816/README.md)

### 页面配置校验修复

2026-12-09（北京时间）。生成器在解包前确认每项页面配置是包含两个字符串的元组，分别为页面 ID 和正文。非法配置统一抛出 `ValueError`。新增六个参数化场景，覆盖五种审查输入，以及有效页面之后出现非字符串正文的情况，并检查未写出 PDF 或 Manifest。

修复前六个新增场景均复现了问题。修复后重跑全部生成器测试，原有 18 项和新增 6 项共 24 项通过，退出码为 0。[修复前输出](../runs/phase02-fix-20261209-181723-333/pytest-before.txt) · [完整回归输出](../runs/phase02-fix-20261209-181723-333/pytest-after.txt)

## 阶段 03「PDF 文档质量校验器」

2026-12-09（北京时间）。前置检查确认 Manifest 契约与版本 1 一致。先运行生成器测试，阶段 02 的 24 项全部通过，其中包含页面配置修复的 6 个场景。[前置 Pytest 输出](../runs/phase03-20261209-182519-123/generator-preflight.txt)

新增 `docqa/oracle.py` 和[校验器设计说明](oracle-design.md)。校验器先检查 Manifest，再检查 PDF 可读性、页数、页面身份、顺序和正文。身份与正文按整行比较，无法对应的正文标记为 `NOT_CHECKED`。

执行 `.\.venv\Scripts\python.exe -m pytest tests/unit/test_generator.py tests/unit/test_oracle_smoke.py -v`，24 项生成器回归和 6 项冒烟共 **30 项通过**，退出码为 0。真实正常样本的五项检查均为 `PASS`，人工损坏样本仅文件有效性为 `FAIL`，其余四项为 `NOT_CHECKED`。[完整 Pytest 输出](../runs/phase03-20261209-182519-123/pytest.txt) · [样本与校验结果](../runs/phase03-20261209-182519-123/README.md)

### 阶段 03 验收记录

阶段 03「PDF 文档质量校验器」于 2026-12-09（北京时间）验收通过。

2026-12-09（北京时间）复跑验收命令，24 项生成器回归和 6 项校验器冒烟共 **30 项通过**，退出码为 0。两份原样本、生成器及其测试的 SHA-256 均与阶段 03 开工前一致。[验收复跑日志](../runs/phase03-20261209-182519-123/pytest-acceptance.txt)

## 阶段 04「PDF Quality Oracle 专项测试」

2026-12-09（北京时间）。开发前执行 `.\.venv\Scripts\python.exe -m pytest tests/unit -v`，原有 30 项通过。新增 [专项测试](../tests/unit/test_oracle.py) 和 [测试场景文档](oracle-test-cases.md)，覆盖 11 个 PDF 场景及 8 个 Manifest 场景。

测试直接用 ReportLab 写 PDF，再用 pypdf 独立回读逐页正文和标记。Manifest 从用例预先定义的配置写入。最终使用同一命令完整回归，**49 项通过，退出码 0**，没有跳过用例。新增场景未发现需要修复的校验器缺陷，`oracle.py` 与两份原有样本保持原样。

[基线日志](../runs/phase04-20261209-190621-332/pytest-baseline.txt) · [最终回归日志](../runs/phase04-20261209-190621-332/pytest.txt) · [开工前文件哈希](../runs/phase04-20261209-190621-332/original-files.json)

### 阶段 04 验收记录

阶段 04 于 2026-12-09（北京时间）正式验收通过。全部 49 项单测通过，退出码为 0，其中新增 19 项专项测试。阶段 04 未修改 `docqa/oracle.py`。

## 阶段 05「Stirling PDF API Client 封装」

2026-12-09（北京时间）。开工时本地 `master` 与 GitHub `master` 均指向已验收的阶段 04 提交 `7c0337f`。工作区只有两份原有未跟踪样本。

项目虚拟环境使用 Python `3.14.4`。Requests 此前未安装，确认兼容性和安装计划后安装了 `requests==2.34.2`，并将它加入 `requirements.txt`。新装的传递依赖为 `certifi==2026.11.20`、`idna==3.21`、`urllib3==2.8.0`。已有包的版本一致，`pip check` 报告 `No broken requirements found.` [安装输出](../runs/phase05-20261209-193847-691/pip-install.txt)

新增 `docqa/client.py` 和 `tests/unit/test_client.py`，覆盖同一服务的 URL 拼接、超时、Session 复用、多文件上传、句柄释放和通信异常。测试使用可控 Session 或拦截 Requests 发送层。业务参数由后续调用方按本机契约提供。[Client 设计](api-client-design.md)

| 验证 | 结果 | 退出码 | 证据 |
| --- | --- | ---: | --- |
| 开发前基线 `-m pytest tests/unit -v` | `49 passed in 0.72s` | 0 | [完整输出](../runs/phase05-20261209-193847-691/pytest-baseline.txt) |
| 新增 `-m pytest tests/unit/test_client.py -v` | `43 passed in 0.28s` | 0 | [完整输出](../runs/phase05-20261209-193847-691/pytest-client-final.txt) |
| 完整回归 `-m pytest tests/unit -v` | `92 passed in 0.94s`，原有 49 项和新增 43 项全部通过 | 0 | [完整输出](../runs/phase05-20261209-193847-691/pytest.txt) |

上述命令均由 `.\.venv\Scripts\python.exe` 执行。重定向用例初跑时，发送层测试替身缺少真实 Requests 响应携带的 `response.request`。补齐该字段后，原断言通过，并验证上传只发送到配置的服务地址。[测试替身初跑输出](../runs/phase05-20261209-193847-691/pytest-client.txt)

`git diff --check` 通过。生成器、Oracle 和原有测试与阶段 04 提交一致，两份样本的 SHA-256 与开工前一致。

### 正文读取超时分类修复

2026-12-10（北京时间）。离线用例经真实 Requests 响应读取逻辑复现了误分类。本机 Requests `2.34.2` 的 `Response.iter_content()` 将 `urllib3.exceptions.ReadTimeoutError` 作为首个参数包装为 `requests.ConnectionError`，原 Client 因此抛出 `StirlingConnectionError`。

修复后按异常类型识别该包装，转换为 `StirlingTimeoutError`，并保留 Requests 包装与底层超时的异常链。普通连接错误仍使用 `StirlingConnectionError`。新增用例确认适配器只调用一次。将已安装的 `urllib3==2.8.0` 显式声明为直接依赖，虚拟环境中的包版本未调整。

| 验证 | 实际结果 | 退出码 | 证据 |
| --- | --- | ---: | --- |
| 修复前 Client 单测 | `1 failed, 43 passed in 0.52s`，仅新增用例因错误分类失败 | 1 | [完整输出](../runs/phase05-timeout-fix-20261210-181612-205/pytest-before.txt) |
| 修复后 Client 单测 | `44 passed in 0.27s` | 0 | [完整输出](../runs/phase05-timeout-fix-20261210-181612-205/pytest-client.txt) |
| 全量单测 | `93 passed in 1.20s`，包含原有 49 项生成器和 Oracle 测试 | 0 | [完整输出](../runs/phase05-timeout-fix-20261210-181612-205/pytest.txt) |

`pip check` 输出 `No broken requirements found.`。本次只验证离线通信，Stirling PDF 真实接口尚未联调。Client 返回 `3xx` 时，后续业务用例必须断言契约规定的状态码后才能判定成功。异常处理范围是 Client 调用期间，调用方自行读取响应流时负责其异常。[Client 设计](api-client-design.md) · [复审包](../runs/phase05-timeout-fix-20261210-181612-205/review-package.txt)

### 阶段 05 验收记录

阶段 05 于 2026-12-10（北京时间）通过 ChatGPT 正式复审和验收。正文读取超时误分类已复现并修复。修复前 Client 单测有 1 项失败，修复后 Client 单测 44 项和全量回归 93 项全部通过。本阶段仅验证离线通信能力。

## 阶段 06「PDF 合并接口自动化」

2026-12-10（北京时间）。开工时确认本地与 GitHub `master` 均为已推送的阶段 05 提交 `8359a1a`。开发前单测 93 项通过。初次检查时 Docker Linux 引擎和本机 8080 均不可用，启动已安装的 Docker Desktop 和原有 `docqa-stirling` 容器后，确认 Stirling PDF `3.5.0` 的 `/v1/api-docs` 可访问，并核实当前合并契约。[环境初查](../runs/phase06-20261210-183702-537961/service-preflight.json) · [服务恢复](../runs/phase06-20261210-183702-537961/service-ready.json) · [合并契约](../runs/phase06-20261210-183702-537961/merge-contract.json)

新增六个真实合并场景，覆盖固定上传顺序、交换顺序、三个文件、单页与多页、中文文件名及按文件名排序。每次请求前保存独立版本 1 Manifest，并校验输入。六个实际响应均为 HTTP 200 和 `application/pdf`，输出均有 `%PDF-` 文件头，Oracle 五项检查全部通过。[用例与逐案结果](merge-test-cases.md)

| 验证 | 实际结果 | 退出码 | 证据 |
| --- | --- | ---: | --- |
| 开发前单测 | `93 passed in 0.97s` | 0 | [完整输出](../runs/phase06-20261210-183702-537961/pytest-unit-baseline.txt) |
| 完整单测回归 | `93 passed in 1.00s` | 0 | [完整输出](../runs/phase06-20261210-183702-537961/pytest-unit.txt) |
| 真实合并集成 | `6 passed in 1.14s` | 0 | [完整输出](../runs/phase06-20261210-183702-537961/pytest-integration.txt) |

三个核心模块与原有测试保持原样。[完整验收材料](../runs/phase06-20261210-183702-537961/review-package.txt)

### 阶段 06 验收记录

阶段 06 于 2026-12-10（北京时间）通过 ChatGPT 正式代码审查和验收。原有 93 项单元测试与新增 6 项真实 PDF 合并接口测试全部通过，累计 99 项自动化测试通过。

六个场景均在发送请求前生成并保存独立 Manifest。六个真实响应均为 HTTP 200 和 `application/pdf`，合并输出的文件有效性、页数、页面身份、页序及正文五项 Oracle 检查全部通过。当前覆盖范围为指定的正常合并场景。[验收单测复跑](../runs/phase06-20261210-185531-798409/pytest-unit.txt) · [验收集成复跑](../runs/phase06-20261210-185531-798409/pytest-integration.txt)

## 阶段 07「PDF 拆分接口自动化」

2026-12-10（北京时间）。开发前确认本地与远程 `master` 均为阶段 06 提交 `60e5cee`。原有 93 项单测与 6 项真实合并测试共 99 项全部通过。原有 `docqa-stirling` 容器运行正常，本机重新获取了拆分 OpenAPI 契约。[本机拆分契约](../runs/phase07-20261210-191312-022557/split-contract.json)

新增六个真实拆分场景，每次请求前保存独立输入及各组 Manifest。ZIP 逐成员校验后，按实际页面标识与预期组一对一匹配。每份输出用其原始 Manifest 执行 Oracle，全局另按页号出现次数检查完整性。六个响应均为 HTTP 200 和 `application/octet-stream` 的 ZIP，单页 `all` 返回一份 PDF。共核对 16 份输出、25 页，逐文件和全局检查均通过。[拆分用例与实际分组](split-test-cases.md)

| 验证 | 实测结果 | 退出码 |
| --- | --- | ---: |
| 开发前原有单测 | `93 passed in 1.24s`。[完整日志](../runs/phase07-20261210-191312-022557/pytest-unit-baseline.txt) | 0 |
| 开发前真实合并 | `6 passed in 0.81s`。[完整日志](../runs/phase07-20261210-191312-022557/pytest-merge-baseline.txt) | 0 |
| 完整单测回归 | `111 passed in 1.53s`，含原有 93 项和新增 ZIP 单测 18 项。[完整日志](../runs/phase07-20261210-191312-022557/pytest-unit.txt) | 0 |
| 真实合并回归 | `6 passed in 0.81s`。[完整日志](../runs/phase07-20261210-191312-022557/pytest-merge.txt) | 0 |
| 真实拆分 | `6 passed in 1.13s`。[完整日志](../runs/phase07-20261210-191312-022557/pytest-split.txt) | 0 |

本阶段共通过 123 项测试。ZIP 单测首轮发现 Windows 对归档成员名的写入规范化影响了反斜杠用例，修正测试数据后复跑通过。生成器、Oracle、Client、原有合并测试及两份样本经核对保持原样。[完整验收包](../runs/phase07-20261210-191312-022557/review-package.txt)

### 阶段 07 验收记录

阶段 07 于 2026-12-10（北京时间）通过 ChatGPT 正式代码审查和验收。本阶段新增 18 项 ZIP 辅助单测及 6 项真实拆分集成测试。全部 111 项单测、原有 6 项真实合并测试及新增 6 项真实拆分测试通过，累计 123 项。[验收单测](../runs/phase07-20261210-193443-703065/pytest-unit.txt) · [验收合并](../runs/phase07-20261210-193443-703065/pytest-merge.txt) · [验收拆分](../runs/phase07-20261210-193443-703065/pytest-split.txt)

实际检查了 16 份拆分 PDF，共 25 页。请求前保存的独立预期、一对一分组匹配、逐文件 Oracle 和全局完整性检查均已核验通过。

本机 OpenAPI 未列出 `application/octet-stream` 作为拆分成功媒体类型，六个实际响应均使用该类型返回有效 ZIP。已保留声明和实测响应证据，暂不认定为功能缺陷。[本机拆分契约](../runs/phase07-20261210-191312-022557/split-contract.json) · [实际拆分响应](../runs/phase07-20261210-191312-022557/cases/SPLIT-001/response.json)

## 阶段 08「蜕变测试（Metamorphic Testing）」

2026-12-11（北京时间）。开发前核对本地与 GitHub `master` 均为已验收的阶段 07 提交 `a3bad290409a5db5e712c4108c2d912b3ca6e375`。Git 命令连接被重置，改用 GitHub 的实时分支引用核对 SHA。启动已安装的 Docker Desktop 和原有 `docqa-stirling` 后，本机 OpenAPI 返回 200。开发前 111 项单测和 12 项真实集成测试通过。[服务检查](../runs/phase08-20261211-114908-152117/service-check.txt) · [单测基线](../runs/phase08-20261211-114908-152117/pytest-unit-baseline.txt) · [集成基线](../runs/phase08-20261211-114908-152117/pytest-integration-baseline.txt)

新增 4 项真实蜕变用例，覆盖逐页拆分重建、不等长拆分重建、合并结合律与改变分组顺序。各场景分别完成 2、2、4、3 次请求，全部为 HTTP 200。3 个拆分响应均为 `application/octet-stream` 的有效 ZIP，8 个合并响应均为 `application/pdf`。两轮运行均核对了请求前写好的独立 Manifest、分片一对一匹配、全局页面出现次数及中间和最终产物的 Oracle 检查。[场景与逐步结果](metamorphic-test-cases.md)

| 验证 | 实际结果 | 退出码 |
| --- | --- | ---: |
| 原有单测 | `111 passed in 1.30s`。[日志](../runs/phase08-20261211-114908-152117/pytest-unit.txt) | 0 |
| 原有真实合并 | `6 passed in 0.68s`。[日志](../runs/phase08-20261211-114908-152117/pytest-merge.txt) | 0 |
| 原有真实拆分 | `6 passed in 0.82s`。[日志](../runs/phase08-20261211-114908-152117/pytest-split.txt) | 0 |
| 新增蜕变测试 | `4 passed in 1.21s`。[日志](../runs/phase08-20261211-114908-152117/pytest-metamorphic.txt) | 0 |
| 完整真实集成回归 | `16 passed in 2.01s`。[日志](../runs/phase08-20261211-114908-152117/pytest-integration.txt) | 0 |

累计 127 个不同测试通过。阶段 08 的验证范围是固定小样本的页面完整性、页序和预设正文。本机 OpenAPI 与拆分响应媒体类型的差异已留证，本次 ZIP 和 PDF 功能检查通过。阶段08随后经 ChatGPT 正式代码审查及验收通过，具体验收结论见下方正式验收记录。[完整验收包](../runs/phase08-20261211-114908-152117/review-package.txt)

### 阶段 08 正式验收记录

- 2026-12-11，阶段 08 通过 ChatGPT 正式代码审查和验收。
- 四项蜕变测试全部通过。
- 111 项单元测试、6 项合并测试、6 项拆分测试、4 项蜕变测试全部通过。
- 共 127 项不同测试通过。
- 阶段 08 代码已提交并推送至 GitHub `master`。
- 提交 SHA 为 `9c81fa090287698a5b481691ec92a42e681ffd95`。

## 阶段 09「异常及扩展测试」

2026-12-11（北京时间）。开发前核对本地和远程 `master` 均为阶段 08 的验收文档提交 `f0510805dde0def76dbd6e49bd2b1e5d8e91b9ae`。启动现有 Docker Desktop 和原 `docqa-stirling` 容器后，取得 Stirling PDF 3.5.0 的本机 OpenAPI。开发前 111 项单测与 16 项集成测试全部通过。[服务检查](../runs/phase09-20261211-132217-549936/service-check.txt) · [本机四接口契约](../runs/phase09-20261211-132217-549936/openapi-contracts.json)

新增独立角度检查器和 11 项离线单测。5 项旋转和 5 项重排均通过，输出分别核对了每页角度或页序以及 Oracle 五项语义检查。7 项异常断言中，非法布尔值、非法旋转角度和非法拆分页码表达式正确拒绝。缺文件时的诊断未达到预期，空文件和截断 PDF 均返回 HTTP 500，缺少必填角度却返回 90° 的 PDF，以上四项均保留 FAIL。另有 1 项越界页码探索，观察到服务保留第 1 页、忽略第 6 页。[旋转用例](rotate-test-cases.md) · [重排用例](reorder-test-cases.md) · [异常用例](negative-test-cases.md)

| 验证 | 实际结果 | 退出码 |
| --- | --- | ---: |
| 开发前单测 | `111 passed in 1.57s`。[日志](../runs/phase09-20261211-132217-549936/pytest-unit-baseline.txt) | 0 |
| 开发前集成 | `16 passed in 2.78s`。[日志](../runs/phase09-20261211-132217-549936/pytest-integration-baseline.txt) | 0 |
| 完整单测 | `122 passed in 1.27s`。[日志](../runs/phase09-20261211-132217-549936/pytest-unit.txt) | 0 |
| 旋转集成 | `5 passed in 0.53s`。[日志](../runs/phase09-20261211-132217-549936/pytest-rotate.txt) | 0 |
| 重排集成 | `5 passed in 0.51s`。[日志](../runs/phase09-20261211-132217-549936/pytest-reorder.txt) | 0 |
| 异常与探索 | `4 failed, 4 passed in 0.91s`，包含 1 项完成观察的探索。[日志](../runs/phase09-20261211-132217-549936/pytest-negative.txt) | 1 |
| 完整集成 | `4 failed, 30 passed in 2.85s`，共收集 34 项。[日志](../runs/phase09-20261211-132217-549936/pytest-integration.txt) | 1 |

最终有 155 个不同的回归用例，151 项通过、4 项失败。Pytest 另收集 1 项探索，单独报告。四项失败均通过独立 curl 复核，真实合并对照和原服务健康检查正常。阶段 09 随后通过 ChatGPT 正式审查和证据验收，具体验收结论见下方正式验收记录。[完整验收包](../runs/phase09-20261211-132217-549936/review-package.txt)

### 阶段 09 正式验收记录

2026-12-11（北京时间），阶段 09 通过 ChatGPT 源码审查与上传证据复核。ChatGPT 的复审范围为源码和上传证据，本机 Docker 服务的执行结果来自本地回归记录。

- 122 项单元测试、原有 16 项集成测试、新增 5 项旋转测试和 5 项页面重排测试通过。
- 7 项异常回归测试中 3 项通过、4 项失败。共 155 项不同回归测试，151 项通过、4 项失败，通过率为 97.42%。
- NEG-008 为探索性测试，观察到服务忽略越界页 6 并保留 A001。该观察单独统计。

| 已知失败 | 验收结论 |
| --- | --- |
| NEG-002 | 缺少 `fileInput` 时返回 HTTP 400，错误提示指向 PDF 损坏，缺参诊断不符合预期。 |
| NEG-003 | 空 PDF 返回 HTTP 500，疑似异常输入处理缺陷。 |
| NEG-004 | 损坏 PDF 返回 HTTP 500，疑似异常输入处理缺陷。 |
| NEG-006 | 省略必填的 `angle` 后返回 HTTP 200，每页有效角度均为 90°，存在契约与运行行为差异。 |

保留四项失败的原有断言及原始复现证据。四项失败的产品根因和独立缺陷数量仍待核实。本次结论限于 DocQA 已执行的回归范围，Stirling PDF 的全量测试情况超出本次验收范围。

## 阶段 10「测试证据与可视化报告」

2026-12-11（北京时间）。核对本地和远程 `master` 均为阶段 09 提交 `58649a79ee9f0cf25ea2e557671c8ed42427d269`。保存了 Docker 服务关闭时的预检证据与 122 项单测结果。恢复已安装的 Docker Desktop 和原容器后，补跑集成基线为 30 项通过、4 项失败，包含 1 项探索。失败签名及输出角度与阶段 09 一致。[初次预检](../runs/phase10-20261211-174520-149290/baseline-status.json) · [服务恢复](../runs/phase10-20261211-174948-574591/service-baseline.txt) · [集成基线核对](../runs/phase10-20261211-174948-574591/baseline-verification.json)

新增统一运行入口、JUnit 汇总、同批次证据索引和离线 HTML 报告。报告根据本轮 XML 动态计算真实统计并识别探索项，失败分析保留原始断言和本轮证据。新增报告器 31 项、运行器 8 项离线单测，全部通过。[报告设计](report-design.md) · [验收用例](report-test-cases.md)

| 最终执行 | 单测 | 集成 | 正式回归 | 退出码 |
| --- | --- | --- | --- | ---: |
| 第一轮 | 161 passed | 30 passed，4 failed | 190/194，97.94% | 1 |
| 第二轮 | 161 passed | 30 passed，4 failed | 190/194，97.94% | 1 |

NEG-002、NEG-003、NEG-004、NEG-006 均保留 FAIL。NEG-008 单独显示为 OBSERVED。两轮各验证 34 个集成用例的证据归属和 468 份独立证据文件。Chrome 离线核对了每份报告的 474 个文件链接、中文显示、390 像素布局、FAIL 筛选、NEG-006 搜索及 OBSERVED 筛选。[两轮运行核验](../runs/phase10-20261211-174948-574591/two-run-verification-final.json) · [浏览器核验](../runs/phase10-20261211-174948-574591/browser-verification-final.json) · [完整验收包](../runs/phase10-20261211-174948-574591/review-package.txt)

### 阶段 10 复审修复

2026-12-11（北京时间）。复现并修复 JUnit 数量或明细不完整时误判 PASS，以及通信异常被计为普通运行失败的问题。报告保留有效 JUnit 记录，逐组检查声明数量，并在证据分析后判定整体状态。已确认通信异常、必需测试集记录不完整或 NEG-008 探索证据不足时返回 ERROR、退出码 2。普通断言及真实 HTTP 500 继续保留原始 FAIL。[修复前日志](../runs/phase10-20261211-182124-779259/pytest-before-final.txt) · [修复后专项](../runs/phase10-20261211-182124-779259/pytest-after-targeted.txt)

相较首次阶段 10 回归新增 21 项单测。专项 60 项、全部单测 182 项通过。两轮真实集成均为 30 项通过、4 项失败，通过项中的 NEG-008 完成观察并单列。两轮正式回归均为 211/215，98.14%，入口退出码 1。四项已知失败和响应诊断与阶段 09 一致。每轮核对 468 份独立证据，首次阶段 10 的历史证据保留。[实测核验](../runs/phase10-20261211-182124-779259/two-run-verification-final.json) · [第一轮报告](../runs/phase10-20261211-183116-312783/report.html) · [第二轮报告](../runs/phase10-20261211-183124-751582/report.html) · [复审验收包](../runs/phase10-20261211-182124-779259/review-package.txt)

### 阶段 10 正式验收记录

2026-12-11（北京时间），阶段 10 通过 ChatGPT 正式复审。ChatGPT 独立提取新版源码，运行本阶段新增的 60 项报告器和运行器专项单测，全部通过，并独立验证了两项报告判定修复。JUnit 记录不完整、证据确认通信异常或探索证据不足时，整体状态为 ERROR，退出码 2。正常业务断言失败及真实 HTTP 500 保留 FAIL。

| 本机统一入口 | 单元测试 | 正式集成回归 | 单独观察 | 正式回归 | 退出码 |
| --- | --- | --- | --- | --- | ---: |
| 第一轮 | 182 项通过 | 33 项中 29 项通过、4 项失败 | NEG-008，OBSERVED | 211/215，98.14% | 1 |
| 第二轮 | 182 项通过 | 33 项中 29 项通过、4 项失败 | NEG-008，OBSERVED | 211/215，98.14% | 1 |

两轮均保留 NEG-002、NEG-003、NEG-004、NEG-006 的失败及原始证据。每轮索引只包含本轮证据，共 468 份用例证据和 474 个独立文件链接。98.14% 的统计范围是实际执行的 215 项 DocQA 正式回归，包含 DocQA 自身的 182 项单元测试。Stirling PDF 的全量功能通过率超出本次统计范围。[两轮独立核验](../runs/phase10-20261211-182124-779259/two-run-verification-final.json) · [文件链接核验](../runs/phase10-20261211-182124-779259/browser-verification-final.json)

## 阶段 11「真实历史缺陷研究与回归测试」

2026-12-11（北京时间）。核对本地与远程 `master` 为 `8f3b9016601d149111665592aa13f25e45303759`。原容器和镜像版本 3.5.0 ultra-lite 经检查，本机 OpenAPI 返回 HTTP 200。独立基线为 182 项单测通过、集成 30 项通过和 4 项已知失败，含 NEG-008。正式回归 211/215，统一入口退出 1。[预检](../runs/phase11-study-20261211-185511-741267/preflight.txt) · [基线核验](../runs/phase11-study-20261211-185511-741267/baseline-verification.json)

选定 Stirling PDF #4810，核对 v1.5.0 旧实现、PR #4813、合并提交、v1.6.0 发布记录与当前镜像源码。调查了 #4233、#5869、#4823 等候选。新增 3 项真实 HIST 回归，覆盖 LF、CRLF 和显式顺序优先级。新增 5 项离线单测，覆盖报告关联、失败分类、运行批次隔离和人工错序检测。人工对照仅 `page_order` 为 FAIL。[历史研究与四项既有缺陷记录](historical-defect-study.md) · [人工对照](../runs/phase10-20261211-190532-346187/tmp-unit/test_synthetic_wrong_merge_ord0/fault-injection-result.json)

| 验证 | 实际结果 | 退出码 |
| --- | --- | ---: |
| 专项单测 | 65 项通过 | 0 |
| 单独真实 HIST 集成 | 3 项通过 | 0 |
| 完整单测 | 187 项通过 | 0 |
| 第一轮统一入口 | 单测 187 项通过，集成 33 项通过、4 项失败，含 1 项探索。正式回归 219/223，98.21% | 1 |
| 第二轮统一入口 | 单测 187 项通过，集成 33 项通过、4 项失败，含 1 项探索。正式回归 219/223，98.21% | 1 |

原有四项失败 NEG-002、NEG-003、NEG-004、NEG-006 的响应诊断一致，NEG-008 单列为 OBSERVED。两轮各核验 519 份独立证据与 525 个实际报告链接。NEG-006 的必填标注与字段默认 90° 的冲突已由当前源码确认。两个 HTTP 500 的共同底层原因仍待核实。[第一轮报告](../runs/phase10-20261211-190532-346187/report.html) · [第二轮报告](../runs/phase10-20261211-190541-037843/report.html) · [两轮核验](../runs/phase11-study-20261211-185511-741267/final-verification.json) · [复审验收包](../runs/phase11-study-20261211-185511-741267/review-package.txt)

### 阶段 11 正式验收记录

2026-12-11（北京时间），阶段 11 通过 ChatGPT 正式源码审查和证据验收。独立复审核实了上游 Issue #4810、PR #4813、历史版本源码及修复发布记录，并独立执行 65 项相关离线单测，全部通过。复审还解码并解析了两轮共 6 份实际请求正文及 6 份输出 PDF，确认上传顺序、`fileOrder`、表单字段、输出页序及正文均与预期一致。

独立解析两轮 JUnit XML、`summary.json`、`evidence-index.json` 和 HTML 后，确认每轮均为 187 项单测通过、36 项正式集成回归中 32 项通过和 4 项失败，三项历史缺陷回归全部通过。共 223 项正式回归，219 项通过，综合通过率为 98.21%。该统计包含 DocQA 自身单测。NEG-008 另记为 OBSERVED，两轮各有 519 份用例证据和 525 个独立文件链接。

NEG-002、NEG-003、NEG-004、NEG-006 保留原断言与失败证据。复审核实了 NEG-006 请求模型对 `angle` 的必填标注与字段初始值 90°。1.5.0 的结论限于上游报告和源码分析，真实接口验证使用 3.5.0 ultra-lite。人工错序 PDF 只用于证明 Oracle 的顺序检测能力。[研究与限制](historical-defect-study.md) · [两轮证据核验](../runs/phase11-study-20261211-185511-741267/final-verification.json)
