# 阶段 01 本机诊断证据

采集于 2026-12-08（北京时间），目标为 `http://localhost:8080`。

- [环境命令和关键输出](environment.txt)与[阶段开始时原有文件的 SHA-256](original-files.json)。
- [Swagger 初始化脚本](swagger-initializer.js)、[Swagger 配置 JSON](swagger-config.json)、[未修改的 OpenAPI JSON](openapi.json)和它们的 `*.headers.txt` 响应头文件。
- [响应格式及页数检查](observations.json)，依据原始响应体、`pdfinfo` 和 ZIP 读取结果。没有解压 ZIP 到项目目录。

| 场景 | 实际请求 | 实际响应头和状态 | 原始响应体 |
| --- | --- | --- | --- |
| 合并两份原样本 | [merge-ok](merge-ok.request.json) | [HTTP 200](merge-ok.response.json) | [PDF 正文](merge-ok.body.pdf) |
| 非法布尔值 | [merge-invalid-bool](merge-invalid-bool.request.json) | [HTTP 400](merge-invalid-bool.response.json) | [Problem JSON 正文](merge-invalid-bool.body.bin) |
| 单页样本拆分 | [split-one-page](split-one-page.request.json) | [HTTP 200](split-one-page.response.json) | [ZIP 正文](split-one-page.body.bin) |
| 独立双页输入拆分 | [split-two-pages](split-two-pages.request.json) | [HTTP 200](split-two-pages.response.json) | [ZIP 正文](split-two-pages.body.bin) |

请求 JSON 记录实际请求方法、URL、请求头、表单值、上传顺序和文件 SHA-256。响应 JSON 记录实际状态码、响应头、正文文件名和 SHA-256。`.bin` 文件保留服务器发送的原始字节，实际格式见 `observations.json`。

本次用已安装的 Python 执行 [http_probe.py](http_probe.py)。脚本只用于本阶段诊断，调用 Requests 并用已有的 PyMuPDF 制备一份[独立的临时两页输入](split-input-2-pages.pdf)。复现时应将脚本放入新的 `runs/` 子目录，在项目根目录运行并保留原证据。
