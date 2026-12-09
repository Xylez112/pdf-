\# Day 01 测试报告



\## 1. 测试环境



\- 被测软件：Stirling PDF

\- 软件镜像版本：3.5.0-ultra-lite

\- 操作系统：Windows

\- 部署方式：Docker Desktop

\- 测试工具：Postman

\- 服务地址：http://localhost:8080



\## 2. 正常接口测试



\- 用例编号：TC001

\- 测试功能：PDF 合并

\- 请求方法：POST

\- 接口路径：/api/v1/general/merge-pdfs

\- 输入文件：1.pdf、2.pdf

\- sortType：orderProvided

\- removeCertSign：true

\- generateToc：false

\- 预期结果：返回两页 PDF，页面顺序与上传顺序一致。

\- 实际状态码：200 OK

\- 响应时间：143 ms（单次请求）

\- 响应大小：33.38 KB

\- PDF 页数及顺序：待完整核对

\- 测试结论：待完整核对



\## 3. 异常参数测试



\- 用例编号：TC002

\- 测试功能：非法布尔参数校验

\- 输入参数：removeCertSign=turse

\- 预期结果：服务器拒绝非法参数。

\- 实际结果：400 Bad Request

\- 错误信息：Invalid boolean value \[turse]

\- 测试结论：通过



\## 4. 今日总结



完成被测系统部署、手工功能测试和 Postman 接口测试。



认识到 HTTP 状态码成功不等于业务结果正确，还需要进一步验证输出 PDF 的内容及顺序。

