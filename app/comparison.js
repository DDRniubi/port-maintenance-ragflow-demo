(function(){
 'use strict';
 const $=id=>document.getElementById(id),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 let token,first=true,poll,refreshTimer,loadSequence=0,data=null,lastState='',queryFingerprint=null,queryRole=null,selected=new Set(),removePreview=null,watchedRemoval=null;
 const role=()=>$('full-role').value;
 const activeStates=['QUEUED','RUNNING','PAUSING','PAUSED','CANCELLING'];
 const taskLabels={DONE:'同步完成',FAILED:'同步失败',INTERRUPTED:'任务中断',RUNNING:'同步中',QUEUED:'等待同步',PAUSING:'正在暂停',PAUSED:'已暂停',CANCELLING:'正在停止',CANCELLED:'已停止'};
 const syncLabels={ready:'当前版已同步',pending:'尚未同步',outdated:'当前版待同步',syncing:'正在同步',draft:'先发布再同步',failed:'同步失败',paused:'同步已暂停',stopping:'正在停止',removed:'已从 RAGFlow 移除',removal_failed:'移除未完成 · 请重试',removing:'正在移除 / 待重试'};
 const busyTask=()=> (data?.tasks||[]).some(t=>activeStates.includes(t.state));
 const taskLabel=t=>t.result?.action==='remove'?({DONE:'移除完成',FAILED:'移除未完成',INTERRUPTED:'移除中断',RUNNING:'正在移除',QUEUED:'等待移除'}[t.state]||taskLabels[t.state]):(taskLabels[t.state]||t.state);
 async function call(action,fields={}){
  token=(await (await fetch('/api/knowledge/state',{cache:'no-store'})).json()).token;
  const r=await fetch('/api/ragflow',{method:'POST',headers:{'Content-Type':'application/json','X-Knowledge-Token':token},body:JSON.stringify({action,fields,role:role()})});
  const d=await r.json();if(!r.ok||d.error)throw Error(d.error||'操作失败');return d;
 }
 function message(s,error=false){$('rf-message').textContent=s;$('rf-message').className=error?'rf-error':'';}
 function filtered(){
  const text=$('rf-search').value.trim().toLocaleLowerCase(),filter=$('rf-filter').value;
  return (data?.documents||[]).filter(d=>(!text||d.title.toLocaleLowerCase().includes(text))&&(filter==='all'||filter==='pending'&&d.published&&!d.synced||filter==='ready'&&d.synced||filter==='drafts'&&d.draft));
 }
 function canSelect(d){return role()==='reviewer'&&d.published&&!['syncing','paused','stopping','removing','removal_failed'].includes(d.sync_state);}
 function selectionState(){
  $('rf-selection').textContent='已勾选 '+selected.size+' 份';
  const busy=(data?.tasks||[]).some(t=>activeStates.includes(t.state));
  for(const id of ['rf-sync','rf-native'])$(id).disabled=!selected.size||role()!=='reviewer'||busy;
  for(const id of ['rf-select-all','rf-select-pending','rf-select-none'])$(id).disabled=role()!=='reviewer';
 }
 function renderCatalog(){
  const docs=filtered();
  $('rf-docs').innerHTML=docs.length?`<table class="rf-status-table"><thead><tr><th><span class="subtle">勾选</span></th><th>资料名称</th><th>发布版本</th><th>RAGFlow 文字索引</th><th>RAGFlow 图片索引</th><th>图谱</th><th>待发布草稿</th><th>查看</th></tr></thead><tbody>${docs.map(d=>`<tr><td><input type="checkbox" data-rf-doc value="${esc(d.id)}" aria-label="同步 ${esc(d.title)}" ${selected.has(d.id)?'checked':''} ${canSelect(d)?'':'disabled'}></td><td><strong>${esc(d.title)}</strong>${d.category==='feedback'?'<small>补充反馈</small>':''}</td><td>${d.published?esc(d.version):'<span class="subtle">尚未发布</span>'}</td><td><span class="rf-badge rf-${esc(d.sync_state)}">${esc(syncLabels[d.sync_state]||'待核对')}</span>${d.sync_state==='outdated'?'<small>旧版同步记录保留</small>':''}</td><td><span class="rf-badge">${d.image_index?.total?(d.image_index.removed?'已退出图片查询':d.image_index.ready+'/'+d.image_index.total+' 张已同步'):'无已提取图片'}</span></td><td><span class="rf-badge rf-${esc(d.graph.code)}">${esc(d.graph.label)}</span></td><td>${d.draft?`<button class="text-button" type="button" data-catalog-draft="${esc(d.draft.id)}">${esc(d.draft.version)} · 待确认</button><small>未参与检索${d.draft.graph_state==='FAILED'?' · 图谱准备失败':d.draft.issues?' · 有待核对项':''}</small>`:'<span class="subtle">无</span>'}</td><td>${d.published?`<button class="text-button" type="button" data-catalog-document="${esc(d.id)}">内容与原文</button>${role()==='reviewer'&&d.can_remove?`<button class="text-button rf-remove-link" type="button" data-catalog-remove="${esc(d.id)}" ${busyTask()?'disabled':''}>从 RAGFlow 移除</button>`:''}`:''}</td></tr>`).join('')}</tbody></table>`:'<p class="subtle rf-catalog-empty">没有符合条件的资料。</p>';
  selectionState();
 }
 async function refresh(){
  const requestRole=role(),sequence=++loadSequence;
  const r=await fetch('/api/ragflow?role='+encodeURIComponent(requestRole),{cache:'no-store'}),d=await r.json();
  if(sequence!==loadSequence||requestRole!==role())return;
  if(!r.ok||d.error)throw Error(d.error||'无法读取资料状态');
  data=d;if(watchedRemoval&&d.tasks.some(t=>t.id===watchedRemoval&&['DONE','FAILED','INTERRUPTED'].includes(t.state))){watchedRemoval=null;window.dispatchEvent(new CustomEvent('knowledge-remote-cleanup-finished'));}const c=d.connection,summary=d.summary;
  $('rf-status').textContent=c.configured?'连接已保存':'请先配置连接';
  $('rf-summary').innerHTML=`<div><b>${summary.published}</b><span>已发布资料</span></div><div><b>${summary.synced}<small> / ${summary.published}</small></b><span>当前版文字索引已同步</span></div><div><b>${summary.drafts}</b><span>待发布草稿</span></div>`;
  $('rf-key-state').textContent=(c.has_key?'RAGFlow 密钥已保存，留空保留。':'尚未保存 RAGFlow 密钥。')+(c.answer_backend==='qwen'?(d.has_qwen_key?' 千问密钥已保存。':' 请配置千问密钥。'):' 使用 RAGFlow 账户的聊天模型。');
  if(first){
   if(c.base_url)$('rf-url').value=c.base_url;$('rf-version').value=c.api_profile||'1.0';$('rf-embedding').value=c.embedding_model||'';$('rf-rerank').value=c.rerank_id||'';$('rf-chat-model').value=c.chat_model||'';$('rf-answer-backend').value=c.answer_backend||'ragflow';$('rf-allow-qwen').checked=d.api_allowed;
   if(!c.configured)$('rf-settings').open=true;
  }
  const allowed=new Set(d.documents.filter(canSelect).map(x=>x.id));selected=new Set([...selected].filter(id=>allowed.has(id)));renderCatalog();
  $('rf-tasks').innerHTML=d.tasks.filter(t=>t.id.startsWith('RF-')).slice(0,5).map(t=>`<p><b>${esc(taskLabel(t))} · ${t.progress}%</b><br>${esc(t.message)}</p>`).join('')||'<p class="subtle">暂无同步任务。</p>';
  const current=d.tasks.find(t=>t.id.startsWith('RF-')&&activeStates.includes(t.state)),latest=d.tasks.find(t=>t.id.startsWith('RF-'));
  const shown=current||(latest&&(['CANCELLED','INTERRUPTED','FAILED'].includes(latest.state)||latest.result?.action==='remove'&&latest.state==='DONE')?latest:null);
  $('rf-live-task').hidden=!shown;
  if(shown){
   const available=role()==='reviewer'&&(d.controllable_sync_tasks||[]).includes(shown.id),stopping=shown.state==='CANCELLING',paused=['PAUSED','PAUSING'].includes(shown.state);
   $('rf-live-task').innerHTML=`<div class="rf-live-heading"><b>${esc(taskLabel(shown))}</b><span>${shown.progress}%</span></div><progress max="100" value="${shown.progress}" aria-label="同步总进度"></progress><p>${esc(shown.message)}</p>${current&&shown.result?.action==='remove'?'<p class="subtle">正在逐项清理相关索引中的对应条目；本地原文、历史与图谱保留。</p>':current?`<div class="rf-actions"><button type="button" data-sync-control="${paused?'resume':'pause'}" data-task="${esc(shown.id)}" ${!available||stopping?'disabled':''}>${paused?'继续同步':'暂停同步'}</button><button type="button" class="rf-stop-button" data-sync-control="stop" data-task="${esc(shown.id)}" ${!available||stopping?'disabled':''}>停止同步</button></div><p class="subtle">暂停或停止会等待当前请求结束；已完成的片段保留。暂停后可继续，停止后再次勾选资料同步也会复用已有片段。</p>`:`<p class="subtle">${shown.result?.action==='remove'?(shown.state==='DONE'?'已移除对应远程条目。若需恢复，重新勾选该资料同步即可。':'移除未完成时，可在该资料行重试清理；本地原文、历史和图谱保留。'):'再次勾选原来的资料同步即可继续，已有片段会复用，无需删除知识库。'}</p>`}${shown.result?.action==='native_parse'?'<p class="subtle">此处控制本应用的提交；已经提交给 RAGFlow 的原生解析任务，需要在其后台停止。</p>':''}`;
  }
  const busy=d.tasks.some(t=>activeStates.includes(t.state));
  if(busy&&!poll)poll=setInterval(()=>refresh().catch(e=>message(e.message,true)),3000);if(!busy&&poll){clearInterval(poll);poll=null;}
  first=false;
 }
 async function run(fn){try{await fn();}catch(e){message(e.message,true);}}
 function closeRemoval(){removePreview=null;$('rf-remove-panel').hidden=true;$('rf-remove-consent').checked=false;$('rf-remove-confirm').disabled=true;}
 async function previewRemoval(identifier,draft=false){
  closeRemoval();message('正在核对这份资料的 RAGFlow 对应条目…');
  const p=await call(draft?'preview_remove_draft':'preview_remove',draft?{draft_id:identifier}:{document_id:identifier});if(role()!=='reviewer')return;
  removePreview=p;$('rf-remove-panel').hidden=false;
  $('rf-remove-preview').innerHTML=`<p><strong>${esc(p.title)}</strong> · ${draft?'未发布草稿':'当前发布'} ${esc(p.version)}</p><p>${draft?'只清理这份从未发布资料的同步残留，不删除其他已发布资料。':'将清理这份资料已登记的同步版本，以及未完成同步留下的条目。'}</p><ul>${p.groups.map(g=>`<li>${esc(g.label)}：移除 ${g.delete} 项${g.keep_shared?'；与其他资料共用的 '+g.keep_shared+' 项保留':''}</li>`).join('')}</ul><p class="subtle">${draft?'清理后草稿保持原状态，知识库分类和其他资料保留。此操作不会发布或恢复草稿。':'移除后，展示页改为“已从 RAGFlow 移除”，这份资料退出 RAGFlow 文字检索。需要恢复时重新同步即可。本地原文件、修订记录、图谱与图片通道保留；如需所有通道均停用，请到“验证与讲解”撤销查询资格。'}</p>`;
  message('请核对下方移除范围，确认后才执行。');$('rf-remove-panel').scrollIntoView({block:'nearest',behavior:'smooth'});
 }
 window.addEventListener('knowledge-cleanup-draft',e=>run(()=>previewRemoval(e.detail.id,true)));
 $('rf-remove-cancel').addEventListener('click',()=>{closeRemoval();message('已取消移除，资料保持原状。');});
 $('rf-remove-consent').addEventListener('change',()=>{$('rf-remove-confirm').disabled=!removePreview||!$('rf-remove-consent').checked;});
 $('rf-remove-confirm').addEventListener('click',()=>run(async()=>{
  if(!removePreview||!$('rf-remove-consent').checked)throw Error('请先核对并勾选移除确认');
  $('rf-remove-confirm').disabled=true;
  try{const submitted=await call(removePreview.draft_id?'remove_draft':'remove',{document_id:removePreview.document_id,draft_id:removePreview.draft_id,binding:removePreview.binding,confirm_remove:true});watchedRemoval=submitted.task_id;}
  catch(e){$('rf-remove-confirm').disabled=false;throw e;}
  closeRemoval();message('移除任务已提交；完成后会自动更新资料状态。本地原文、历史与图谱保留。');
  $('rf-query-coverage').hidden=true;window.dispatchEvent(new CustomEvent('ragflow-scope-changed'));await refresh();
 }));
 $('rf-live-task').addEventListener('click',e=>{
  const b=e.target.closest('[data-sync-control]');if(!b)return;
  run(async()=>{b.disabled=true;await call(b.dataset.syncControl+'_sync',{task_id:b.dataset.task});message(b.dataset.syncControl==='stop'?'停止请求已收到；正在保存当前请求的结果。':b.dataset.syncControl==='pause'?'暂停请求已收到；当前请求结束后暂停。':'已继续同步。');await refresh();});
 });
 $('rf-filter').addEventListener('change',renderCatalog);$('rf-search').addEventListener('input',renderCatalog);
 $('rf-docs').addEventListener('change',e=>{if(!e.target.matches('[data-rf-doc]'))return;e.target.checked?selected.add(e.target.value):selected.delete(e.target.value);selectionState();});
 $('rf-docs').addEventListener('click',e=>{
  const b=e.target.closest('button');if(!b)return;
  if(b.dataset.catalogRemove)run(()=>previewRemoval(b.dataset.catalogRemove));
  if(b.dataset.catalogDocument)window.dispatchEvent(new CustomEvent('knowledge-open-document',{detail:{id:b.dataset.catalogDocument}}));
  if(b.dataset.catalogDraft)window.dispatchEvent(new CustomEvent('knowledge-open-draft',{detail:{id:b.dataset.catalogDraft}}));
 });
 $('rf-form').addEventListener('submit',e=>{e.preventDefault();run(async()=>{
  await call('configure',{base_url:$('rf-url').value,api_key:$('rf-key').value,api_profile:$('rf-version').value,embedding_model:$('rf-embedding').value,rerank_id:$('rf-rerank').value,chat_model:$('rf-chat-model').value,answer_backend:$('rf-answer-backend').value,dashscope_api_key:$('rf-qwen').value,allow_qwen:$('rf-allow-qwen').checked});
  $('rf-key').value='';$('rf-qwen').value='';$('rf-query-coverage').hidden=true;message('设置已保存。可以测试连接或直接检索已同步资料。');await refresh();$('full-refresh').click();
 });});
 $('rf-test').addEventListener('click',()=>run(async()=>{message('正在检测 RAGFlow 连接…');const d=await call('test');message('连接检测通过。'+d.notice);}));
 $('rf-local').addEventListener('click',()=>{$('rf-url').value='http://127.0.0.1:8780';$('rf-key').value='';message('已填入本机地址；只有切换服务时才需要填写对应的新密钥。');});
 for(const [id,mode] of [['rf-select-all','all'],['rf-select-pending','pending'],['rf-select-none','none']])$(id).addEventListener('click',()=>{
  if(mode==='none')selected.clear();else for(const d of filtered())if(canSelect(d)&&(mode==='all'||!d.synced))selected.add(d.id);renderCatalog();
 });
 $('rf-refresh').addEventListener('click',()=>run(async()=>{await refresh();$('full-refresh').click();}));
 $('full-role').addEventListener('change',()=>{selected.clear();closeRemoval();run(refresh);});
 for(const [id,action] of [['rf-sync','sync'],['rf-native','native_parse']])$(id).addEventListener('click',()=>run(async()=>{
  const ids=[...selected];if(!ids.length)throw Error('请先勾选已发布资料');if(!$('rf-upload-consent').checked)throw Error('请先勾选发送资料的确认项');
  await call(action,{document_ids:ids,confirm_remote_upload:true});selected.clear();$('rf-upload-consent').checked=false;message('同步任务已提交，完成后状态表会自动更新。');await refresh();
 }));
 window.addEventListener('knowledge-state',e=>{
  const d=e.detail;if(queryFingerprint&&(d.fingerprint!==queryFingerprint||d.role!==queryRole))$('rf-query-coverage').hidden=true;const key=JSON.stringify([d.role,d.fingerprint,d.drafts?.map(x=>[x.id,x.state]),d.tasks?.map(x=>[x.id,x.state])]);
  if(key===lastState)return;lastState=key;clearTimeout(refreshTimer);refreshTimer=setTimeout(()=>run(refresh),150);
 });
 function names(items){return items.length?`<ul>${items.map(x=>`<li>${esc(x.title)}${x.version?' · '+esc(x.version):''}</li>`).join('')}</ul>`:'<p class="subtle">无</p>';}
 window.addEventListener('knowledge-query',e=>{
  const r=e.detail;if(!r)return;queryFingerprint=r.fingerprint;queryRole=r.options.role;const remote=r.ragflow,byId=new Map((data?.documents||[]).map(x=>[x.id,x]));
  const queried=remote?.queried_documents||[],pending=remote?.pending_document_details||(remote?.pending_documents||[]).map(id=>byId.get(id)||{title:id});
  const graphHits=[...new Set((r.evidence||[]).filter(x=>(x.origins||[]).some(o=>/图谱|GraphRAG/.test(o))).map(x=>x.document_id))].map(id=>byId.get(id)||{title:id});
  const imageHits=[...new Set((r.evidence||[]).filter(x=>(x.origins||[]).some(o=>/CLIP/.test(o))).map(x=>x.document_id))].map(id=>byId.get(id)||{title:id});
  const excluded=(r.scope.excluded||[]);
  $('rf-query-coverage').hidden=false;
  $('rf-query-coverage').innerHTML=`<h3>本次查了哪些资料</h3><p>${remote?`RAGFlow 查询范围 <b>${queried.length}</b> 份 · 当前版未同步 <b>${pending.length}</b> 份`:'本次使用本地对照通道，未请求 RAGFlow。'}${graphHits.length?' · 图谱提供证据 '+graphHits.length+' 份':''}${imageHits.length?' · CLIP 提供证据 '+imageHits.length+' 份':''}</p><details><summary>查看资料名称与跳过原因</summary>${remote?'<h4>RAGFlow 已查询的当前版本</h4>'+names(queried)+'<h4>RAGFlow 跳过：当前版本未同步</h4>'+names(pending):''}${graphHits.length?'<h4>本地图谱实际提供证据</h4>'+names(graphHits):''}${imageHits.length?'<h4>本地 CLIP 实际提供证据</h4>'+names(imageHits):''}${excluded.length?'<h4>被本次范围或适用条件排除</h4><ul>'+excluded.map(x=>`<li>${esc(x.title)}：${esc(x.reason)}</li>`).join('')+'</ul>':''}<p class="subtle">查询范围不等于全部命中。未同步仅表示跳过 RAGFlow 文字通道；图谱与图片通道的实际贡献在上方单独列出。</p></details>`;
 });
 run(refresh);
})();
