# 动态知识库局部更新流程原型

## 本轮实现

使用`datasets/dynamic_kb_demo_materials_v1`中的V1、V2 PDF，执行实际解析、内容对齐、派生对象缓存、版本暂存、审批、发布及证据检索。文件清单提供原文页码映射；解析、差异识别、检索均不读取`changes.json`或问题的预期答案。这些文件只在流程结束后用于核验。

PDF解析保留页码、文字位置、表格单元格、实际显示图片及图注。图片裁剪取自PDF渲染结果，避免原图字节与页面实际显示不一致。针对本组编辑PDF中重叠的空白字符，解析器排除覆盖在实际字形上的空白，保留`record_id`等标识的完整性。

使用SQLite保存版本、派生对象、版本成员、依赖、审批、发布和撤销记录。派生对象包括BM25使用的分词索引、图片12×12 RGB特征、确定性摘录章节卡片及文档卡片。缓存键包含对象身份、输入、上下文和处理配置；版本通过成员映射复用不可变对象，引用页码从对应版本的节点取得。

本组资料采用原PDF页码和可靠的同位锚点对齐，图注同时使用图号标识。重复或有歧义的锚点停止处理并要求复核。该规则仅验证了当前同版式PDF资料，尚未实现复杂跨页移动、任意DOCX改版或三方冲突合并。

## 已运行结果

结果目录：`outputs/dynamic_kb_update_demo_20261102/run_20261102_161445/`。

- 识别62个内容节点；V2在原手册物理第128、131页有3个变化单元：图片、图注和正文。
- V2使用66个派生对象，其中61个复用、5个重算。重算内容为2个文字索引、1个图片特征、1个章节卡片及1个文档卡片。
- V2的实际文字和图片变化由程序识别；没有将预期差异清单当作检测结果。
- V2暂存及批准后、发布前，在线查询均继续使用V1；发布后切换为V2，发布代次由1增加到2。
- 未审批发布及过期审批清单均被拒绝。
- 增量V2与无旧缓存的全量V2派生对象、依赖输入指纹及本组问题的证据排序一致。
- 在数据库副本上验证即时撤销，已撤销记录不再返回；主演示库保留正常发布的V2。
- 17项流程检查通过。审批由测试程序模拟，不代表完成了人工技术内容审核。

## 查看结果

先打开结果目录中的`index.html`。页面展示更新流程、变化对象、重算与复用数量，以及7个开发问题的V1/V2证据对照。

重点问题Q04：V1没有演示记录字段；V2发布后可以检索到`DEMO-ROPE-002`及版本字段。重点问题Q05：返回图8-4位置的实际图片，V2明确标出替换图来自原PDF物理第124页。当前显示位置、原手册引用位置和替换图片来源分别记录。

`test_report.json`保存完整机制测试；`V2_stage.json`保存差异及复用清单；`01_*.json`至`05_*.json`保存各阶段查询；`knowledge.sqlite`是主测试库，`V2_full_rebuild.sqlite`用于全量对照，`revocation_test.sqlite`用于撤销检查。结果目录内的V1、V2及assets均为本次输入和显示图片快照。

## 重新运行自动流程

在项目根目录运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\dynamic_kb_demo\run_demo.ps1 -PythonExe python
```

若当前Python缺少依赖，先在该环境安装`requirements.txt`中的包。已完成的本机运行使用Codex附带的Python；其完整路径记录在结果目录`README.md`中。可将`-PythonExe`换为该路径。每次运行新建独立时间戳目录，不覆盖前一次结果。

## 手动演示暂存与发布

以下命令在项目根目录执行，使用一个尚不存在的新数据库目录。`$py`应指向装有依赖的Python：

```powershell
$py = 'python'
$db = '.\outputs\dynamic_kb_manual_demo\knowledge.sqlite'

