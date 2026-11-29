# 动态知识库交互演示

本地入口由`run_dynamic_kb_presentation.ps1`启动。网页中的按钮实际调用文档解析、内容对比、派生索引复用、确认发布与版本绑定的检索功能。

## 启动

```powershell
cd C:\Users\17333\Desktop\WinClip-master\知识库与RAG工程
powershell -NoProfile -ExecutionPolicy Bypass -File .\run_dynamic_kb_presentation.ps1 -AllowApiCall
```

默认地址为 http://127.0.0.1:8766/ 。终端保持运行，结束时按Ctrl+C。

完整操作与逐步讲解见同目录`guide.html`或`演示操作与讲解指南.md`，网页右上角也可打开。

## 推荐顺序

1. 开始新一轮，回到V1。
2. 查询第131页的检查记录说明，展开证据并打开PDF来源。
3. 载入V2，观察新旧正文、图片及真实复用统计。
4. 确认更新但不发布，再查一次，结果仍使用V1。
5. 发布V2，同题再查，展示六个新增字段和对应来源。
6. 任选展示“新增编号”问题，或分别在两个版本检索图片，说明出现位置128页与照片来源124页的区别。

## 模型方式

“已有真实模型结果”模式下，每一步实际更新索引、实际检索，但回答读取实际API历史响应，严格按实际问题、有效版本和证据对应。演示预置问题的缓存已经通过完整预演，未编写人工答案代替模型输出。

“在线调用千问”模式下，每次问答使用独立审计目录，实际重新调用qwen-plus；相同输入的索引向量仍复用已有真实缓存。需要`-AllowApiCall`启动且当前进程环境含DASHSCOPE_API_KEY。API Key不写入页面或输出文件。

检查记录问题明确限定原手册物理第131页，检索Top20后按该页筛选最多5条。图片问题明确限定图8-4，实际检索Top3后筛选该图号；未召回时报告失败，不补入预设正确答案。该演示验证版本更新与来源一致性，不用作独立检索准确率评测。

## 文件

- `presentation_server.py`位于上级目录：本地服务和真实更新、查询接口。
- `index.html`、`app.js`、`style.css`：页面。
- `guide.html`、`演示操作与讲解指南.md`：详细操作文档。
- `runtime_python.txt`：当前电脑备用Python路径。其他电脑可通过`-PythonExe`指定自己的环境，依赖见上级目录requirements.txt。
- `outputs/dynamic_kb_presentation_20261104/model_cache`：真实模型结果及输入指纹。
- `outputs/dynamic_kb_presentation_20261104/sessions`：每次独立演示数据库、文档、统计、问答与事件。
- `outputs/dynamic_kb_presentation_20261104/presentation_flow_checks.json`：完整HTTP流程检查，包括一次真实在线问答。

新一轮会创建独立V1演示记录。V1到V2的变化处理确实复用未变派生对象；重新开始演示不等于V1到V2必须全量重建。原型仍完整解析PDF后再复用派生加工结果。

本页展示动态知识库的依赖和版本更新；之前GraphRAG实体关系图、YOLO检测与完整现场报告演示保持独立。
