# PDF 质量校验器专项测试

## 目标与数据构造

验证 `validate_pdf` 能识别真实 PDF 中的缺页、重复页、错序、标识和正文错误，并能把无效 Manifest 作为配置错误抛出。专项测试使用人工构造的输入。

`tests/unit/test_oracle.py` 先将用例预设写入独立的 Manifest，再用 ReportLab 按用例提供的文本行逐页写出 A4 PDF。这样可以构造正式生成器会拒绝的重复 ID 和多标识。调用校验器前，每个用例用 pypdf 严格模式重新打开磁盘文件，并核对逐页逐行内容。输入文件由 Pytest 的 `tmp_path` 管理。

PDF 用例比较全部五项状态，并检查 `passed` 与状态一致及结果能通过标准 JSON 往返。配置错误用例检查异常类型和原因。报告中的实测值来自用例的明确断言，运行记录保留了每个用例的结果。

## 执行记录

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit -v
```

| 运行 | 实际输出 | 退出码 |
| --- | --- | ---: |
| 开发前基线 | `30 passed in 0.43s`，24 项生成器测试和 6 项冒烟。 | 0 |
| 最终回归 | `49 passed in 0.78s`，原有 30 项和新增 19 项全部通过。 | 0 |

[完整基线输出](../runs/phase04-20261209-190621-332/pytest-baseline.txt) · [完整回归输出](../runs/phase04-20261209-190621-332/pytest.txt)

## PDF 场景

下表状态按 **文件有效性 / 页数 / 身份 / 顺序 / 正文** 排列。`P` = `PASS`，`F` = `FAIL`，`N` = `NOT_CHECKED`。仅正常四页用例预期 `passed=true`。

| 场景 | 预期 | 实测 | 用例结论 |
| --- | --- | --- | --- |
| 4.1 正常四页 | `P/P/P/P/P`，实际顺序为 A001、A002、B001、B002。 | `P/P/P/P/P`，顺序一致，`passed=true`，错误列表为空。 | PASS |
| 4.2 缺失 A002 | `P/F/F/F/N`，实际 1 页，缺失 A002。 | `P/F/F/F/N`，报告预期 2 页、实际 1 页，缺失列表为 `["A002"]`。 | PASS |
| 4.3 A001 重复 | `P/P/F/F/N`，重复 A001、缺失 A002，两页正文均未检查。 | `P/P/F/F/N`，报告 A001 出现 2 次，未检查正文页码为 `[1, 2]`。 | PASS |
| 4.4 第二页为 X999 | `P/P/F/F/N`，意外 X999、缺失 A002。 | `P/P/F/F/N`，两类 ID 分开记录，第二页正文未检查。 | PASS |
| 4.5 A002、A001 逆序 | `P/P/P/F/P`，仅顺序失败，定位第 1 页。 | `P/P/P/F/P`，第 1 页预期 A001、实际 A002，正文错误为空。 | PASS |
| 4.6 缺少标识 | `P/P/F/F/N`，实际 ID 为 `null`，定位第 1 页。 | `P/P/F/F/N`，`actual_page_ids=[null]`，第 1 页报告缺少页面标识并跳过正文。 | PASS |
| 4.7 同页两条标识 | `P/P/F/F/N`，实际 ID 为 `null`，报告多条标识。 | `P/P/F/F/N`，第 1 页报告存在 2 行页面标识，未选取其中任一 ID。 | PASS |
| 4.8 标识含 `EXTRA` | `P/P/F/F/N`，不可提取出 A001。 | `P/P/F/F/N`，`actual_page_ids=[null]`，第 1 页报告标识格式错误。 | PASS |
| 4.9 正文缺失 | `P/P/P/P/F`，定位第 1 页 A001 和完整预期正文。 | `P/P/P/P/F`，`content_errors` 记录第 1 页、A001 和 `DOCQA_BODY:A001-CONTENT`。 | PASS |
| 4.10 正文仅前缀相同 | `P/P/P/P/F`，带 `-EXTRA` 的正文不满足完整行。 | `P/P/P/P/F`，第 1 页的正文错误记录了 A001 和完整预期行。 | PASS |
| 4.11 A001 与 A010 | `P/P/F/F/N`，缺失 A001、意外 A010。 | `P/P/F/F/N`，实际 ID 保留为 `["A010"]`，分别记录缺失与意外 ID。 | PASS |

除 4.1 外，以上所有 PDF 用例实际均返回 `passed=false`，并验证了 JSON 可序列化。

## Manifest 场景

下列用例均使用已独立回读的有效 PDF，与故意构造的无效配置配对。

| 场景 | 预期 | 实测异常及消息要点 | 用例结论 |
| --- | --- | --- | --- |
| 4.12 重复页面 ID | `ValueError`，指出重复的 ID。 | `ValueError`，含 `page_id 重复：A001`。 | PASS |
| 4.13 页数不一致 | `ValueError`，指出 `page_count` 与 `pages` 长度不一致。 | `ValueError`，消息匹配该原因。 | PASS |
| 4.14 非法 `schema_version` | 版本为 `2` 时抛出 `ValueError`，指出支持的版本。 | `ValueError`，含 `schema_version 必须是整数 1`。 | PASS |
| 4.15 非法 `page_id` | `ValueError`，指出 `page_id` 格式。 | `ValueError`，含 `page_id 必须完整匹配`。 | PASS |
| 4.16 空 `expected_text` | `ValueError`，指出正文为空。 | `ValueError`，含 `expected_text 必须是非空的单行字符串`。 | PASS |
| 4.17 非法 `document_id` | `ValueError`，指出 `document_id` 格式。 | `ValueError`，含 `document_id 必须完整匹配`。 | PASS |
| 4.18 布尔 `schema_version` | 版本为 `true` 时抛出 `ValueError`。 | `ValueError`，含 `schema_version 必须是整数 1`。 | PASS |
| 4.19 布尔 `page_count` | 单页的页数为 `true` 时抛出 `ValueError`。 | `ValueError`，含 `page_count 必须是正整数`。 | PASS |

## 缺陷和覆盖边界

这 19 个场景未发现校验器缺陷，`docqa/oracle.py` 与原有样本保持原样。人工反例验证的是 DocQA 的判定能力。

本阶段未系统覆盖同一文件混合多种错误时的诊断优先级、更多 Manifest 字段类型组合，以及加密或扫描件等输入。Stirling PDF 接口行为未参与本次验证。
