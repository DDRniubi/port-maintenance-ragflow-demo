# 第三方与资料来源

- **RAGFlow**：Infiniflow，官方版本 v1.0.0，对应提交 `db1cd5929a7885a3074547791f5ecc4d2f891739`。
  配套部署模板和前端字段修复依据该版本；上游项目：https://github.com/infiniflow/ragflow 。
  上游使用 Apache-2.0，原文保留在 `licenses/RAGFlow-Apache-2.0.txt`。
  `compose.local.yml` 是项目本机演示的资源/端口适配；官方界面补丁脚本说明了字段变更，不分发整套官方前端。
- **公开手册**：U.S. Army Corps of Engineers，*Wire Rope for Civil Works Structures*，EM 1110-2-3200，2016。
  原文地址与校验值见 `fixtures/public-downloads.json`、摘录中的 `source_manifest.json`。
  原版/演示修订版分别标识；修改后的 PDF、模拟记录和向量样例不是发布机构的正式修订。
- **其他公开资料**：OSHA 1917.45、1917.50 与 HSE INDG474。来源元数据保留在 `app/datasets/hierarchical_retrieval_v1`。
  本仓库仅作项目检索验证，不能用模拟修订替代原文或现场规范。
- **GraphRAG 数据**：由原工程对上述公开手册生成的实体、关系、文本块、社区索引，以 Parquet 保存。
  本仓库不包含 Microsoft GraphRAG 完整源码或原机器的用户问答日志；不代表官方搜索实现。
- **本地模型**：E5、CLIP 与 reranker 的仓库、提交、文件、下载地址和 SHA-256 位于 `fixtures/models-manifest.json`。
  权重下载及使用遵循各上游模型许可；本仓库不重新分发权重。
- **其他 Python 依赖**：按 `app/requirements.txt` 安装，由各依赖自己的许可证管理。

未替项目权利人对自有代码选择开源许可，也未授予甲方原始资料的公开传播权。本次仅打包公开/模拟样例。
