# 阶段 02 固定验收样本

2026-12-09（北京时间）。用 ReportLab 生成，使用 pypdf 严格模式从磁盘独立回读。

| PDF | Manifest | 实际页数 | 实际页面 ID 顺序 |
| --- | --- | --- | --- |
| [A.pdf](A.pdf) | [A.manifest.json](A.manifest.json) | 2 | A001、A002 |
| [B.pdf](B.pdf) | [B.manifest.json](B.manifest.json) | 2 | B001、B002 |
| [C.pdf](C.pdf) | [C.manifest.json](C.manifest.json) | 4 | C001、C002、C003、C004 |

- [生成前写明的固定预期](expected-samples.json)和[实际回读结果](sample-readback.json)包含每页完整的标识、正文以及顺序。实际的 PDF 文本和 Manifest 均与固定预期匹配。
- [八页顶部渲染预览](preview.png)由 Poppler 生成。工具输出 Symbol 和 ArialUnicode 的显示字体提示，退出码为 0，八页实际绘制的标识与正文均清晰可读。
- [环境与依赖安装](environment.txt)、[生成器测试输出](pytest.txt)、[实现前预期失败记录](pytest-before-implementation.txt)。
- [开工前文件 SHA-256](original-files.json)包含阶段 01 的证据和原有样本，供检查文件保全。
