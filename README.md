# 码头运维动态知识库与智能检索 Demo

本仓库提交可运行的程序、页面、模拟资料与部署文件，主入口是原 **8771 展示页**。
原来的本地演示工程保持不动；这是独立交付副本。另附 **8785 RAGFlow 官方界面代理入口**，两条线可分别管理资料。

## 包含什么

- PDF、Word、Excel、文本与图片接入，资料对象和来源登记。
- 修订差异预览、人工确认发布、版本历史、草稿撤销、资料状态展示。
- RAGFlow 文档级与内容级索引同步、同步暂停/停止、远程移除与残留清理。
- 文本检索、来源证据、可选千问回答及知识质量反馈降权。
- 已有 GraphRAG 公开手册索引接入、领域关系增量更新和变更查看。
- 千问图片嵌入适配服务 + RAGFlow 保存和搜索图片向量，CLIP 本地检索作为备选。
- 预处理、索引、反馈及检索契约测试。

**这不是完整 RAGFlow 源码，也不是基于 RAGFlow 官方界面实现的全部功能。**
8771 是自建业务界面连接 RAGFlow；8785 使用官方页面和官方检索流程，尚未迁移 8771 的全部修订、反馈、图像检索扩展。
GraphRAG 接入复用了原实体、关系、社区和原文索引，项目执行关系选择和有限跳数扩展，不冒充官方 local/global search。

## 目录

| 路径 | 用途 |
|---|---|
| `app/` | 展示页面、Python 后端、文档处理、RAGFlow 接口和测试 |
| `app/datasets/` | 公开资料摘录、模拟 Word/Excel、图片和评测样例 |
| `app/graphrag_manual_demo/` | 已有公开手册 GraphRAG 索引与关系检索代码 |
| `samples/` | 可在页面重新上传的演示资料，包括原版/修改版 |
| `fixtures/` | 公开样例的预计算向量、模型及原文下载校验清单 |
| `tools/` | 跨目录启动、资源下载、图片配置、检查工具 |
| `deploy/ragflow/` | 当前演示采用的 RAGFlow v1.0.0 配套 Compose 模板 |
| `native/` | 独立官方界面入口；需要连接运行中的 RAGFlow |
| `docs/` | 部署、演示步骤和功能边界 |

## 1. 准备 Python 环境

以下命令在仓库根目录执行，使用 **Python 3.12**。Windows 需要 Docker Desktop/WSL 才能运行本机 RAGFlow 容器；
如果已有其他可访问的 RAGFlow 服务，可以直接填写它的地址和 API Key。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r app/requirements.txt
.\.venv\Scripts\python.exe tools/fetch_assets.py --documents --models
Copy-Item .env.example .env
```

Linux/macOS 将 `.\.venv\Scripts\python.exe` 替换为 `.venv/bin/python`。
依赖固定为原演示环境版本。模型约 407 MiB，公开完整手册约 70 MiB；下载后逐文件核对 SHA-256。
这些大文件不进入 Git，首次下载需要网络。也可以按清单放入已有的相同文件，校验通过后复用。

## 2. 启动或连接 RAGFlow

已有本机服务时，直接使用 `http://127.0.0.1:8780`，不要重复部署或删除原数据卷。
在新机器创建独立服务：

```powershell
.\.venv\Scripts\python.exe tools/init_ragflow.py
docker compose -f deploy/ragflow/compose.local.yml up -d
```