# 1. Import V1, inspect stage output, then simulate approval and publication.
$v1 = & $py .\dynamic_kb_demo\cli.py --db $db stage --manifest .\datasets\dynamic_kb_demo_materials_v1\V1\document_manifest.json | ConvertFrom-Json
& $py .\dynamic_kb_demo\cli.py --db $db approve --version V1 --manifest-hash $v1.manifest_hash --reviewer demo_operator
& $py .\dynamic_kb_demo\cli.py --db $db publish --version V1 --manifest-hash $v1.manifest_hash

# 2. Query a field that V1 does not contain.
& $py .\dynamic_kb_demo\cli.py --db $db query --question 'record_id document_version'

# 3. Stage V2. Queries must still use V1.
$v2 = & $py .\dynamic_kb_demo\cli.py --db $db stage --manifest .\datasets\dynamic_kb_demo_materials_v1\V2\document_manifest.json --base V1 | ConvertFrom-Json
$v2.stats
& $py .\dynamic_kb_demo\cli.py --db $db query --question 'record_id document_version'

# 4. Inspect the changes, then simulate approval and publish V2.
& $py .\dynamic_kb_demo\cli.py --db $db approve --version V2 --manifest-hash $v2.manifest_hash --reviewer demo_operator
& $py .\dynamic_kb_demo\cli.py --db $db publish --version V2 --expected-base V1 --manifest-hash $v2.manifest_hash
& $py .\dynamic_kb_demo\cli.py --db $db query --question 'record_id document_version'
```

审批记录绑定内容清单哈希。原型将暂存版本视为不可变修订；尚不支持在同一暂存版本中直接编辑或重新提交相同版本号。

## 本轮边界

1. 查询采用BM25及明确的小型中英术语表，返回原文摘录，没有千问生成答案。并非语义向量或完整HiKEY层级检索。
2. 图片作为与命中文字关联的证据返回；低分辨率特征只用于真实派生对象的缓存测试，未用于图片相似召回，不是Qwen视觉向量。
3. 本轮没有OCR、多模态重排序、大模型摘要、付费API调用或新的GraphRAG索引。现有GraphRAG工程保持独立。
4. PDF仍整份解析，局部复用发生在后续派生加工阶段。小样例耗时不代表大模型处理或生产环境提速。
5. 7个问题是开发样例。证据页命中不能称为答案准确率；正式评测及500题验收尚未进行。
6. SQLite原型仅验证单文档版本切换及撤销，不等同于方案要求的多服务并发一致性、用户ACL、历史回收及部署验收。

下一步应按相同接口接入语义嵌入、图片检索与千问回答，再对模型派生对象重复验证更新、发布及引用一致性。

## 千问答案版本验证 已于2026年11月3日补充

上文“本轮边界”描述11月2日的本地机制原型。11月3日新增了千问答案生成与版本对照，不改变原型尚无语义向量、图片相似召回及完整层级路由的范围。

最终结果在`outputs/dynamic_kb_qwen_validation_20261103/final_validation/index.html`。实际使用qwen-plus，对7题分别在V1、V2已发布阶段生成14份答案；V2待发布和审批但未发布的Q04继续使用V1版本缓存。37项状态、引用及版本检查通过。答案均为API原始返回，不使用人工兜底替换。

首次测试暴露了列表上下文缺失及过于保守的拒答。已在检索中补全以冒号结尾的引导段后续编号列表，且所有补充节点遵守同版本与撤销检查；统一提示词要求回答实际已提供的信息，不额外要求穷尽清单，并允许明确标注后引用演示修订内容。初始测试保留在`live_test`与`validated_context_v2`，最终结果为`final_validation`，不是首次配置零修改通过。

所有提示词、检索证据和模型原始响应在`qwen_calls`保存。缓存键覆盖实际请求，包括问题、有效版本、发布代次和证据；版本更新后不沿用旧答案。CLI在发送答案前再次查询当前版本及有效证据，发生变化时拒绝返回过期结果。

```powershell
# Complete live V1/V2 answer validation (paid API calls; key from environment).
powershell -NoProfile -ExecutionPolicy Bypass -File .\dynamic_kb_demo\run_qwen_validation.ps1 -PythonExe python -AllowApiCall

