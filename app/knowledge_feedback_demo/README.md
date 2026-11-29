# 知识库展示、统一反馈与资料编辑

此包提供 8770 网页入口和本地操作令牌校验，实际检索、向量、版本与问答由 `dynamic_kb_demo.workbench` 复用原 RAG 完成。

启动 `python -B -m knowledge_feedback_demo.server --port 8770 --allow-api-call --open`，或双击“启动知识库展示.cmd”。需要原 RAG 的 numpy、Pillow、pdfplumber、pypdfium2 依赖及模型环境配置；PowerShell 启动脚本会寻找已经可用的 Python。

反馈、编辑和查询共用原 8766 服务的当前会话数据库，不再向旧的独立 FTS5 反馈库写入新记录。反馈旧库、旧文件及其兼容测试继续保留。`feedback.py` 的独立导出命令已停用，避免覆盖统一 RAG 的真实回放。

GET `/api/knowledge/state` 提供服务能力和令牌；`/api/knowledge/rag` 用于对象列表、编辑、上传、差异、确认与查询；`/api/knowledge/feedback` 用于同库反馈及原问题复查。写操作要求同源与 `X-Knowledge-Token`。

完整操作、已验证情况和限制见工程根目录“资料编辑与统一反馈说明.md”。

2026-11-20：当前主入口为完整演示工作台，覆盖多源接入、真实本地 OCR/E5/CLIP/MiniLM、修订发布、反馈与验证。旧实验已折叠保留。操作请看“完整Demo操作与流程讲解.md”；新代码在 dynamic_kb_demo/workspace.py、materials.py、local_models.py。
