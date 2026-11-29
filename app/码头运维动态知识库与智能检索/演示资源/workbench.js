(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const safe = value => String(value ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
  const kinds={text:'正文',caption:'图注',table:'表格',image:'图片'};
  let state=null, draft=null, token=null, busy=false;
  function error(message) { $('rag-error').hidden=!message; $('rag-error').textContent=message || ''; }
  function controls() {
    document.querySelectorAll('#workbench button,#workbench select,#workbench input,#workbench textarea').forEach(c=>{c.disabled=busy || !token;});
    $('rag-refresh').disabled=busy;
    $('rag-refresh').textContent=token?'刷新对象与版本':'重新连接知识库';
    $('edit-publish').disabled=busy || !draft || draft.state!=='DRAFT' || !$('edit-review').checked;
    $('rag-to-feedback').disabled=busy || !state?.last_query;
    $('edit-node').disabled=busy || !token || $('edit-kind').value==='pdf';
    $('edit-submit').textContent=busy?'正在处理索引或模型请求…':'生成待确认版本';
  }
  function selectedNode() { return state?.nodes.find(n=>n.id===$('edit-node').value); }
  function nodeOptions() {
    if (!state) return;
    const kind=$('edit-kind').value;
    const nodes=state.nodes.filter(n=>kind==='text'?['text','caption'].includes(n.kind):n.kind===kind);
    $('edit-node').innerHTML=nodes.map(n=>`<option value="${safe(n.id)}">第 ${n.page} 页 · ${kinds[n.kind]} · ${safe(n.text.slice(0,55) || n.id)}</option>`).join('');
    if (kind==='text' && nodes.some(n=>n.id==='p131-text-y296-x72')) $('edit-node').value='p131-text-y296-x72';
    fillNode();
  }
  function fillNode() {
    const kind=$('edit-kind').value,n=selectedNode();
    $('edit-text-wrap').hidden=kind!=='text';
    $('edit-table-wrap').hidden=kind!=='table';
    $('edit-image-wrap').hidden=kind!=='image';
    $('edit-pdf-wrap').hidden=kind!=='pdf';
    $('edit-node-wrap').hidden=kind==='pdf';
    $('edit-original').hidden=!n;
    if (n) {
      $('edit-original-link').href=n.source_url;
      $('edit-original-caption').textContent=`${n.id} · 第 ${n.page} 页 · ${n.source_type==='user_revision'?'用户修订':'当前原始资料对象'}`;
      $('edit-text').value=n.text;
      $('edit-caption').value=n.text;
      $('edit-original-image').hidden=!n.image_url;
      if(n.image_url) $('edit-original-image').src=n.image_url;
      if(kind==='table') drawTable(n.cells || n.text.split('\n').map(row=>row.split('|')));
    }
    controls();
  }
  function drawTable(cells) {
    $('edit-cells').innerHTML=cells.map(row=>`<tr>${row.map(v=>`<td><input value="${safe(v)}" aria-label="表格单元格"></td>`).join('')}</tr>`).join('');
  }
  function cells() { return [...$('edit-cells').rows].map(row=>[...row.cells].map(c=>c.querySelector('input').value)); }
  async function base64File(input,max) {
    const file=input.files[0];
    if(!file) throw Error('请先选择上传文件。');
    if(file.size>max) throw Error('文件超过此入口的大小限制。');
    return await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(Error('文件读取失败'));reader.readAsDataURL(file);});
  }
  function renderAnswer(query,justGenerated=false) {
    if(!query) return;
    $('rag-answer').innerHTML=`<span class="tag">${safe(query.version)} · ${safe(query.model)} · ${query.cache_hit?'复用真实模型回答缓存':justGenerated?'本次真实模型调用':'已保存的真实模型回答'}</span><p class="rag-answer-text">${safe(query.answer)}</p><p class="subtle">请求 ID：${safe(query.request_id)}</p><div class="resource-links">${query.citations.map(c=>`<a href="${safe(c.url)}" target="_blank" rel="noopener">${safe(c.id)} 引用原文</a>`).join('')}</div><details><summary>查看实际检索证据与反馈加权</summary>${query.evidence.map(e=>`<div class="rag-evidence"><b>${safe(e.id)} · ${safe(e.source_type)}${e.document_revision?' · 修订 '+e.document_revision:''}</b><small>${safe(e.node_id)}${e.feedback_applied?' · 适用反馈已加权':''}</small><p>${safe(e.text)}</p><a href="${safe(e.url)}" target="_blank" rel="noopener">打开来源</a></div>`).join('')}</details>`;
    $('rag-query-status').textContent=query.version===state.active.version?'回答来自当前有效版本。':'这份回答来自旧版本；资料已更新，请重新查询。';
  }
  function renderDraft(value) {
    draft=value;
    $('edit-draft').hidden=!draft;
    if(!draft) {controls();return;}
    $('edit-draft-name').textContent=`${draft.version} · ${draft.state==='PUBLISHED'?'已发布':draft.state==='FAILED'?'索引失败，可重试':'待确认'} · 基线 ${draft.base_version}`;
    $('edit-reuse').textContent=`文本向量：复用 ${draft.reuse.text_reused}、新增 ${draft.reuse.text_new}；图片向量：复用 ${draft.reuse.image_reused}、新增 ${draft.reuse.image_new}。`;
    $('edit-draft-link').href=draft.urls.html;
    $('edit-diff').innerHTML=draft.diffs.map(d=>`<details open><summary>${safe(d.node_id)} · ${safe(d.change)}</summary><div class="edit-diff-pair"><div><b>修改前</b>${d.before_image?`<img src="${safe(d.before_image)}" alt="修改前图片">`:''}<pre>${safe(d.before || '无原对象')}</pre></div><div><b>修改后</b>${d.after_image?`<img src="${safe(d.after_image)}" alt="修改后图片">`:''}<pre>${safe(d.after || '对象已移除')}</pre></div></div></details>`).join('');
    $('edit-review').checked=draft.state==='PUBLISHED';
    $('edit-retry').hidden=draft.state!=='FAILED';
    controls();
  }
  async function refresh(preserve=true) {
    const response=await fetch('/api/knowledge/rag',{cache:'no-store'});
    const value=await response.json();
    if(!response.ok) throw Error(value.error || '读取 RAG 状态失败');
    state=value;
    $('rag-active').textContent=`当前有效版本 ${state.active.version} · 文本向量 ${state.text_vectors} · 图片向量 ${state.image_vectors}`;
    $('rag-database').textContent=`查询、反馈和编辑共用：${state.database}`;
    $('rag-api-mode').textContent=state.api_allowed?'模型调用已启用：索引更新和问答使用原模型链路。':'模型调用未启用；新向量/回答未命中缓存时会明确报错。请用默认 CMD 入口启动。';
    if(!preserve) {
      nodeOptions();$('rag-question').value=state.default_question;
      const latest=state.drafts.find(d=>d.kind!=='feedback');if(latest)renderDraft(latest);
    } else {
      const n=selectedNode();if(n){
        $('edit-original-link').href=n.source_url;
        $('edit-original-caption').textContent=`${n.id} · 第 ${n.page} 页 · ${n.source_type==='user_revision'?'用户修订':'当前原始资料对象'}`;
        $('edit-original-image').hidden=!n.image_url;if(n.image_url)$('edit-original-image').src=n.image_url;
        const option=[...$('edit-node').options].find(o=>o.value===n.id);if(option)option.textContent=`第 ${n.page} 页 · ${kinds[n.kind]} · ${n.text.slice(0,55)||n.id}`;
      }
    }
    $('rag-history').innerHTML=state.drafts.map(d=>`<tr><td>${safe(d.kind)}</td><td>${safe(d.base_version)} → ${safe(d.version)}</td><td>${safe(d.state)}</td><td>${d.reuse.text_new} / ${d.reuse.image_new}</td></tr>`).join('');
    if(state.last_query)renderAnswer(state.last_query);
    controls();
  }
  async function run(action,payload={}) {
    if(busy||!token)return;
    busy=true;error('');controls();
    $('rag-progress').textContent='处理中：新版本确认前，原版本继续可查。模型请求可能需要数十秒。';
    try {
      const hello=await fetch('/api/knowledge/state',{cache:'no-store'}).then(r=>r.json());token=hello.token;
      const response=await fetch('/api/knowledge/rag',{method:'POST',headers:{'Content-Type':'application/json','X-Knowledge-Token':token},body:JSON.stringify({action,...payload})});
      const result=await response.json();
      if(!response.ok)throw Error(result.error||'操作失败');
      await refresh(true);
      if(result.draft)renderDraft(result.draft);
      if(result.query){state.last_query=result.query;renderAnswer(result.query,true);}
      if(action==='publish') window.dispatchEvent(new CustomEvent('rag-updated',{detail:{source:'editor'}}));
      $('rag-progress').textContent=action==='stage'?'索引准备完成。请检查差异并确认发布。':action==='publish'?'新版本已发布，可使用同一问题重新查询。':'操作已完成。';
    } catch(e) {error(e.message);$('rag-progress').textContent='本次操作未完成，当前有效版本保持不变；请查看错误并刷新草稿列表。';await refresh(true).catch(()=>{}); const failed=state?.drafts.find(d=>d.state==='FAILED' && d.kind!=='feedback'); if(failed)renderDraft(failed);}
    finally{busy=false;controls();}
  }
  $('edit-kind').addEventListener('change',nodeOptions);
  $('edit-node').addEventListener('change',fillNode);
  $('edit-add-row').addEventListener('click',()=>{const value=cells();value.push(Array(value[0]?.length||2).fill(''));drawTable(value);});
  $('edit-add-column').addEventListener('click',()=>drawTable(cells().map(row=>[...row,''])));
  $('edit-review').addEventListener('change',controls);
  $('edit-publish').addEventListener('click',()=>run('publish',{draft_id:draft.id,binding:draft.binding,reviewed:$('edit-review').checked}));
  $('edit-retry').addEventListener('click',()=>run('retry',{draft_id:draft.id}));
  $('rag-query').addEventListener('click',()=>run('query',{question:$('rag-question').value}));
  $('rag-refresh').addEventListener('click',()=>token?refresh(false).then(()=>{error('');$('rag-connection-help').hidden=true;}).catch(e=>connectionFailed(e)):connect());
  $('rag-to-feedback').addEventListener('click',()=>{window.dispatchEvent(new CustomEvent('rag-feedback-question',{detail:state.last_query}));document.getElementById('feedback').scrollIntoView({behavior:'smooth'});});
  $('edit-form').addEventListener('submit',async event=>{
    event.preventDefault();
    const kind=$('edit-kind').value;
    const fields={base_version:state.active.version,node_id:$('edit-node').value};
    try {
      if(kind==='text')fields.text=$('edit-text').value;
      if(kind==='table')fields.cells=cells();
      if(kind==='image'){fields.data_base64=await base64File($('edit-image'),10*1024*1024);fields.caption=$('edit-caption').value;}
      if(kind==='pdf'){fields.data_base64=await base64File($('edit-pdf'),12*1024*1024);fields.filename=$('edit-pdf').files[0].name;}
      await run('stage',{kind,fields});
    }catch(e){error(e.message);}
  });
  window.addEventListener('rag-updated',event=>{if(event.detail?.source!=='editor')refresh(true).catch(e=>error(e.message));});
  function connectionFailed(e) {
    token=null;
    $('rag-active').textContent='原知识库连接未完成';
    $('rag-connection-help').hidden=false;
    error(e instanceof TypeError || e.name==='TimeoutError' || e.name==='AbortError'?'暂时无法连接本机知识库服务。请先启动“启动知识库展示.cmd”，再点击“重新连接知识库”。':e.message);
    controls();
  }
  async function connect() {
    error('');
    if(location.protocol==='file:') {
      token=null;
      $('rag-active').textContent='当前为本地 HTML 预览，尚未连接知识库服务';
      $('rag-connection-help').hidden=false;
      error('你直接打开了 index.html。资料编辑与实时查询需要通过下方的本机服务入口打开。');
      controls();return;
    }
    busy=true;controls();
    $('rag-active').textContent='正在连接原知识库';
    try {
      const response=await fetch('/api/knowledge/state',{cache:'no-store',signal:AbortSignal.timeout(10000)});
      if(!response.ok)throw Error('当前地址未提供知识库接口，请通过下方本机服务入口打开。');
      const hello=await response.json();
      if(!hello.capabilities?.includes('document-edit-v1'))throw Error('当前服务版本较旧，请关闭旧知识库终端后重新启动“启动知识库展示.cmd”。');
      token=hello.token;await refresh(!state?false:true);
      $('rag-connection-help').hidden=true;
    }catch(e){connectionFailed(e);}finally{busy=false;controls();}
  }
  connect();
})();
