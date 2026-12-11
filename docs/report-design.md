# 阶段 10 · 回归执行与离线报告设计

## 运行入口

在项目根目录启动现有 Stirling PDF 服务后执行以下命令。

```powershell
.\.venv\Scripts\python.exe run_tests.py
```

入口直连本机 OpenAPI 进行服务检查，通过当前解释器以参数列表分别启动单测和集成测试。两组 Pytest 各自保存完整输出和 JUnit XML。即使出现断言失败，入口仍从实际结果生成 JSON 和 HTML。入口输出运行目录及产物绝对路径。

| 退出码 | 运行结果 |
| --- | --- |
| 0 | 必需测试集记录完整，全部通过，已记录的探索结果均有可核实证据 |
| 1 | 运行记录完整，有测试断言失败 |
| 2 | 服务或进程异常、JUnit 缺失或不一致、必需测试集无有效记录、存在 ERROR 或 SKIP、证据确认通信异常，或探索证据不足 |
| 3 | 报告或运行元数据生成失败，已写出的原始日志和 XML 可继续复查 |

## 数据与统计

Pytest 的 JUnit XML 提供测试标识、模块、耗时、失败信息和执行状态。入口使用 xunit1 以保留测试文件属性。原始统计逐条计入 JUnit 测试记录。正式回归以测试标识去重，重复项按 ERROR、FAIL、SKIP、PASS 的顺序保留最严重状态，报告提示重复。其他模块的真实执行结果归入「其他」。

单元与集成是两个必需测试集，各自需要至少一条有效 `testcase`。报告逐一核对每个 `testsuite` 的 `tests` 声明与实际明细数量。若同时声明 `failures`、`errors` 或 `skipped`，也核对对应元素。Pytest 可能为同一用例的断言失败和清理异常写入两条明细，因此先检查原始数量，再按用例去重。报告根据文件内容验证数量。[Pytest JUnit 实现](https://github.com/pytest-dev/pytest/blob/main/src/_pytest/junitxml.py)

正式回归通过率为 PASS 数量除以有记录的不同正式回归用例数。分母包含已记录的 FAIL、ERROR 和 SKIP。JUnit 缺失或不一致时，报告保留成功读取的结果，显示 ERROR 并展开「统计范围不完整」提示。零分母显示短横线。NEG-008 由测试文件和函数名识别，单独显示原始执行状态与观察结论。可核实本轮结果及响应时显示 OBSERVED。原始 PASS 缺少可核实的观察时，展示 INCOMPLETE，并将本轮判为 ERROR。

失败分析读取各用例的独立预期、实际响应和检查字段，并保留 JUnit 原始失败信息。阶段 09 已知失败需匹配本轮状态码、媒体类型和相应诊断。NEG-006 还从本轮实际 PDF 读取三页有效角度并核对请求确实省略 angle。历史标记只说明可观察特征一致，产品根因和独立缺陷数量仍待核实。

本轮失败证据分析完成后再判定运行状态。合并读取 `failure.json` 的 `category=communication` 和 Client 异常类型，拆分读取 `failure.json` 的 `stage=communication`，蜕变读取 `relation-result.json` 中带 Client 异常类型的 `[transport]` 记录，阶段 09 读取 `request-error.json` 的 `category=transport`。用例保留 Pytest 原始 FAIL 和正式回归统计，已确认的通信异常使本轮返回 ERROR。若同一步保存了 HTTP 响应，则按响应判定。普通断言失败和 NEG-003、NEG-004 的 HTTP 500 均按原失败类别记录。

## 证据范围与可移植性

每次运行独占一个 `runs/phase10-YYYYMMDD-HHMMSS-ffffff/`。入口将同一时间戳映射为阶段 06 至 09 的目录名，以已有环境变量交给原 fixture。fixture 仍独占创建 `cases/`。报告根据本轮映射和用例标识读取证据。MR-003、MR-004 和 NEG-008 有显式函数名映射。

`evidence-index.json` 保存本轮阶段目录、用例归属及真实文件链接。链接从报告目录计算相对位置，项目整体移动后可继续访问。读取时校验目录和文件实际归属，拒绝任意本机路径、越界路径、链接以及带协议的正文引用。JSON 解析、输出文件签名及可用的正文长度元数据用于发现证据异常。缺失和损坏的证据显示提示，原始 Pytest 结果按事实保留。

## 报告布局与参考来源

HTML 使用项目内模板、内联样式和静态筛选代码。运行概览、模块统计、失败分析、探索观察与用例证据可直接离线访问。动态文本经过 HTML 转义，证据路径按 URL 编码。

- Pytest 提供 JUnit XML 输出。本项目使用其结构化测试记录计算数量和状态。[Pytest JUnit XML 文档](https://docs.pytest.org/en/stable/how-to/output.html#creating-junitxml-format-files)
- pytest-html 展示了单文件报告、摘要及结果明细的设计。本阶段采用这些结构思路，证据映射和回归口径由 DocQA 实现。[pytest-html 开源项目](https://github.com/pytest-dev/pytest-html) · [离线报告设计参考](https://pytest-html.readthedocs.io/en/latest/user_guide.html#creating-a-self-contained-report)
