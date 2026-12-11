# PDF 蜕变测试用例

蜕变测试根据输入或操作路径的变化，验证两次执行应该满足的关系。本阶段验证拆分与合并组合后，页面能否保持原有内容和顺序，或按指定规则改变顺序。每条路径的产物先单独与独立预期比较，再比较路径之间的关系。[蜕变测试综述](https://hub.hku.hk/handle/10722/254895)

## 环境和接口

- 2026-12-11（北京时间），Windows，Python 3.14.4，Pytest 9.2.0，Stirling PDF `3.5.0-ultra-lite`，容器 `docqa-stirling`。
- 合并调用 `POST /api/v1/general/merge-pdfs`，以 multipart 重复上传 `fileInput`，表单为 `sortType=orderProvided`、`removeCertSign=true`、`generateToc=false`。本轮每次合并均收到 HTTP 200、`application/pdf` 和带 `%PDF-` 文件头的 PDF。
- 拆分调用 `POST /api/v1/general/split-pages`，以 multipart 上传单个 `fileInput` 并传入 `pageNumbers`。本次本机 OpenAPI 列出的成功媒体类型含 `application/zip`，三个用例实际均收到 HTTP 200 和含有效 ZIP 的 `application/octet-stream`。测试接受这两种媒体类型，并读取 ZIP 结构和成员验证正文格式。[本机 OpenAPI 摘录](../runs/phase08-20261211-114908-152117/openapi-merge-split.json)

## 独立预期与实际结果

每页正文固定为 `<页面 ID>-CONTENT`，Manifest 使用版本 1 并保存完整的 `DOCQA_BODY:` 标记行。输入文件生成后先通过 Oracle。所有中间和最终结果的 Manifest 均在首个 HTTP 请求前按固定页面配置和操作规则保存。对拆分响应，先用现有 ZIP 解析器验证和读取，再按实际页面 ID 及其出现次数匹配尚未使用的预期分组。Oracle 检查每组的物理页序和正文，另按出现次数核对全局页面完整性。重建时按预期分组序号排列已匹配的真实分片。

| 用例 | 输入与独立预期 | 实际操作和结果 | 请求数 | 结论 |
| --- | --- | --- | ---: | --- |
| MR-001 逐页拆分重建 | A001 至 A012。预期 12 个单页分组，重建为原 12 页 | 拆分 `all` 得到 12 份单页 PDF，逐份匹配并通过 Oracle。按原分组顺序合并后，12 页的标识、顺序和正文与源文档一致。[证据](../runs/phase08-20261211-114908-152117/cases/MR-001/relation-result.json) | 2 | PASS |
| MR-002 不等长拆分重建 | B001 至 B006。独立分组为 B001、B002 至 B005、B006 | 拆分 `1,5` 得到 1、4、1 页的三份 PDF，组内页序、正文及全局计数通过。按原组顺序重建为 B001 至 B006，原 Manifest 的五项检查通过。[证据](../runs/phase08-20261211-114908-152117/cases/MR-002/relation-result.json) | 2 | PASS |
| MR-003 合并结合律 | A 为 A001、A002，B 为 B001、B002，C 为 C001、C002、C003。分别预期 AB、BC 和共同的七页最终顺序 | 实际执行 `A+B→AB`、`AB+C→Left`、`B+C→BC`、`A+BC→Right`。AB 为 4 页，BC 为 5 页。Left 与 Right 各为 7 页，均按 A、B、C 排列并分别通过最终 Manifest 的五项检查。[证据](../runs/phase08-20261211-114908-152117/cases/MR-003/relation-result.json) | 4 | PASS |
| MR-004 改变分组顺序 | D001 至 D006，预期 P1 为 D001、D002，P2 为 D003、D004，P3 为 D005、D006。预先保存两种合并顺序 | 拆分 `2,4` 得到三份两页 PDF。先按 P1、P2、P3 合并得到 D001 至 D006，再按 P3、P1、P2 合并得到 D005、D006、D001、D002、D003、D004。两份均为 6 页，各组内顺序与正文正确，页面出现次数一致，整体页序按规则改变。[证据](../runs/phase08-20261211-114908-152117/cases/MR-004/relation-result.json) | 3 | PASS |

四项场景单独运行共收到 11 个真实 HTTP 响应，其中 3 个拆分、8 个合并。核对了 18 份拆分 PDF、共 24 页，保存了 32 份 Oracle JSON（6 份输入、18 份分片、8 份合并输出）。每份均通过文件有效性、页数、页面身份、页序和预期正文检查。完整集成回归以独立证据目录再次验证了四条关系。

## 执行与证据

从项目根目录运行，真实集成测试使用原有本机容器。

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit -v
.\.venv\Scripts\python.exe -m pytest tests/integration/test_merge.py -v
.\.venv\Scripts\python.exe -m pytest tests/integration/test_split.py -v
.\.venv\Scripts\python.exe -m pytest tests/integration/test_metamorphic.py -v
.\.venv\Scripts\python.exe -m pytest tests/integration -v
```

| 执行 | 实际结果 | 退出码 |
| --- | --- | ---: |
| 开发前单测 | `111 passed in 1.60s`。[日志](../runs/phase08-20261211-114908-152117/pytest-unit-baseline.txt) | 0 |
| 开发前集成 | `12 passed in 1.93s`。[日志](../runs/phase08-20261211-114908-152117/pytest-integration-baseline.txt) | 0 |
| 单测回归 | `111 passed in 1.30s`。[日志](../runs/phase08-20261211-114908-152117/pytest-unit.txt) | 0 |
| 合并回归 | `6 passed in 0.68s`。[日志](../runs/phase08-20261211-114908-152117/pytest-merge.txt) | 0 |
| 拆分回归 | `6 passed in 0.82s`。[日志](../runs/phase08-20261211-114908-152117/pytest-split.txt) | 0 |
| 蜕变测试 | `4 passed in 1.21s`。[日志](../runs/phase08-20261211-114908-152117/pytest-metamorphic.txt) | 0 |
| 完整集成回归 | `16 passed in 2.01s`。[日志](../runs/phase08-20261211-114908-152117/pytest-integration.txt) | 0 |

每项场景的 `relation-result.json` 串联源测试、后续测试、独立预期、请求顺序、实际产物和关系检查。每一步包含 `request.json`、`response.json` 与原始响应正文。拆分的 `split-check.json` 记录 ZIP 原始成员名、实际文件名、Manifest 匹配、Oracle 路径和全局计数。所有 PDF 校验详情写入独立的 `*.oracle-result.json`。完整回归的证据目录由 `pytest-results.json` 索引。[证据回读记录](../runs/phase08-20261211-114908-152117/evidence-verification.json) · [验收包](../runs/phase08-20261211-114908-152117/review-package.txt)

## 失败分析与范围

开发前 Docker Linux 引擎和本机 8080 一度不可用。启动已安装的 Docker Desktop 和原有容器后，本机 OpenAPI 返回 200，随后 123 项基线和各轮回归通过。拆分的媒体类型差异延续阶段 07 的观察，本轮有效 ZIP、分组和 PDF 语义校验均通过。[服务检查](../runs/phase08-20261211-114908-152117/service-check.txt)

步骤失败时，证据区分通信错误、HTTP 状态异常、响应格式错误、ZIP 解析失败、中间或最终 PDF 校验失败、关系断言失败及测试配置或代码错误。已完成步骤的原始证据和失败位置会留在场景目录。服务探测失败归入环境检查。

本轮覆盖固定小样本的文件可解析性、页数、页面标识、物理页序和预设 ASCII 正文。MR-001 实测 ZIP 成员按数字顺序返回，普通文件名字符串排序会将 `A_10.pdf` 排在 `A_2.pdf` 前面。本轮未单独构造乱序 ZIP 响应。视觉布局、通用正文相似度、PDF 元数据和二进制一致性需要单独的判定方法。
