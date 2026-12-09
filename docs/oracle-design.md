# PDF 文档质量校验器

## 用途与调用方式

校验器根据调用方事先定义的 Manifest，检查实际 PDF 的可读性、页数、页面身份、页序和正文标记。预期值只取自 Manifest。

`validate_pdf(pdf_path, manifest_path) -> dict` 接收实际 PDF 路径和独立 Manifest 路径，两者都支持 `str` 或 `Path`。返回可 JSON 序列化的字典。调用不会修改输入文件。

```python
from docqa.oracle import validate_pdf

result = validate_pdf("runs/example/output.pdf", "runs/example/expected.manifest.json")
print(result["passed"], result["checks"])
```

## Manifest 格式

沿用生成器的 UTF-8 JSON 版本 1。下面是一份单页预期。

```json
{
  "schema_version": 1,
  "document_id": "DOC_A",
  "page_count": 1,
  "pages": [{"page_id": "A001", "expected_text": "DOCQA_BODY:A001-CONTENT"}]
}
```

| 字段 | 验证规则 |
| --- | --- |
| `schema_version` | 当前支持整数 `1`。 |
| `document_id` | 完整匹配 `[A-Za-z0-9][A-Za-z0-9_-]*`，用于标识这份预期。 |
| `page_count` | 正整数，等于 `pages` 的长度。 |
| `pages` | 页面对象列表，数组顺序定义预期页序。 |
| `pages[].page_id` | 与 `document_id` 使用相同的 ID 格式，文档内唯一。 |
| `pages[].expected_text` | 非空单行字符串，填写完整正文标记，例如 `DOCQA_BODY:A001-CONTENT`。 |

先验证 Manifest，再打开 PDF。Manifest 不存在或无法读取时，传播文件异常，例如 `FileNotFoundError` 或 `PermissionError`。JSON 无法解析、编码错误或字段不合规时，抛出带具体原因的 `ValueError`。调用方应将这些异常归为测试配置问题。

## 五项检查

| 检查 | 条件及诊断 |
| --- | --- |
| `file_validity` | 用 `PdfReader(..., strict=True)` 读取 PDF 及页面文本。缺失、空文件或明确的读取和解析错误产生 `FAIL`，后续检查均为 `NOT_CHECKED`。 |
| `page_count` | 实际页数与预期页数相同。失败时报告两个数值。 |
| `page_identity` | 每个实际页恰好有一行完整合法的 `DOCQA_PAGE_ID:<ID>`，且没有缺页、重复页或未预期页。逐页记录缺失、多行或非法标记，使用 `Counter` 保留重复次数。 |
| `page_order` | 按实际页序逐项比较页面 ID，无法识别的页面保留 `null`。报告第一处不符的页码、预期及实际值。 |
| `content` | 按页面 ID 对应 Manifest 正文，与 `extract_text().splitlines()` 得到的各行完整比较。有明确缺失时为 `FAIL`。没有明确失败但存在无法验证的正文时为 `NOT_CHECKED`。 |

缺少预期页面时，其正文无从核实。实际页面的 ID 无法唯一识别、未在 Manifest 中声明或在实际 PDF 内重复时，跳过该页正文，记录其 1 起始页码。其他可对应的实际页面仍会检查。纯页序变化由顺序检查报告，正文仍按页面 ID 对应。严格模式的行为见 [pypdf 文档](https://pypdf.readthedocs.io/en/stable/user/robustness.html)。

- `PASS` 表示该项已检查且符合预期。
- `FAIL` 表示已发现不满足要求的情况。
- `NOT_CHECKED` 表示缺少可靠的检查前提。只有五项均为 `PASS`，`passed` 才为 `true`。

## 返回字段

| 字段 | 含义 |
| --- | --- |
| `passed`、`checks` | 总体布尔结论和五项检查的状态。 |
| `expected_page_count`、`actual_page_count` | 预期和实际页数。PDF 无法读取时实际页数为 `null`。 |
| `expected_page_ids`、`actual_page_ids` | 预期和实际的有序 ID 列表。不可识别的实际页在原位置保留 `null`。 |
| `missing_page_ids`、`duplicate_page_ids`、`unexpected_page_ids` | 分别记录缺失、重复、未预期的 ID。缺失列表沿用预期顺序，重复及未预期列表按第一次出现排序。重复次数写入错误摘要。 |
| `page_id_errors` | 每项含 `page_number` 和 `reason`，定位实际页的标识错误。 |
| `content_errors` | 每项含 `page_number`、`page_id` 和 `expected_text`，指出缺少哪一行正文。 |
| `content_not_checked_pages` | 页码列表，记录实际存在但无法对应预期正文的页面。 |
| `errors` | 面向测试人员的错误摘要。 |

以上页码均从 1 开始。无法读取时，各实际页诊断列表为空，状态说明这些检查未执行。

## 已知限制

验证范围是 DocQA 生成的 ASCII 文本标记。正文校验要求预期行存在，视觉版式、图像和扫描件内容、PDF 标题与数字签名均不在检查范围。校验器接收的输入没有密码参数。无法归类为文件读取或解析错误的异常会向调用方传播。

本阶段执行基础冒烟测试。页面缺失、重复、错序和正文缺失的系统反例测试留待用户指定后续阶段。
