(function(){
 'use strict';
 const $=id=>document.getElementById(id),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const kind={text:'正文',ocr:'OCR 文字',table:'表格',image:'图片',caption:'图注'};
 let token=null,state=null,busy=false,publishing=false,editDocument=null,draft=null,lastQuery=null,lastFields=null,pollTimer=null,queryExamples=[],discardCandidate=null;const pendingTasks=new Set();
 const graphExamples=[
  '钢丝绳为什么会发生断丝和弯曲疲劳？检查时应关注什么？',
  '钢丝绳润滑与腐蚀防护有什么关系？',
  '钢丝绳选型应考虑哪些因素？'
 ];
 let qualityActor;
 try{qualityActor=localStorage.getItem('kb-quality-actor');if(!qualityActor){qualityActor=crypto.randomUUID();localStorage.setItem('kb-quality-actor',qualityActor);}}
 catch(e){qualityActor='browser-'+Math.random().toString(36).slice(2);}
 function role(){return $('full-role').value;}
 window.addEventListener('ragflow-scope-changed',()=>{
  lastQuery=null;lastFields=null;$('full-answer').hidden=true;$('full-evidence').innerHTML='';$('full-quality-history').hidden=true;$('full-cloud-panel').hidden=true;
  $('full-cloud-consent').checked=false;controls();
 });
 function qualityCard(e){
  const q=e.quality;if(!q)return '';
  return `<div class="full-rating"><p><b>这条资料对本次问题有帮助吗？</b></p><p class="subtle">有帮助 ${q.up} · 无帮助 ${q.down}${q.factor<1?' · 降权系数 ×'+q.factor.toFixed(3):''}${q.my_vote?' · 你已选择“'+(q.my_vote===1?'有帮助':'无帮助')+'”':''}</p><div class="full-rating-actions"><button type="button" data-quality-up="${esc(e.evidence_id)}" aria-pressed="${q.my_vote===1}">有帮助</button><button type="button" data-quality-open="${esc(e.evidence_id)}" aria-pressed="${q.my_vote===-1}">无帮助</button>${q.my_vote_id?`<button type="button" data-quality-retract="${esc(q.my_vote_id)}">撤销评价</button>`:''}</div><div id="quality-form-${esc(e.evidence_id)}" hidden><label for="quality-reason-${esc(e.evidence_id)}">哪里没有帮助？</label><select id="quality-reason-${esc(e.evidence_id)}"><option value="irrelevant">与问题不相关</option><option value="incorrect">内容有误或过时</option><option value="unclear">解释不清楚</option><option value="source">引用位置有误</option><option value="other">其他</option></select><label for="quality-note-${esc(e.evidence_id)}">补充说明（可不填，最多 300 字）</label><textarea id="quality-note-${esc(e.evidence_id)}" rows="2" maxlength="300">${esc(q.my_reason)}</textarea><button type="button" data-quality-down="${esc(e.evidence_id)}">提交并更新排序</button></div><p class="subtle">本次排序：第 ${q.rank_before} → 第 ${q.rank_after}；排序分数 ${e.ranking_score_before_quality.toFixed(4)} → ${e.ranking_score_after_quality.toFixed(4)}。这是排序量，不是正确概率。</p></div>`;
 }
 function renderQuality(r){
  const box=$('full-quality-history');box.hidden=!r.quality_feedback;
  if(!r.quality_feedback)return;
  const q=r.quality_feedback;
  box.innerHTML=`<p id="full-quality-status" role="status" aria-live="polite">${esc(q.notice)}</p><details ${q.my_votes.length?'open':''}><summary>本次问题的资料评价（${q.my_votes.length} 条，可撤销）</summary>${q.my_votes.map(v=>`<div class="full-rating-record"><b>${esc(v.label)}</b> · ${esc(v.location)}<p>${v.value===1?'有帮助':'无帮助'}${v.reason?' · '+esc(v.reason):''}${v.stale?' · 原内容已变更，本条评价不再参与当前排序':''}</p>${v.source_url?`<a href="${esc(v.source_url)}" target="_blank" rel="noopener">查看当前来源</a>`:''} <button type="button" data-quality-retract="${esc(v.id)}">撤销评价</button></div>`).join('')||'<p>还没有评价。可以在下方检索证据卡片中选择。</p>'}</details>`;
 }
 async function submitQuality(fields,retract=false){
  if(!lastQuery||lastQuery.options.role!==role())throw Error('角色已变化，请重新检索后评价');
  await api(retract?'quality_retract':'quality_vote',{quality_actor:qualityActor,receipt_id:lastQuery.quality_receipt,...fields});
  const r=await api('query',lastFields);state.quality_revision=r.quality_revision;renderSearch(r);
  $('full-quality-status').textContent=(retract?'评价已撤销':'评价已保存')+'，已重新检索并更新排序，未调用回答模型。';
 }
 $('full-panel-search').addEventListener('click',event=>{
  const b=event.target.closest('button');if(!b)return;
  if(b.dataset.qualityOpen){const form=$('quality-form-'+b.dataset.qualityOpen);form.hidden=!form.hidden;return;}
  if(b.dataset.qualityUp)operation(()=>submitQuality({evidence_id:b.dataset.qualityUp,value:1}));
  if(b.dataset.qualityDown){const id=b.dataset.qualityDown;operation(()=>submitQuality({evidence_id:id,value:-1,reason_code:$('quality-reason-'+id).value,reason:$('quality-note-'+id).value}));}
  if(b.dataset.qualityRetract)operation(()=>submitQuality({vote_id:b.dataset.qualityRetract},true));
 });
 function message(e){$('full-error').hidden=!e;$('full-error').textContent=e instanceof TypeError?'暂时无法连接本机服务，请检查启动窗口是否仍在运行。':e?.message||e||'';if(e&&($('full-query-image').files[0]||$('full-query-image-example').checked)){$('full-image-status').className='error';$('full-image-status').textContent=e?.message||String(e);}}
 function panel(name){document.querySelectorAll('.full-panel').forEach(x=>x.hidden=x.id!=='full-panel-'+name);document.querySelectorAll('[data-full-panel]').forEach(x=>x.setAttribute('aria-selected',String(x.dataset.fullPanel===name)));}
 function controls(){
  document.querySelectorAll('#complete button,#complete input,#complete select,#complete textarea').forEach(e=>e.disabled=busy||!token);
  $('full-refresh').disabled=busy;
  const edit=role()!=='reader',review=role()==='reviewer';
  const preparing=state?.tasks.some(t=>t.id.startsWith('T-')&&['QUEUED','RUNNING'].includes(t.state));
  ['full-upload-submit','full-edit-submit','full-feedback-submit','full-feedback-issue','full-resolve','full-reprocess'].forEach(id=>$(id).disabled=busy||preparing||!token||!edit);
  $('full-reprocess').textContent=preparing?'草稿正在准备，请稍候…':'按当前设置重新检查加工结果';
  document.querySelectorAll('[data-full-sample]').forEach(e=>e.disabled=busy||preparing||!token||!edit);
  const draftTask=state?.tasks.some(t=>['QUEUED','RUNNING','PAUSED','PAUSING','CANCELLING'].includes(t.state));
  document.querySelectorAll('[data-full-discard],[data-full-restore-draft],[data-full-cleanup],#full-discard-yes').forEach(e=>e.disabled=busy||draftTask||!token||!edit);
  ['full-backup','full-restore-check','full-revoke'].forEach(id=>$(id).disabled=busy||!token||!review);
  const staleDraft=draft?.state==='DRAFT'&&state&&draft.base!==state.fingerprint;
  $('full-publish').disabled=busy||!token||!review||staleDraft||draft?.state!=='DRAFT'||Boolean(draft?.payload.issues.length)||!$('full-draft-review').checked||(draft?.payload.quality_review.length>0&&!$('full-draft-quality').checked)||(draft?.payload.graph_update&&draft.payload.graph_update.status!=='READY');
  $('full-publish').textContent=publishing?'正在发布，请稍候…':draft?.state==='PUBLISHED'?'此版本已发布':draft?.state==='SUPERSEDED'?'已有发布版本，无需重复发布':staleDraft?'草稿已过期，请重新准备':'确认发布此版本';
  if($('full-graph-prepare'))$('full-graph-prepare').disabled=busy||preparing||!token||!edit||draft?.state!=='DRAFT'||Boolean(draft?.payload.issues.length);
  $('full-cloud-answer').disabled=busy||!token||!lastQuery||!$('full-cloud-consent').checked||lastQuery.fingerprint!==state?.fingerprint||lastQuery.quality_revision!==state?.quality_revision||lastQuery.options.role!==role();
  document.querySelectorAll('[data-quality-up],[data-quality-down],[data-quality-open],[data-quality-retract]').forEach(e=>e.disabled=busy||!token||!lastQuery?.quality_receipt||lastQuery.options.role!==role());
  $('full-to-feedback').disabled=busy||!lastQuery;
  const hasImage=Boolean($('full-query-image').files[0]||$('full-query-image-example').checked),localImage=$('full-image-backend').value==='clip';
  $('full-image-consent').disabled=busy||!token||!hasImage||localImage;
  $('full-query-submit').textContent=busy?'正在处理本次请求…':hasImage?($('full-cloud-consent').checked?'查图并生成回答':localImage?'用本地 CLIP 查图':'查找相似图片'):$('full-cloud-consent').checked?'查询并生成回答':'仅检索资料';
 }
 async function api(action,fields={}){
  const hello=await fetch('/api/knowledge/state',{cache:'no-store'}).then(r=>r.json());token=hello.token;
  const r=await fetch('/api/knowledge/workspace',{method:'POST',headers:{'Content-Type':'application/json','X-Knowledge-Token':token},body:JSON.stringify({action,fields,role:role()})});
  const result=await r.json();if(!r.ok)throw Error(result.error||'操作失败');return result;
 }
 async function readAction(action,params={}){const r=await fetch('/api/knowledge/workspace?'+new URLSearchParams({action,role:role(),...params}),{cache:'no-store'});const value=await r.json();if(!r.ok)throw Error(value.error||'读取失败');return value;}
 async function operation(fn){if(busy||!token)return;busy=true;message('');controls();try{return await fn();}catch(e){message(e);}finally{busy=false;controls();}}
 async function fileData(input){const f=input.files[0];if(!f)throw Error('请先选择文件');if(f.size>12*1024*1024)throw Error('文件超过 12MB');return new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(String(r.result).split(',')[1]);r.onerror=()=>reject(Error('文件读取失败'));r.readAsDataURL(f);});}
 function options(select,docs,empty){const prior=select.value;select.innerHTML=(empty?'<option value="">'+empty+'</option>':'')+docs.map(d=>`<option value="${esc(d.id)}">${esc(d.title)} · ${esc(d.edition)}</option>`).join('');if([...select.options].some(o=>o.value===prior))select.value=prior;}
 function cleanupButton(d){return d.remote_cleanup_available?`<button type="button" class="text-button full-discard-button" data-full-cleanup="${esc(d.id)}">清理 RAGFlow 残留</button>`:'';}
 function renderState(){
  const ordinary=state.documents.filter(d=>d.category!=='feedback');
  $('full-status').textContent=`已连接 · ${ordinary.length} 份资料 · ${state.documents.filter(d=>d.category==='feedback').length} 份反馈 · 集合版本 ${state.fingerprint.slice(0,12)}`;
  $('full-model-status').textContent=Object.entries(state.models).map(([k,v])=>({e5:'E5 语义',reranker:'MiniLM 学习重排',clip:'CLIP 图像',ocr:'OCR'}[k]||k)+' '+(v?'已就绪':'未就绪')).join(' · ');
  options($('full-upload-target'),ordinary,'新建一份资料');options($('full-edit-document'),ordinary);options($('full-revoke-document'),ordinary);
  const publishedFeedback=state.drafts.filter(d=>d.state==='PUBLISHED'&&d.document_id.startsWith('FB'));
  $('full-feedback-published').innerHTML=publishedFeedback.map(d=>`<option value="${esc(d.id)}">${esc(d.document_id)} · 修订 ${d.revision}</option>`).join('');
  options($('full-query-documents'),ordinary,'全部可见的已发布资料');
  $('full-library').textContent='';
  $('full-samples').innerHTML=(state.examples.samples||[]).map(s=>`<button class="text-button" data-full-sample="${esc(s.id)}">${esc({word1:'Word 基础样例',word2:'Word 移动与重复内容修订',excel:'Excel 表格样例',scan:'扫描 PDF 样例'}[s.id]||s.id)}</button>`).join('');
  if(!$('full-query-example').options.length){queryExamples=[...(state.examples.queries||[]).map(question=>({question})),...graphExamples.map(question=>({question,graph:true}))].filter((example,i,all)=>all.findIndex(x=>x.question===example.question)===i);$('full-query-example').innerHTML=queryExamples.map((example,i)=>`<option value="${i}">${esc(example.question)}</option>`).join('');$('full-query').value=queryExamples[0]?.question||'';}
  $('full-tasks').innerHTML=state.tasks.length?state.tasks.slice(0,5).map(t=>`<div class="full-task"><b>${esc({QUEUED:'等待处理',RUNNING:'正在处理',DONE:'准备完成',FAILED:'处理失败',INTERRUPTED:'处理被中断',PAUSING:'正在暂停',PAUSED:'已暂停',CANCELLING:'正在停止',CANCELLED:'已停止'}[t.state]||t.state)}</b><progress max="100" value="${t.progress}"></progress><p>${esc(t.message)}</p>${t.result?.draft_id?`<button class="text-button" data-full-draft="${esc(t.result.draft_id)}">核对这次修订</button>`:''}</div>`).join(''):'<p class="subtle">没有正在处理的任务。</p>';
  $('full-history').innerHTML=state.drafts.map(d=>`<div class="full-task"><b>${esc(d.title||d.document_id)} · 修订 ${d.revision}</b><p>${esc({DRAFT:'等待确认',PUBLISHED:'已发布',SUPERSEDED:'已有发布版本替代'}[d.state]||d.state)} · ${esc(new Date(d.created).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}))}</p><button class="text-button" data-full-draft="${esc(d.id)}">查看差异</button>${['DRAFT','SUPERSEDED'].includes(d.state)&&role()!=='reader'?`<button type="button" class="text-button full-discard-button" data-full-discard="${esc(d.id)}">删除草稿</button>`:''}${cleanupButton(d)}${d.state==='PUBLISHED'?`<button class="text-button" data-full-rollback="${esc(d.id)}" ${role()!=='reviewer'?'disabled':''}>基于此版本恢复</button>`:''}</div>`).join('')||'<p class="subtle">暂无修订记录。</p>';
  const deleted=state.deleted_drafts||[];$('full-deleted-wrap').hidden=!deleted.length;
  $('full-deleted-count').textContent='已删除的草稿（'+deleted.length+'，可恢复）';
  $('full-deleted-list').innerHTML=deleted.map(d=>`<div class="full-task"><b>${esc(d.title||d.document_id)} · 修订 ${d.revision}</b><p class="subtle">已退出待发布列表；原创建时间 ${esc(new Date(d.created).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}))}</p>${role()!=='reader'?`<button type="button" class="text-button" data-full-restore-draft="${esc(d.id)}">恢复草稿</button>`:''}${cleanupButton(d)}</div>`).join('');
  $('full-backup-list').innerHTML=state.backups.map(b=>`<option value="${esc(b.id)}">${esc(b.id)} · ${esc(new Date(b.created).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}))}</option>`).join('');
  $('full-audit').innerHTML=state.audit.map(a=>`<p class="full-source-meta">${esc(new Date(a.time).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}))} · ${esc(a.role)} · ${esc(a.action)}</p>`).join('');
  $('full-revoked-list').innerHTML=(state.revoked||[]).map(d=>`<p>${esc(d.title)} <button class="text-button" data-full-reactivate="${esc(d.id)}">重新启用此资料</button></p>`).join('');
  const report=state.evaluation;$('full-validation').innerHTML=report?`<p><b>${report.passed?'核心验证通过':'存在待核对项'}</b></p><p>${esc(report.summary||'')}</p><ul>${Object.entries(report.checks||{}).map(([k,v])=>`<li>${v?'通过':'未通过'} · ${esc(k)}</li>`).join('')}</ul>`:'<p class="subtle">验证报告准备中。</p>';
  if(report?.retrieval_comparison)$('full-validation').innerHTML+=`<p>固定留出集：规则检索 ${report.retrieval_comparison.rules.passed}/${report.retrieval_comparison.rules.total}；学习检索 ${report.retrieval_comparison.learned.passed}/${report.retrieval_comparison.learned.total}。</p><p class="subtle">${esc(report.holdout_notice)}</p><p class="subtle">${report.fingerprint===state.fingerprint?'验证对应当前资料集合':'资料已变化，以上为历史验证记录。'}</p>`;
  if(lastQuery&&(lastQuery.fingerprint!==state.fingerprint||lastQuery.quality_revision!==state.quality_revision))$('full-cloud-result').textContent='资料或评价已更新，请先重新检索再生成回答。';
  controls();window.dispatchEvent(new CustomEvent('knowledge-state',{detail:{role:role(),fingerprint:state.fingerprint,drafts:state.drafts,tasks:state.tasks}}));
 }
 async function refresh(){state=await readAction('state');renderState();}
 function schedulePoll(){if(pollTimer)clearTimeout(pollTimer);pollTimer=setTimeout(poll,1400);}
 async function poll(){
  if(busy){schedulePoll();return;}
  try{
   await refresh();
   const completed=state.tasks.filter(t=>pendingTasks.has(t.id)&&['DONE','FAILED','INTERRUPTED'].includes(t.state));
   completed.forEach(t=>pendingTasks.delete(t.id));
   const latest=completed.find(t=>t.result?.draft_id);
   // Tasks arrive newest first. Open only the newest watched result, never let
   // an older completion replace the draft the user is currently reviewing.
   if(latest){busy=true;controls();try{await loadDraft(latest.result.draft_id);}finally{busy=false;controls();}}
   if(state.tasks.some(t=>t.id.startsWith('T-')&&['QUEUED','RUNNING'].includes(t.state)))schedulePoll();
  }catch(e){message(e);}
 }
 async function queued(action,fields){const r=await api(action,fields);pendingTasks.add(r.task_id);await refresh();schedulePoll();return r;}
 async function inspect(id){
  const value=await readAction('document',{document_id:id});const box=$('full-document');box.hidden=false;
  box.innerHTML=`<h3>${esc(value.document.title)}</h3><p>${value.nodes.length} 个来源对象 · ${value.records.length} 条检索记录 · ${esc(value.document.edition)}</p><p class="subtle">下面展示当前有效内容；PDF 不会因知识库编辑自动被重写。来源对象与检索记录分别保留映射。</p><div class="full-source-list">${value.nodes.map(n=>`<details><summary>${esc(kind[n.kind]||n.kind)} · ${esc(n.location||'第 '+n.page+' 页')} · ${esc(n.text.slice(0,65))}</summary><pre>${esc(n.text)}</pre>${n.image_url?`<img src="${esc(n.image_url)}" alt="资料图片">`:''}<p><a href="${esc(n.source_url)}" target="_blank" rel="noopener">打开实际来源位置</a></p><p class="full-source-meta">对象 ${esc(n.id)} · 关联检索记录 ${esc((value.source_to_records[n.id]||[]).join('、'))}</p>${n.confidence!==undefined?`<p>OCR 置信度 ${n.confidence.toFixed(3)}，需对照原图核验。</p>`:''}</details>`).join('')}</div>`;
 }
 async function editLoad(){
  if(!$('full-edit-document').value)return;editDocument=await readAction('document',{document_id:$('full-edit-document').value});
  const processing=editDocument.document.processing_settings||{};$('full-processing-chunk').value=String(processing.chunk_chars||1400);$('full-processing-tokens').value=String(processing.text_max_tokens||512);
  $('full-edit-node').innerHTML=editDocument.nodes.map(n=>`<option value="${esc(n.id)}">${esc(kind[n.kind]||n.kind)} · ${esc(n.location||'第 '+n.page+' 页')} · ${esc(n.text.slice(0,45))}</option>`).join('');fillEdit();
 }
 function fillEdit(){const n=editDocument?.nodes.find(n=>n.id===$('full-edit-node').value);if(!n)return;
  $('full-edit-location').textContent=n.location||'第 '+n.page+' 页';$('full-edit-text').value=n.text;
  $('full-edit-table-wrap').hidden=n.kind!=='table';$('full-edit-text-wrap').hidden=n.kind==='table';$('full-edit-image-wrap').hidden=n.kind!=='image';
  if(n.image_url)$('full-edit-image-preview').src=n.image_url;
  if(n.kind==='table')$('full-edit-table').innerHTML=(n.cells||n.text.split('\n').map(s=>s.split('|'))).map(row=>`<tr>${row.map(c=>`<td><input aria-label="表格单元格" value="${esc(c)}"></td>`).join('')}</tr>`).join('');
 }
 async function loadDraft(id){
  draft=await readAction('draft',{id});
  if(draft.state==='DISCARDED'){draft=null;$('full-draft').hidden=true;$('full-history-status').textContent='这份草稿已删除，可在“已删除的草稿”中恢复。';return;}
  const p=draft.payload;$('full-draft').hidden=false;
  $('full-draft-review').checked=false;$('full-draft-quality').checked=false;
  let publishStatus=$('full-publish-status');if(!publishStatus){publishStatus=document.createElement('p');publishStatus.id='full-publish-status';publishStatus.setAttribute('role','status');publishStatus.setAttribute('aria-live','polite');$('full-publish').after(publishStatus);}
  publishStatus.className='subtle';publishStatus.textContent='';
  if(draft.state==='DRAFT'&&state&&draft.base!==state.fingerprint){publishStatus.className='error';publishStatus.textContent='这份草稿生成后，知识库已发生变化，不能直接发布。请到“资料接入”重新选择目标资料并上传文件生成新草稿，原草稿内容仍可预览。';}
  else if(draft.state==='PUBLISHED'){const graph=p.graph_update;publishStatus.textContent='此版本已经发布，无需重复点击。'+(graph?.status==='READY'?' 图谱已处理，得到 '+(graph.stats?.relations??0)+' 条通过校验的关系。':'');}
  else if(draft.state==='SUPERSEDED'){
   publishStatus.textContent=`这份重复草稿已有 ${draft.current_published_version||'更新'} 发布版本，无需再发布。`;
   if(draft.current_published_id){const b=document.createElement('button');b.type='button';b.className='text-button';b.dataset.fullDraft=draft.current_published_id;b.textContent='查看已经发布的版本';publishStatus.append(' ',b);}
  }
  $('full-draft-title').textContent=`${p.metadata.title} · 修订 ${draft.revision} · ${{PUBLISHED:'已发布',DRAFT:'待确认',SUPERSEDED:'已有发布版本替代'}[draft.state]||draft.state}`;
  const counts={};p.changes.forEach(c=>counts[c.change]=(counts[c.change]||0)+1);
  $('full-draft-stats').textContent=`${p.stats.objects} 个对象；新增 ${counts.added||0}、修改 ${counts.modified||0}、移动 ${counts.moved||0}、删除 ${counts.removed||0}。语义向量新增 ${p.stats.semantic_new}、复用 ${p.stats.semantic_reused}；图片向量新增 ${p.stats.image_new??0}、复用 ${p.stats.image_reused??p.stats.images}。`;
  $('full-draft-preview').href=p.preview_url;
  const maintenance=p.maintenance,maintenanceBox=$('full-maintenance');maintenanceBox.hidden=!maintenance;
  if(maintenance){const names={record:'检索记录',text:'文字',ocr:'OCR结果',encoding_text:'编码输入',keywords:'关键词',text_embedding:'文本向量',image_embedding:'图片向量',overview:'文档概况',citation:'引用位置',graph_extraction:'关系抽取',graph_relations:'关系与来源聚合',graph_groups:'分组摘要',graph_release:'图谱版本',legacy_relation:'原图谱关系',legacy_description:'原实体描述',legacy_report:'原社区报告',reference_check:'反馈依据校验'},actions={computed:'重新构建',reused:'沿用上一版',cached:'复用加工缓存',withdrawn:'退出当前版本'};maintenanceBox.innerHTML=`<h4>这次修改影响了什么</h4><p>重新构建 ${maintenance.stats.computed} 项，沿用上一版 ${maintenance.stats.reused} 项，复用缓存 ${maintenance.stats.cached} 项，退出 ${maintenance.stats.withdrawn} 项。</p><p class="subtle">依据实际输入、上下文和配置计算，共 ${maintenance.stats.edges} 条加工依赖。构建数包含普通文字处理，不等于模型调用次数。</p><details><summary>展开逐项处理原因与输入依赖</summary><div class="table-scroll"><table><thead><tr><th>加工结果</th><th>处理</th><th>原因</th></tr></thead><tbody>${maintenance.changes.slice(0,120).map(x=>`<tr><td>${esc(names[x.kind]||x.kind)} · ${esc(x.label)}<details><summary>实际输入</summary><p class="full-source-meta">${x.inputs.map(esc).join('<br>')}</p></details></td><td>${esc(actions[x.action]||x.action)}</td><td>${esc(x.reason)}${x.affected?' · 属于新旧依赖检查范围':''}</td></tr>`).join('')}</tbody></table></div>${maintenance.changes.length>120?'<p class="subtle">此处显示前120项，完整清单随修订记录保存。</p>':''}</details>${(maintenance.external_dependents||[]).length?'<p>发布后将停用失效反馈：</p>'+maintenance.external_dependents.map(x=>'<p>'+esc(x.title)+'：'+esc(x.reason)+'</p>').join(''):''}${p.model_processing_counts?`<p class="full-source-meta">本地模型统计：${Object.entries(p.model_processing_counts).map(([k,v])=>esc(({text_inferences:'文本编码推理',text_cache_hits:'文本模型缓存',image_inferences:'图片编码推理',image_cache_hits:'图片模型缓存',ocr_inferences:'OCR识别',ocr_cache_hits:'OCR缓存'})[k]||k)+' '+v).join(' · ')||'加工输出可复用，无新增本地模型推理。'}</p>`:''}<p class="subtle">未启用的生成式图片描述及完整社区报告不计入已实现加工项。</p>`;}
  const graph=p.graph_update,graphBox=$('full-draft-graph');
  graphBox.hidden=!graph;
  if(graph){graphBox.innerHTML=`<h4>本次领域图谱</h4><p><b>${esc({READY:'已准备，等待共同发布',FAILED:'准备失败，旧版本继续有效',WAITING:'等待准备',WAITING_ALIGNMENT:'请先核对来源对应关系'}[graph.status]||graph.status)}</b></p><p>${esc(graph.notice||'')}</p>${graph.stats?`<p>关系 ${graph.stats.relations} 条；本次真实请求 ${graph.stats.cloud_calls} 次；复用已校验缓存 ${graph.stats.cache_hits} 段。</p><p class="full-source-meta">图谱版本 ${esc(graph.version)} · ${esc(graph.community_mode)}</p>`:''}${graph.diff?['added','removed'].map(k=>`<details><summary>${k==='added'?'新增关系':'本资料撤回的关系'}（${graph.diff[k].length}）</summary>${graph.diff[k].map(r=>`<p><b>${esc(r.subject)} —${esc(r.predicate)}→ ${esc(r.object)}</b>${r.condition?' · '+esc(r.condition):''}</p>${r.supports.map(s=>`<blockquote>${esc(s.quote)}</blockquote>`).join('')}`).join('')||'<p>无</p>'}</details>`).join(''):''}`;}
  $('full-graph-prepare').hidden=draft.state!=='DRAFT'||!graph||graph.status==='READY';
  $('full-draft-diff').innerHTML=p.changes.filter(c=>c.change!=='unchanged').map(c=>`<details class="full-diff"><summary>${esc({added:'新增',modified:'修改',moved:'位置移动，内容可复用',removed:'删除'}[c.change]||c.change)} · ${esc(c.after_location||c.before_location||c.id)}</summary><div class="full-diff-pair"><div><b>修改前</b><pre>${esc(c.before||'无原对象')}</pre></div><div><b>修改后</b><pre>${esc(c.after||'已移除')}</pre></div></div></details>`).join('');
  $('full-draft-issues').innerHTML=p.issues.map(i=>`<div class="full-issue"><b>${esc(i.reason)}</b><p>新位置：${esc(i.new_location||i.new_id)}</p><p>${esc(i.text)}</p><label>确认来源对应关系</label><select data-full-resolution="${esc(i.new_id)}"><option value="">请选择</option><option value="new">作为新增对象，不沿用旧标识</option>${i.candidates.map(c=>`<option value="${esc(c)}">${esc(i.candidate_details?.find(d=>d.id===c)?.location||c)} · ${esc(i.candidate_details?.find(d=>d.id===c)?.text?.slice(0,45)||'')}</option>`).join('')}</select></div>`).join('');
  $('full-resolve').hidden=!p.issues.length;$('full-draft-quality').closest('label').hidden=!p.quality_review.length;$('full-draft-quality').checked=false;$('full-draft-review').checked=draft.state==='PUBLISHED';
  let quality=$('full-quality-details');if(!quality){quality=document.createElement('div');quality.id='full-quality-details';$('full-draft-quality').closest('label').before(quality);}
  quality.hidden=!p.quality_review.length;quality.innerHTML=p.quality_review.length?`<h4>需要人工核对的提取结果</h4>${p.quality_review.map(id=>{const n=p.nodes.find(n=>n.id===id);return `<div class="full-issue"><b>${esc(n?.location||id)}</b><p>${n?.confidence!==undefined?'OCR 置信度 '+n.confidence.toFixed(3):'包含没有缓存值的公式'}</p><pre>${esc(n?.text||'')}</pre>${n?.formulas?.length?`<pre>${esc(n.formulas.map(f=>JSON.stringify(f)).join('\n'))}</pre>`:''}</div>`;}).join('')}`:'';
  $('full-publish-note').textContent=draft.state==='SUPERSEDED'?'这份草稿仅保留用于历史核对，请查看已发布版本。':draft.state==='PUBLISHED'?'可以到“智能检索”查询当前发布版本。':state&&draft.base!==state.fingerprint?'保留草稿供预览；如确需再次修改，请基于当前资料重新准备。':p.issues.length?'存在不确定来源匹配，发布前必须逐项选择。':role()!=='reviewer'?'切换为“审核与管理人员”后，可以确认发布。':'确认前旧版本继续可查；确认后文档、结构与检索记录一起切换。';
  panel('revision');if([...$('full-edit-document').options].some(o=>o.value===draft.document_id))$('full-edit-document').value=draft.document_id;await editLoad();controls();
 }
 function requestDiscard(id){
  const value=state.drafts.find(d=>d.id===id);if(!value)return;
  discardCandidate={...value};$('full-discard-summary').textContent=(value.title||value.document_id)+' · 修订 '+value.revision;
  $('full-discard-confirm').hidden=false;$('full-discard-confirm').scrollIntoView({behavior:'smooth',block:'center'});controls();
 }
 $('full-discard-cancel').addEventListener('click',()=>{discardCandidate=null;$('full-discard-confirm').hidden=true;});
 $('full-discard-yes').addEventListener('click',()=>operation(async()=>{
  if(!discardCandidate)return;const selected=discardCandidate;
  const result=await api('discard_draft',{id:selected.id,binding:selected.binding});
  for(const task of state.tasks)if(task.result?.draft_id===selected.id)pendingTasks.delete(task.id);
  if(draft?.id===selected.id){draft=null;$('full-draft').hidden=true;$('full-draft-review').checked=false;}
  discardCandidate=null;$('full-discard-confirm').hidden=true;await refresh();$('full-history-status').textContent=result.notice;
 }));
 function renderSearch(r){
  if(r.image_retrieval){const image=r.image_retrieval;$('full-image-status').className='subtle';$('full-image-status').textContent=`RAGFlow 图片检索：当前范围 ${image.images} 张，返回 ${image.returned} 张，阈值过滤 ${image.filtered} 张；本次新图片编码 ${image.new_model_calls} 次。${image.returned?'':'未找到达到当前阈值的相似图片，可调整范围或阈值。'}`;}
  else if(r.query_image_url){$('full-image-status').className='subtle';$('full-image-status').textContent='本次使用备选 CLIP 本地图片检索，图片编码未调用云端 API。';}
  else $('full-image-status').textContent='';
  $('full-image-consent').checked=false;if(lastFields)lastFields.allow_image_api=false;
  lastQuery=r;if(state)state.quality_revision=r.quality_revision;renderQuality(r);$('full-cloud-consent').checked=false;$('full-cloud-panel').hidden=false;$('full-cloud-result').textContent=r.evidence.length?'已找到相关资料。若需要直接回答，请勾选提问处的“同时生成直接回答”，再点击“根据当前资料生成回答”。':'当前范围没有足够资料支持这个问题，无法据此给出答案。请补充资料或调整范围。';
  $('full-search-trace').innerHTML=`<p><b>${r.evidence.length?'找到 '+r.evidence.length+' 项可核对证据':'当前范围内没有足够依据'}</b> · ${Math.round(r.elapsed_ms)} ms</p><p class="subtle">${esc(r.mode)}</p><ol class="full-trace-list"><li><span>范围限定</span><b>${r.scope.documents} 份资料 / ${r.scope.objects} 个对象</b></li><li><span>文档级筛选</span><b>${r.document_ranking.filter(d=>d.selected).length} 份</b></li><li><span>内容与补充召回</span><b>${r.local_ids.length} / ${r.global_ids.length} 个</b></li><li><span>视觉候选</span><b>${r.visual_candidates?.length||0} 个</b></li><li><span>重排与上下文回查</span><b>${r.candidates.length} 个候选</b></li></ol><p class="subtle">${esc(r.ranker_note)}</p>${r.missing_identifiers.length?`<p class="error">缺少编号：${r.missing_identifiers.map(esc).join('、')}</p>`:''}`;
  $('full-trace-details').hidden=false;$('full-trace-body').innerHTML=`<h4>文档候选</h4>${r.document_ranking.map(d=>`<p>${esc(d.title)} · r=${d.relevance.toFixed(3)} · ${d.selected?'入选':'未入选'}${d.reserved?' / 反馈保留':''}</p>`).join('')}<h4>被范围条件排除</h4>${r.scope.excluded.map(d=>`<p>${esc(d.title)} · ${esc(d.reason)}</p>`).join('')||'<p>无</p>'}<h4>反馈适用性</h4>${r.feedback_checks.map(d=>`<p>${esc(d.document_id)} · ${esc(d.reason)}</p>`).join('')||'<p>当前范围无反馈</p>'}`;
  $('full-answer').hidden=false;$('full-answer').innerHTML=`<details><summary>查看原文摘录 · ${esc(r.answer.label)}</summary>${r.answer.scope_note?`<p>${esc(r.answer.scope_note)}</p>`:''}<div class="full-excerpt">${esc(r.answer.text)}</div>${r.query_image_url?`<p>本次实际查询图片</p><img src="${esc(r.query_image_url)}" alt="查询图片">`:''}</details>`;
  $('full-evidence').innerHTML=r.evidence.map(e=>`<article class="panel full-hit" id="evidence-${esc(e.evidence_id)}"><span class="tag">${esc(e.evidence_id)} · ${esc(e.source_type==='user_feedback'?'补充反馈':e.source_type==='user_revision'?'用户修订':e.graph_unit_id?'GraphRAG 原文证据':'来源资料')}</span><h3>${esc(e.title)}</h3><p class="full-source-meta">${esc(e.location||'第 '+e.page+' 页')} · ${esc(e.version)} · ${esc(e.jurisdiction)}</p><p class="full-source-meta">来源渠道：${esc((e.origins||[]).join('、'))}</p><p class="full-source-meta">相关性 ${e.relevance.toFixed(3)} · 评价后排序分数 ${(e.ranking_score_after_quality??e.final_score).toFixed(4)}${e.feedback_applied?' · 适用反馈已加权':''}</p><blockquote>${esc(e.text||'图像证据：请结合原图、关联图注或 OCR 核对。')}</blockquote>${e.image_url?`<img src="${esc(e.image_url)}" alt="实际命中图片">`:''}<a href="${esc(e.source_url)}" target="_blank" rel="noopener">打开实际来源</a><details><summary>原文关联与上下文（${e.context.length} 项）</summary><p class="full-source-meta">检索记录 ${esc(e.id)}；来源对象 ${esc((e.source_ids||[e.id]).join('、'))}${e.graph_unit_id?'<br>原 GraphRAG 文本块 '+esc(e.graph_unit_id)+'；关系 '+esc((e.graph_relation_ids||[]).join('、')||'社区补充召回'):''}</p>${e.context.map(c=>`<blockquote>${esc(c.text)}</blockquote>${c.image_url?`<img src="${esc(c.image_url)}" alt="关联原图">`:''}<a href="${esc(c.source_url)}" target="_blank" rel="noopener">上下文来源</a>`).join('')}</details>${qualityCard(e)}</article>`).join('');controls();window.dispatchEvent(new CustomEvent('knowledge-query',{detail:r}));
 }
 function renderGeneratedAnswer(response){
  const model=response.answer,answer=model.raw_answer,retrieval=response.retrieval;
  const sources=retrieval.evidence.flatMap(e=>[e,...e.context]);
  $('full-cloud-result').innerHTML=`<span class="tag">${model.cache_hit?'复用已校验的模型回答':model.answer_source==='ragflow_chat_api_no_fallback'?'本次 RAGFlow 聊天模型生成回答':'本次千问生成回答'}</span><h4>${answer.status==='insufficient_evidence'?'当前资料不足，以下说明已知信息与缺失依据':'针对你的问题'}</h4><div class="full-direct-answer">${esc(answer.answer)}</div><details><summary>核对回答引用的依据（${answer.citations.length} 项）</summary>${answer.citations.map(c=>{const evidence=model.evidence.find(e=>e.id===c.id),source=sources.find(e=>e.id===evidence?.node_id);return `<p><b>[${esc(c.id)}]</b> ${esc(source?.title||'资料依据')} · ${esc(evidence?.active_version||'')}</p><blockquote>${esc(c.quote||c.observation||'')}</blockquote>${source?.source_url?`<a href="${esc(source.source_url)}" target="_blank" rel="noopener">打开引用原文</a>`:''}`;}).join('')}</details><details><summary>模型调用记录</summary><p class="full-source-meta">${esc(model.model_returned)} · 请求 ${esc(model.request_id)}</p></details>`;
 }
 async function generateCurrentAnswer(){
  if(!lastQuery||!lastFields)throw Error('请先检索本次问题');
  if(!lastQuery.evidence.length){$('full-cloud-result').textContent='当前资料不足，无法生成有依据的答案；本次未调用回答模型。';return;}
  if(!state.api_allowed){$('full-cloud-result').textContent='资料检索已完成，尚未调用模型生成答案。请到页面上方“RAGFlow 连接与资料同步”，配置回答通道，勾选“允许模型调用”并保存。若使用千问，可选择“直连千问”；若使用 RAGFlow 聊天模型，需先在 RAGFlow 配置可用聊天模型。随后勾选本次“同时生成直接回答”再生成。';return;}
  $('full-cloud-result').textContent='正在根据本次资料组织回答并校验引用，请稍候…';
  try{const response=await api('answer',{...lastFields,allow_api_call:true,expected_fingerprint:lastQuery.fingerprint,expected_quality_revision:lastQuery.quality_revision});renderGeneratedAnswer(response);}
  catch(error){$('full-cloud-result').textContent='回答未生成：'+(error.message||'模型调用失败')+'。本次检索依据仍保留在下方。';throw error;}
 }
 async function queryFields(){
  const selected=$('full-query-documents').value,ids=selected?[selected]:state.documents.filter(d=>d.category!=='feedback').map(d=>d.id);if(!ids.length)throw Error('当前没有可检索资料，请先接入并同步资料');
  const f={quality_actor:qualityActor,question:$('full-query').value,device:$('full-query-device').value,category:$('full-query-category').value,jurisdiction:$('full-query-region').value,engine:$('full-query-engine').value,document_ids:ids,lambda_document:Number($('full-query-weight').value),lambda_content:Number($('full-query-weight').value),threshold:Number($('full-query-threshold').value),image_example:$('full-query-image-example').checked};
  f.image_backend=$('full-image-backend').value;f.image_threshold=Number($('full-image-threshold').value);f.allow_image_api=$('full-image-consent').checked;
  if($('full-query-image').files[0])f.image_base64=await fileData($('full-query-image'));
  return f;
 }
 function processingSettings(){return {chunk_chars:Number($('full-processing-chunk').value),text_max_tokens:Number($('full-processing-tokens').value)};}
 function toFeedback(){
  if(!lastQuery)return;$('full-feedback-question').value=lastQuery.question;
  $('full-feedback-device').value=lastQuery.options.device==='all'?'wire_rope':lastQuery.options.device;
  const sources=lastQuery.evidence.flatMap(e=>[e,...e.context.map(c=>({...c,title:e.title,evidence_id:e.evidence_id+' 上下文'}))]).filter(e=>e.text.length>=10&&e.source_type!=='user_feedback');
  const unique=sources.filter((e,i,a)=>a.findIndex(x=>(x.source_object_id||x.id)===(e.source_object_id||e.id))===i);
  $('full-feedback-references').innerHTML=unique.map((e,i)=>`<label class="full-check"><input type="checkbox" data-full-feedback-include="${i}" ${i===0?'checked':''}>${esc(e.evidence_id)} · ${esc(e.title)}</label><textarea rows="3" data-full-feedback-ref="${i}" data-object="${esc(e.source_object_id||e.id)}">${esc(e.text)}</textarea>`).join('');panel('feedback');
 }
 $('full-intake-form').addEventListener('submit',e=>{e.preventDefault();operation(async()=>queued('stage',{document_id:$('full-upload-target').value||undefined,title:$('full-upload-title').value,filename:$('full-upload-file').files[0].name,data_base64:await fileData($('full-upload-file')),device:$('full-upload-device').value,category:$('full-upload-category').value,jurisdiction:$('full-upload-region').value,update_graph:$('full-upload-graph').checked,allowed_roles:$('full-upload-access').value==='reviewer'?['reviewer']:['reader','editor','reviewer']}));});
 $('full-query-form').addEventListener('submit',e=>{e.preventDefault();operation(async()=>{const generate=$('full-cloud-consent').checked;lastFields=await queryFields();if(lastFields.image_base64||lastFields.image_example){$('full-image-status').className='subtle';$('full-image-status').textContent=lastFields.image_backend==='clip'?'正在执行 CLIP 本地图片检索…':'正在检查当前版本图片索引、编码未缓存图片并请求 RAGFlow 检索…';}renderSearch(await api('query',lastFields));$('full-cloud-panel').scrollIntoView({behavior:'smooth',block:'start'});if(generate)await generateCurrentAnswer();});});
 $('full-edit-form').addEventListener('submit',e=>{e.preventDefault();operation(async()=>{
  const n=editDocument?.nodes.find(n=>n.id===$('full-edit-node').value);if(!n)throw Error('请先选择资料对象');
  const f={document_id:editDocument.document.id,node_id:n.id,mode:n.kind==='image'?'image':n.kind==='table'?'table':'text',text:$('full-edit-text').value,update_graph:$('full-edit-graph').checked,processing_settings:processingSettings()};
  if(f.mode==='image')f.data_base64=await fileData($('full-edit-image'));
  if(f.mode==='table')f.cells=[...$('full-edit-table').rows].map(r=>[...r.cells].map(c=>c.querySelector('input').value));
  await queued('stage',f);
 });});
 $('full-reprocess').addEventListener('click',()=>operation(async()=>{if(!editDocument)throw Error('请先选择资料');await queued('stage',{document_id:editDocument.document.id,mode:'reprocess',processing_settings:processingSettings(),update_graph:$('full-edit-graph').checked});}));
 $('full-feedback-form').addEventListener('submit',e=>{e.preventDefault();operation(async()=>{
  const references=[...document.querySelectorAll('[data-full-feedback-ref]')].filter(c=>document.querySelector(`[data-full-feedback-include="${c.dataset.fullFeedbackRef}"]`)?.checked).map(c=>({id:c.dataset.object,quote:c.value}));
  await queued('feedback',{question:$('full-feedback-question').value,problem:$('full-feedback-problem').value,correction:$('full-feedback-correction').value,device:$('full-feedback-device').value,target_revision:$('full-feedback-version').value.trim(),conflict:$('full-feedback-conflict').checked,update_graph:$('full-feedback-graph').checked,references});
 });});
 document.querySelectorAll('[data-full-panel]').forEach(b=>b.addEventListener('click',()=>{panel(b.dataset.fullPanel);if(b.dataset.fullPanel==='search')window.dispatchEvent(new CustomEvent('knowledge-graph-open'));if(b.dataset.fullPanel==='revision'&&!editDocument)operation(editLoad);}));
 window.addEventListener('knowledge-remote-cleanup-finished',()=>{if(busy)schedulePoll();else operation(refresh);});
 window.addEventListener('knowledge-open-document',e=>operation(async()=>{panel('intake');await inspect(e.detail.id);$('full-document').scrollIntoView({block:'start',behavior:'smooth'});}));
 window.addEventListener('knowledge-open-draft',e=>operation(async()=>{await loadDraft(e.detail.id);$('full-draft').scrollIntoView({block:'start',behavior:'smooth'});}));
 $('full-role').addEventListener('change',()=>operation(refresh));$('full-refresh').addEventListener('click',()=>connect());
 for(const id of ['full-query-image','full-query-image-example','full-image-backend'])$(id).addEventListener('change',()=>{if($('full-image-backend').value==='clip')$('full-image-consent').checked=false;controls();});
 $('full-query-example').addEventListener('change',()=>{const example=queryExamples[Number($('full-query-example').value)];$('full-query').value=example?.question||'';if(example?.graph){$('full-query-engine').value='graph_hybrid';$('full-query-device').value='wire_rope';$('full-query-category').value='all';$('full-query-region').value='all';$('full-query-image').value='';$('full-query-image-example').checked=false;$('full-query-documents').value='USACE-GRAPHRAG-MANUAL';}});
 $('full-edit-document').addEventListener('change',()=>operation(editLoad));$('full-edit-node').addEventListener('change',fillEdit);
 $('full-draft-review').addEventListener('change',controls);$('full-draft-quality').addEventListener('change',controls);$('full-cloud-consent').addEventListener('change',controls);
 $('full-publish').addEventListener('click',()=>operation(async()=>{
  publishing=true;controls();const status=$('full-publish-status');status.className='subtle';status.textContent='正在校验草稿并同步 RAGFlow；成功后才切换发布版本，请勿重复点击。';
  try{
   draft=await api('publish',{id:draft.id,binding:draft.binding,reviewed:$('full-draft-review').checked,quality_reviewed:$('full-draft-quality').checked});
   await refresh();if([...$('full-query-documents').options].some(o=>o.value===draft.document_id))$('full-query-documents').value=draft.document_id;
   await loadDraft(draft.id);status.className='subtle';status.textContent='发布成功，当前版本已切换，RAGFlow 索引已同步。';window.dispatchEvent(new CustomEvent('rag-updated',{detail:{source:'workspace'}}));
  }catch(e){status.className='error';status.textContent='发布未完成：'+(e.message||e)+' 原有发布版本保持有效。';throw e;}
  finally{publishing=false;}
 }));
 $('full-resolve').addEventListener('click',()=>operation(async()=>{const resolutions={};document.querySelectorAll('[data-full-resolution]').forEach(c=>{if(c.value)resolutions[c.dataset.fullResolution]=c.value;});draft=await api('resolve',{id:draft.id,resolutions});await loadDraft(draft.id);}));
 $('full-graph-prepare').addEventListener('click',()=>operation(()=>queued('graph_prepare',{id:draft.id})));
 $('full-to-feedback').addEventListener('click',toFeedback);
  $('full-feedback-issue').addEventListener('click',()=>operation(async()=>{const r=await api('feedback_issue',{question:$('full-feedback-question').value,problem:$('full-feedback-problem').value});$('full-feedback-issue-result').textContent=r.notice+' 编号 '+r.id;await refresh();}));
 $('full-feedback-recheck').addEventListener('click',()=>operation(async()=>{const r=await api('recheck',{id:$('full-feedback-published').value});$('full-feedback-comparison').innerHTML=`<p>${esc(r.notice)}</p><ul>${r.checks.map(c=>`<li>${c.passed?'通过':'未通过'} · ${esc(c.name)}</li>`).join('')}</ul><div class="full-comparison"><div><h4>提交时</h4>${r.before?.evidence.slice(0,3).map(e=>`<blockquote class="full-excerpt">${esc(e.text)}</blockquote>`).join('')||'无原快照'}</div><div><h4>入库后</h4><div class="full-excerpt">${esc(r.after.answer.text)}</div></div></div>`;}));
 $('full-cloud-answer').addEventListener('click',()=>operation(async()=>{if(!$('full-cloud-consent').checked)return;$('full-cloud-consent').checked=false;await generateCurrentAnswer();}));
 $('full-backup').addEventListener('click',()=>operation(async()=>{const r=await api('backup');$('full-backup-result').innerHTML=`<p>已备份 ${r.files} 个原文与图片文件。</p><a href="${esc(r.url)}" download>下载备份</a>`;await refresh();}));
 $('full-restore-check').addEventListener('click',()=>operation(async()=>{const r=await api('restore_check',{id:$('full-backup-list').value});$('full-backup-result').textContent=`${r.passed?'隔离恢复校验通过':'恢复存在问题'}：数据库完整性 ${r.database_integrity?'通过':'失败'}，记录数量 ${r.row_counts?'一致':'不一致'}，原文指纹 ${r.source_hashes?'一致':'不一致'}。${r.notice}`;}));
 $('full-revoke').addEventListener('click',()=>operation(async()=>{await api('revoke',{document_id:$('full-revoke-document').value});await refresh();}));
 $('complete').addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;
  if(b.dataset.fullSample)operation(()=>queued('sample',{sample_id:b.dataset.fullSample,update_graph:$('full-upload-graph').checked}));
  if(b.dataset.fullInspect)operation(()=>inspect(b.dataset.fullInspect));
  if(b.dataset.fullDraft)operation(()=>loadDraft(b.dataset.fullDraft));
  if(b.dataset.fullCleanup&&!busy)window.dispatchEvent(new CustomEvent('knowledge-cleanup-draft',{detail:{id:b.dataset.fullCleanup}}));
  if(b.dataset.fullDiscard&&!busy)requestDiscard(b.dataset.fullDiscard);
  if(b.dataset.fullRestoreDraft)operation(async()=>{const selected=(state.deleted_drafts||[]).find(d=>d.id===b.dataset.fullRestoreDraft);if(!selected)return;const result=await api('restore_draft',{id:selected.id,binding:selected.binding});await refresh();$('full-history-status').textContent=result.notice;});
  if(b.dataset.fullRollback)operation(()=>queued('rollback',{id:b.dataset.fullRollback}));
  if(b.dataset.fullReactivate)operation(async()=>{await api('reactivate',{document_id:b.dataset.fullReactivate});await refresh();});
 });
 async function connect(){
  if(location.protocol==='file:'){$('full-status').textContent='本地文件预览：实时流程尚未连接';$('full-file-help').hidden=false;controls();return;}
  busy=true;controls();message('');try{const h=await fetch('/api/knowledge/state',{cache:'no-store'}).then(r=>r.json());if(!h.capabilities?.includes('knowledge-quality-v1'))throw Error('请重新启动“启动知识库展示.cmd”，加载带资料评价的新版本。');token=h.token;await refresh();state.tasks.filter(t=>t.id.startsWith('T-')&&['QUEUED','RUNNING'].includes(t.state)).forEach(t=>pendingTasks.add(t.id));if(pendingTasks.size)schedulePoll();$('full-file-help').hidden=true;}catch(e){token=null;message(e);$('full-file-help').hidden=false;}finally{busy=false;controls();}
 }
 connect();
})();