# Ask the current published version. Cached answers are free to read;
# new answers require --allow-api-call.
python .\dynamic_kb_demo\cli.py --db .\outputs\dynamic_kb_qwen_validation_20261103\final_validation\knowledge.sqlite query --question '演示记录的record_id和document_version分别是什么？' --qwen --allow-api-call
```

不带`-AllowApiCall`运行完整验证脚本时，仅准备V1和请求计划，不发起模型调用。默认新建独立运行目录；用相同`-OutputPath`恢复时复用已完成请求，避免重复调用。

自动引文检查验证证据ID和逐字引文是否存在，并检查预期回答／拒答状态、编号和版本切换。这些检查不等同于完整语义事实核验或独立问答准确率；7题仍为开发样例。图片问题只发送检索图注和来源，未向视觉模型发送原图。

## 文本语义索引 已于2026年11月3日接入

在上述基础上又接入了text-embedding-v4真实文本向量、纯语义检索与等权RRF混合检索。最新入口为`outputs/dynamic_kb_semantic_validation_20261103/common_corpus_final/index.html`，详细方法、结果和命令见[文本语义检索验证说明](文本语义检索验证说明.md)。前文“未接入语义向量”描述此前阶段，不代表本次最新实现。

V2的56份文本向量中54份复用、2份重算。16个固定开发问题上，关键词Hit@5为37.50%，纯语义与混合均为100%；三个通道使用相同文本候选及编号列表上下文。纯语义的Hit@1为81.25%，高于混合的75%，不能宣称混合排序在各项指标均更优。样本小且基线跨语言词表有限，这不是正式验收成绩。

独立全量调用的向量存在微小数值差异，初始逐分量检查失败并保留；输入和依赖指纹及本组混合Top5证据顺序一致。尚未接入图片视觉向量、完整文档路由与学习型重排序。

## 图片向量与替图验证 已于2026年11月3日接入

最新图片验证入口为`outputs/dynamic_kb_visual_validation_20261103/controlled_images/index.html`，方法、真实结果及复用命令见[图片检索与更新验证说明](图片检索与更新验证说明.md)。前文“尚未接入图片视觉向量”是此前阶段范围。

已接入qwen3-vl-embedding真实图片向量和以图/以文搜图。同一数据库保留真实文本语义检索；V2的6个图片向量复用5个、重算1个，56个文本向量复用54个、重算2个。暂存、审批未发布、发布及撤销的图片成员检查通过。CLI使用`--multimodal-index image-query`，可加`--qwen --question '问题'`生成当前检索图注支持的带引用说明，发送前复查有效版本及证据。

V2的12个有有效来源的变换图片中，第一名命中11个，前三名命中12个；颜色对照总分相同，未证明视觉向量更优。三条文字搜图问题中V2有1条前三名未命中。以上是6个图片候选的受控来源找回测试，不是独立现场缺陷识别准确率。完整层级路由、学习型重排序及生产部署仍未完成。

## 可操作的本地演示 已于2026年11月4日整理

项目根目录运行`powershell -NoProfile -ExecutionPolicy Bypass -File .\run_dynamic_kb_presentation.ps1 -AllowApiCall`，打开http://127.0.0.1:8766/。页面顺序操作查询V1、载入V2、查看真实复用统计、确认、发布及查询新版。详细步骤、预期结果及每一步讲解见[presentation/演示操作与讲解指南.md](presentation/演示操作与讲解指南.md)，也可打开独立的[presentation/guide.html](presentation/guide.html)。

已有真实模型结果与现场在线生成两种方式明确区分。索引、版本切换和检索均实际执行；在线问答每次重新调用千问并在发送答案前核对有效版本及证据。每轮操作保留独立数据库和调用记录。
