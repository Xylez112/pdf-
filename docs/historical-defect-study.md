# 阶段 11 · Stirling PDF 历史缺陷研究与回归

本阶段选取上游 #4810 的合并顺序问题。证据分别来自上游报告及版本源码、本机 3.5.0 ultra-lite HTTP 回归、人工故障注入。时间在正文中按北京时间表示。上游原始 UTC 时间、变更引用及镜像修订见结构化记录。[上游证据索引](../runs/phase11-study-20261211-185511-741267/upstream-evidence.json)

## 主案例 #4810 · 合并输出偏离指定顺序

### 历史报告和修复

- 报告发表于 2025-11-03，报告者使用 Docker 版 1.5.0，在合并界面拖动文件后导出的页面顺序与可见顺序不同。预期是按可见文件顺序合并。更早的受影响版本、最早正常版本及是否限定操作系统均为 UNKNOWN。[原始 Issue #4810](https://github.com/Stirling-Tools/Stirling-PDF/issues/4810)
- 维护者把故障定位到换行处理。v1.5.0 控制器只按 LF 切分文件名，CRLF 会让前几项的末尾保留 CR，原始文件名匹配因此失败。实现把未匹配的文件按其剩余上传顺序追加。旧浏览器请求究竟在哪一步形成 CRLF 尚未复核，机器人回复未用于根因结论。[维护者说明](https://github.com/Stirling-Tools/Stirling-PDF/issues/4810#issuecomment-3478380775) · [v1.5.0 合并源码](https://github.com/Stirling-Tools/Stirling-PDF/blob/v1.5.0/app/core/src/main/java/stirling/software/SPDF/controller/api/MergeController.java#L71-L89)
- PR #4813 将后端改为兼容 LF 和 CRLF 的切分，逐项去掉首尾空白并跳过空项。它也调整了前端，等待排序后的列表渲染完成，再将可见顺序写回上传字段。PR 于 2025-11-07 合并，提交为 `abd1ae1bf2d72f1d628f8cda640890159ff41aeb`。2025-11-25 发布的 v1.6.0 明确列出该 PR，比对结果确认修复提交已包含在该标签中。[PR 变更](https://github.com/Stirling-Tools/Stirling-PDF/pull/4813/files) · [合并提交](https://github.com/Stirling-Tools/Stirling-PDF/commit/abd1ae1bf2d72f1d628f8cda640890159ff41aeb) · [v1.6.0 发布记录](https://github.com/Stirling-Tools/Stirling-PDF/releases/tag/v1.6.0) · [版本比对](https://github.com/Stirling-Tools/Stirling-PDF/compare/abd1ae1bf2d72f1d628f8cda640890159ff41aeb...v1.6.0)

最小可观测条件是三份各一页的合成 PDF，以 `B、C、A` 上传，显式指定 `C、A、B`。每页有独立的标识和正文。将该 CRLF 输入代入 1.5.0 源码，只有末项 B 能直接匹配，剩余 C、A 顺序追加，推导输出为 `B、C、A`。该输出是源码推导。本阶段的 HTTP 实测版本为 3.5.0 ultra-lite。

### 当前接口与先验判定

本机 OpenAPI 的合并入口为 `POST /api/v1/general/merge-pdfs`。它声明可选查询字符串 `fileOrder`，multipart 中重复的二进制文件字段 `fileInput`，以及可选字符串字段 `clientFileIds`。后者的说明是与上传次序对应的 ID JSON 数组。镜像标签的源码修订为 `588b7992061b52f88c4c0b9ab3509f72b9c43111`，与上游 v3.5.0 标签一致。GitHub 对历史合并提交与 v3.5.0 的比较结果为 `diverged`，当前请求语义以该镜像修订的源码为准。[本机 OpenAPI 快照](../runs/phase11-study-20261211-185511-741267/openapi.json) · [v3.5.0 标签](https://github.com/Stirling-Tools/Stirling-PDF/releases/tag/v3.5.0) · [GitHub 比较结果](https://github.com/Stirling-Tools/Stirling-PDF/compare/abd1ae1bf2d72f1d628f8cda640890159ff41aeb...v3.5.0)

当前控制器以 `\\r?\\n` 对应的 Java 正则切分文件名字符串，按上传时的原始文件名匹配。非空 `fileOrder` 进入显式重排分支，`sortType` 比较器只在另一分支使用。所选调用不携带 `clientFileIds`。本机对照探针实测，单用 `byFileName` 返回 A、B、C，提供 `fileOrder` 后返回 C、A、B。探针记录了实际 URL 中 LF 的 `%0A` 与 CRLF 的 `%0D%0A`。[当前匹配源码](https://github.com/Stirling-Tools/Stirling-PDF/blob/588b7992061b52f88c4c0b9ab3509f72b9c43111/app/core/src/main/java/stirling/software/SPDF/controller/api/MergeController.java#L85-L110) · [当前优先级源码](https://github.com/Stirling-Tools/Stirling-PDF/blob/588b7992061b52f88c4c0b9ab3509f72b9c43111/app/core/src/main/java/stirling/software/SPDF/controller/api/MergeController.java#L248-L269) · [当前换行规则](https://github.com/Stirling-Tools/Stirling-PDF/blob/588b7992061b52f88c4c0b9ab3509f72b9c43111/app/common/src/main/java/stirling/software/common/util/RegexPatternUtils.java#L284-L287) · [本机探针](../runs/phase11-study-20261211-185511-741267/file-order-probe/results.json)

## 其他历史缺陷候选及筛选

| 候选 | 上游报告与独立预期 | 修复与根因证据 | DocQA 范围和取舍 |
| --- | --- | --- | --- |
| #4233 · 合并 API 按修改时间排序失效 | 2025-08-19。直接调用合并 API，用 `byDateModified` 合并三个 PDF。作者修改一个文件的本地 mtime，期待改变顺序，实际仍按上传顺序。作者对 1.2.0 的表述为估计，具体受影响版本为 UNKNOWN。 | PR #4461 于 2025-10-04 合并，提交 `fd95876d8fc3f3951525cbf7c836a2736dd60eb2`，v1.5.0 已包含。差异显示旧比较器依赖服务端文件系统属性，上传方的本地 mtime 未在 multipart 中传输。修复从 PDF 信息字典提取日期并以 XMP 元数据补充。 | 属于合并 API 范围。能用嵌入明确日期的合成 PDF 独立测试，现有 Oracle 能检出页序差异。直接重用报告中的 `touch` 条件无法提供服务端独立预期，本阶段保留为候选。 [Issue](https://github.com/Stirling-Tools/Stirling-PDF/issues/4233) · [修复 PR](https://github.com/Stirling-Tools/Stirling-PDF/pull/4461/files) · [v1.5.0 包含关系](https://github.com/Stirling-Tools/Stirling-PDF/compare/fd95876d8fc3f3951525cbf7c836a2736dd60eb2...v1.5.0) |
| #5869 · 编辑器滚动后丢失页面旋转 | 2026-03-05，报告版本为 2.6，补丁版本 UNKNOWN。在 Multitool 打开超过 100 页的 PDF，旋转首页后滚到末尾并旋转，再滚回。预期首页保持旋转，实际首页恢复原朝向。 | PR #5917 于 2026-03-13（北京时间）合并，提交 `b68b406a2a679cc5e3acbaefdec4af5c9e74da5a`。差异显示修复将旋转值写入前端文档状态，以页面 ID 更新对应条目，已挂载的图像同步更新。v2.8.0 已包含修复。 | 与旋转质量相关，复现条件依赖编辑器滚动和页面挂载，单次旋转 HTTP 请求无法覆盖。现有 Oracle 可检查导出 PDF 的身份、页序与正文，页面角度由既有旋转检查器验证。选为研究对照。 [Issue](https://github.com/Stirling-Tools/Stirling-PDF/issues/5869) · [修复 PR](https://github.com/Stirling-Tools/Stirling-PDF/pull/5917/files) · [v2.8.0 包含关系](https://github.com/Stirling-Tools/Stirling-PDF/compare/b68b406a2a679cc5e3acbaefdec4af5c9e74da5a...v2.8.0) |
| #4823 · 扫描二维码分隔页未切分 | 2025-11-04，报告为 Docker 1.5.0。带有 300 DPI 扫描分隔页的文档应分成可识别的片段，实际未识别分隔页；电子插入的分隔页能识别。另有 1.4.0 的管道观察，受影响范围仍为 UNKNOWN。 | 维护者确认需要调查，后来提到应已修补。精确修复版本、PR、提交和源码根因均为 UNKNOWN。 | 属于自动拆分的相关分支。本机文档列出 `/api/v1/misc/auto-split-pdf`。需要合成带二维码的可控扫描样本才能独立验证 HTTP 行为。现有 Oracle 能核对带文本标识的输出片段，二维码识别结果和纯图像内容需要额外证据。本阶段保留为候选。 [Issue](https://github.com/Stirling-Tools/Stirling-PDF/issues/4823) · [讨论](https://github.com/Stirling-Tools/Stirling-PDF/issues/4823#issuecomment-6885721449) |

另排除了 #4410。维护者说明 `split-pages` 按切点拆分。报告者实际希望抽取区间，对应 `rearrange-pages` 的页码范围请求。[Issue #4410 的契约澄清](https://github.com/Stirling-Tools/Stirling-PDF/issues/4410#issuecomment-6885228854)

## 历史回归场景及真实结果

每个场景在请求之前保存合成输入与独立预期 Manifest。三个单页 PDF 以 B、C、A 顺序上传，指定顺序均为 C、A、B，预期实际页面为 `C001、A001、B001`。正文按页分别使用对应的 `DOCQA_BODY:…-CONTENT`。核验脚本从请求原始 multipart 正文独立还原文件顺序和表单字段，并用 pypdf 独立读取响应。

| 用例 | 请求差异 | 两轮本机实测 | Oracle |
| --- | --- | --- | --- |
| HIST-001 | `fileOrder` 用 LF，`sortType=orderProvided` | HTTP 200，`application/pdf`，输出 C、A、B | 文件有效性、页数、身份、顺序、正文均 PASS |
| HIST-002 | `fileOrder` 用 CRLF，`sortType=orderProvided` | HTTP 200，`application/pdf`，输出 C、A、B | 五项均 PASS |
| HIST-003 | `fileOrder` 用 LF，`sortType=byFileName` | HTTP 200，`application/pdf`，输出 C、A、B | 五项均 PASS |

每个用例保存 `historical-case.json`、预期 Manifest、合成输入、`request.json`、实际 `prepared-request.json` 和 `request-body.bin`、响应元数据、实际 PDF 及 Oracle 结果。检查未通过时单独记录通信、HTTP 状态、响应格式、请求证据或 Oracle 偏差。运行器仍生成原先的统一报告目录，用例证据新增同时间戳的 `phase11-…/cases/`。HTML 按「历史缺陷回归」分类，Issue 与修复 PR 关联来自本轮证据，用例状态来自 JUnit。[真实请求及核验](../runs/phase11-study-20261211-185511-741267/final-verification.json) · [第一轮 HTML](../runs/phase10-20261211-190532-346187/report.html) · [第二轮 HTML](../runs/phase10-20261211-190541-037843/report.html)

### 人工故障注入

使用独立预期 C、A、B，由本地生成器构造页序为 A、B、C 的 PDF。Oracle 实测文件有效性、页数、身份、正文均为 PASS，`page_order` 为 FAIL，整体 `passed=false`。人工故障注入，不是 Stirling PDF 的真实运行缺陷。[独立对照结果](../runs/phase10-20261211-190532-346187/tmp-unit/test_synthetic_wrong_merge_ord0/fault-injection-result.json)

## 阶段 09 四项现有失败记录

共同环境为本机 Docker 上的 Stirling PDF 3.5.0 ultra-lite，使用 Windows、Python 3.14.4 的 DocQA 执行。服务的 `/v1/api-docs` 返回 200。基线一轮和阶段 11 两轮均出现下列相同行为，断言和输入条件沿用阶段 09。下列影响范围只覆盖实际请求。

| 缺陷记录 | 前置条件和最小复现 | 独立预期 | 实际、影响与初步分类 | 根因确认状态 |
| --- | --- | --- | --- | --- |
| NEG-002 · 缺少文件字段时诊断偏离 | 两份结构有效的合成 PDF；调用合并 API，使用 `otherFile` 上传，省略必填 `fileInput`，其他表单值合法。 | HTTP 400，结构化诊断应指明缺少输入。 | HTTP 400，`application/problem+json`，分类为 PDF 损坏。调用方收到错误的排查方向。疑似缺参诊断或错误映射问题。 | UNKNOWN。 [请求](../runs/phase09-20261211-185535-492871/cases/NEG-002/request.json) · [实际判定](../runs/phase09-20261211-185535-492871/cases/NEG-002/negative-result.json) |
| NEG-003 · 空 PDF 返回 500 | 合并一份有效合成 PDF 和一份 0 字节文件，均放在 `fileInput`。 | HTTP 400，诊断应能识别空文件或无效 PDF。 | HTTP 500，服务报告 JPDFium 合并失败。此类无效输入触发服务端错误响应。疑似输入校验或异常处理问题。 | UNKNOWN。 [请求](../runs/phase09-20261211-185535-492871/cases/NEG-003/request.json) · [实际判定](../runs/phase09-20261211-185535-492871/cases/NEG-003/negative-result.json) |
| NEG-004 · 截断 PDF 返回 500 | 合并一份有效 PDF 和一份通过独立严格解析确认无效的 9 字节合成截断文件。 | HTTP 400，诊断应能识别 PDF 无效或损坏。 | HTTP 500，同样报告 JPDFium 合并失败。影响受测截断输入。疑似输入校验或异常处理问题。 | UNKNOWN。两项 500 的共同错误信息只能作为联合排查线索。 [输入检查](../runs/phase09-20261211-185535-492871/cases/NEG-004/invalid-input-check.json) · [实际判定](../runs/phase09-20261211-185535-492871/cases/NEG-004/negative-result.json) |
| NEG-006 · 省略必填角度仍旋转 | 有效且未预旋转的三页合成 PDF；POST `/api/v1/general/rotate-pdf`，仅传 `fileInput`。 | 本机 schema 将 `angle` 列为必填，预期 HTTP 400，并诊断缺少角度。 | HTTP 200，输出三页均旋转 90°。省略参数的请求仍修改了文档方向。属于 OpenAPI 与运行行为不一致。 | 已核实当前请求模型把 `angle` 标为必填，同时给字段初始化 90。控制器读取该字段作为旋转增量，与实测吻合。 [模型](https://github.com/Stirling-Tools/Stirling-PDF/blob/588b7992061b52f88c4c0b9ab3509f72b9c43111/app/core/src/main/java/stirling/software/SPDF/model/api/general/RotatePDFRequest.java#L13-L20) · [控制器](https://github.com/Stirling-Tools/Stirling-PDF/blob/588b7992061b52f88c4c0b9ab3509f72b9c43111/app/core/src/main/java/stirling/software/SPDF/controller/api/RotationController.java#L50-L68) · [实际判定](../runs/phase09-20261211-185535-492871/cases/NEG-006/negative-result.json) |

上游检索覆盖合并缺参、损坏诊断、JPDFium 错误和缺少旋转角度。#5735 涉及管道验证可选参数，#6593 和 #7757 的输入是图片，能提供相似错误的排查线索。#5869 涉及页面编辑器状态。现有公开记录未建立与上述四项本机失败的同一缺陷关系。[#5735](https://github.com/Stirling-Tools/Stirling-PDF/issues/5735) · [#6593](https://github.com/Stirling-Tools/Stirling-PDF/issues/6593) · [#7757](https://github.com/Stirling-Tools/Stirling-PDF/issues/7757) · [#5869](https://github.com/Stirling-Tools/Stirling-PDF/issues/5869)

## 实测范围与旧版本对照

完整单测为 187 项通过。两轮集成原始结果均为 33 项通过、4 项失败，其中 NEG-008 单列为 OBSERVED。扣除探索后，正式回归为 219/223，98.21%。两轮各有 519 份独立证据，Chrome 离线检查每份报告的 525 个链接和 HIST 筛选。通过率包含 DocQA 自身单测，范围限于本次执行的用例。[完整测试日志](../runs/phase11-study-20261211-185511-741267/pytest-full-unit.txt) · [两轮核验](../runs/phase11-study-20261211-185511-741267/final-verification.json) · [浏览器核验](../runs/phase11-study-20261211-185511-741267/browser-verification-final.json)

本阶段的结论限于 3.5.0 ultra-lite、唯一原始文件名和三种已执行请求。旧版运行结果、相同文件名、混合换行、浏览器拖动与 UI 排序、携带 `clientFileIds` 时的具体语义均未实测。已合并 PR 与本轮用例通过代表不同的证据。

旧版对照可用同一组合成 PDF、相同上传顺序及 LF 和 CRLF 请求比较 1.5.0 与当前实例的页序。方案为先核对官方镜像仓库的 1.5.0 标签和 digest，在独立容器绑定 `127.0.0.1:18081`，使用专用数据目录并保留当前服务。下载需要额外磁盘与网络，容器占用内存，旧服务仅在本机回环开放。历史镜像的可用摘要为 UNKNOWN，此项对照待授权。[v1.5.0 发行记录](https://github.com/Stirling-Tools/Stirling-PDF/releases/tag/v1.5.0) · [上游官方镜像仓库](https://github.com/Stirling-Tools/Stirling-PDF/pkgs/container/stirling-pdf)