生成的 `deploy/ragflow/.env` 使用全新随机数据库密码，不包含演示机密码。
Docker Desktop 需分配足够资源；本仓库的模板资源上限来自现有小规模演示配置，不代表大规模容量结论。
官方管理入口为 <http://127.0.0.1:8780/>。自行注册账号、添加聊天/嵌入模型并生成本次部署自己的 API Key。
官方源码和镜像依赖以 [RAGFlow v1.0.0](https://github.com/infiniflow/ragflow/tree/db1cd5929a7885a3074547791f5ecc4d2f891739) 为基准。

## 3. 打开展示页

```powershell
.\.venv\Scripts\python.exe tools/run_demo.py --port 8771 --open
```

也可双击 `01_启动演示.cmd`（需先完成环境与资源准备）。
在 <http://127.0.0.1:8771/> 切换为“审核与管理人员”，填写 RAGFlow 连接信息。
`.env` 可填 `RAGFLOW_BASE_URL`、`RAGFLOW_API_KEY` 和可选 `DASHSCOPE_API_KEY`；密钥只保存在本机。

首次启动会从 PDF 和公开样例向量重新建立一个 SQLite 会话，不导入演示机数据库、草稿、用户问题、账号、同步映射或历史回答。
本仓库的 RAGFlow 初始同步状态为空，需要在页面勾选资料同步到接收方自己的知识库。
程序不会把未连接 RAGFlow 的情况伪装成本地检索成功。

本地 E5 嵌入服务可另开终端运行：

```powershell
.\.venv\Scripts\python.exe tools/run_embeddings.py --port 8772
```

认证密钥自动写入 `app/private/local-embedding.json`。在 RAGFlow 添加 OpenAI 兼容嵌入模型：
模型名 `multilingual-e5-small-local`，维数 384，容器访问宿主机地址 `http://host.docker.internal:8772/v1`。
把本机生成的认证密钥填入 RAGFlow，此配置没有云端模型计费。

## 4. 图片检索和大模型回答

完整操作见 [图片与回答配置](docs/图片与回答配置.md)。文字生成和云端图片向量需要各自可用的模型权限/额度。
接收方必须自行配置密钥；仓库不包含作者的千问额度或 API 账号。
图片适配服务不是把图片交给聊天模型描述后假装做相似检索，实际使用图片嵌入向量，RAGFlow 保存并检索对应向量。
图像召回分数不是缺陷诊断结论，也不是正确率。

## 5. 官方界面演示线（可选）

先让 8780 服务就绪，再执行：

```powershell
.\.venv\Scripts\python.exe native/tools/prepare_native_ui.py
.\.venv\Scripts\python.exe native/tools/native_ui.py --port 8785
```

打开 <http://127.0.0.1:8785/>，使用接收方自己的账号，新建独立知识库，上传 `samples/` 中的文件。
该入口代理官方页面与 API，仅对固定版本的一个前端字段映射做修复；不会更改 8780 的官方文件。
若官方资产版本不一致会拒绝补丁，需要重新核对适配，不能直接替换成任意 RAGFlow 版本。

## Docker 运行展示应用

先按第 1 步下载模型和公开手册。根目录 Compose **只部署展示应用**，完整 RAGFlow 服务由 `deploy/ragflow` 单独部署。
如果应用进入容器，`.env` 中的服务地址应改为 `http://host.docker.internal:8780`，不能填容器自己的 `127.0.0.1`。

```powershell
docker compose up --build -d
```

输出与私有设置写入命名数据卷。首次启动重新初始化，下载资源通过绑定目录供给。
根 Compose 的单应用配置不自动启动 E5/图片适配服务；完整图片演示优先使用上面的宿主机 Python 方式。

## 验证

```powershell
.\.venv\Scripts\python.exe tools/check_release.py
$env:PYTHONPATH=(Resolve-Path app).Path
.\.venv\Scripts\python.exe -B -m unittest discover -s app/ragflow_comparison -t app -p "test_*.py"
```

交付时的实际检查结果见 `validation/release-checks.json`。未重新验收的项目不会标记为通过。
原示例问答是模拟/公开资料演示；本仓库没有甲方现场资料，也没有大规模生产性能验收结论。

## 提交与资料说明

真实 `.env`、`private`、SQLite、日志、备份、模型权重、Docker 数据卷和虚拟环境均不提交。
PDF、图片和 GraphRAG 索引来源见 [第三方与资料说明](THIRD_PARTY_NOTICES.md)。
本项目代码未默认授予新的开源许可证；交付和使用范围需由项目权利人确定，第三方内容继续遵循各自许可。
