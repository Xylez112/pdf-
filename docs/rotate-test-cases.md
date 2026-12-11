# PDF 旋转测试用例

验证 Stirling PDF 旋转后的每页有效角度及 PDF 语义。使用本机 `docqa-stirling` 的 `3.5.0-ultra-lite` 镜像，Python 3.14.4、pypdf 7.3.1、Pytest 9.2.0。阶段 01 保存了接口声明，本轮补充真实响应。[历史契约](api-contract.md) · [本机原始 OpenAPI](../runs/phase09-20261211-132217-549936/openapi.json)

## 接口与判定

- 本机 OpenAPI 声明 `POST /api/v1/general/rotate-pdf` 使用 multipart。角度 `angle` 是必填整数，枚举为 0、90、180、270，正值顺时针叠加到所有页面。上传使用 `fileInput`，成功响应为 HTTP 200、`application/pdf`。[四接口契约摘录](../runs/phase09-20261211-132217-549936/openapi-contracts.json)
- 所有场景各自生成 R001、R002、R003 三页，每页正文为 `<页面 ID>-CONTENT`。先检查输入 Manifest 和实际有效角度，再在请求前固定输出 Manifest 与 `rotation-expected.json`。预期按 `(初始角度 + 请求角度) % 360` 计算。
- 输出须为 HTTP 200、`application/pdf`，正文以 `%PDF-` 开头。Oracle 检查文件有效性、页数、身份、物理页序和正文。旋转检查独立读取各页 `/Rotate`，依赖 pypdf 的页树继承处理，缺少属性时使用 0°。[pypdf PageObject 文档](https://pypdf.readthedocs.io/en/stable/modules/PageObject.html#pypdf._page.PageObject.rotation)

## 独立预期与实际结果

| 用例 | 输入有效角度与请求参数 | 预期每页角度 | 实际每页有效角度 | 结论 |
| --- | --- | --- | --- | --- |
| ROT-001 零角度 | 初始 0°，`angle=0` | 0° | 0°、0°、0° | PASS。[角度结果](../runs/phase09-20261211-132217-549936/cases/ROT-001/output-rotation.json) |
| ROT-002 旋转 90° | 初始 0°，`angle=90` | 90° | 90°、90°、90° | PASS。[角度结果](../runs/phase09-20261211-132217-549936/cases/ROT-002/output-rotation.json) |
| ROT-003 旋转 180° | 初始 0°，`angle=180` | 180° | 180°、180°、180° | PASS。[角度结果](../runs/phase09-20261211-132217-549936/cases/ROT-003/output-rotation.json) |
| ROT-004 旋转 270° | 初始 0°，`angle=270` | 270° | 270°、270°、270° | PASS。[角度结果](../runs/phase09-20261211-132217-549936/cases/ROT-004/output-rotation.json) |
| ROT-005 叠加归一化 | pypdf 构造每页初始 90°，`angle=270` | 0° | 原始值均为 360°，有效值均为 0° | PASS。[输入角度](../runs/phase09-20261211-132217-549936/cases/ROT-005/input-rotation.json) · [输出角度](../runs/phase09-20261211-132217-549936/cases/ROT-005/output-rotation.json) |

五个真实响应均为 HTTP 200 和 PDF，全部 15 页按场景匹配独立角度预期，输入和输出的 Oracle 五项检查均通过。ROT-005 的 pypdf 处理只用于构造输入，实际输出来自 Stirling PDF。

## 运行与证据

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_rotation.py -v
.\.venv\Scripts\python.exe -m pytest tests/integration/test_rotate.py -v
```

新增离线单测覆盖缺少旋转属性、三个四分之一转角、按页归一化、父节点继承与子页覆盖、预期相加、角度不符、缺页和文件不可读。单独运行 `11 passed in 0.36s`，真实旋转 `5 passed in 0.53s`，退出码均为 0。每项证据包含输入 PDF 和 Manifest、输入及输出角度、独立预期、请求、响应原件和 Oracle JSON。[离线日志](../runs/phase09-20261211-132217-549936/pytest-rotation-unit.txt) · [旋转日志](../runs/phase09-20261211-132217-549936/pytest-rotate.txt) · [两轮证据回读](../runs/phase09-20261211-132217-549936/evidence-verification.json)

本轮核查有效旋转元数据和标记正文。使用内容变换矩阵取得的视觉等效旋转需要单独核对视觉效果，元数据差异本身不足以判为产品缺陷，也不会替代已定义的角度断言。异常角度和缺参结果另见[异常用例](negative-test-cases.md)。
