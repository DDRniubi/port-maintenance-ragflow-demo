(function(){
  'use strict';
  const $=id=>document.getElementById(id);
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const device={wire_rope:'钢丝绳',crane:'起重机',lifting:'通用起重设备',unspecified:'未登记'};
  let token=null,catalog=null,busy=false,last=null,lastFields=null;
  function error(e){$('hier-error').hidden=!e;$('hier-error').textContent=e instanceof TypeError?'无法连接本机服务，请先启动“启动知识库展示.cmd”。':(e?.message||e||'');}
  function controls(){
    document.querySelectorAll('#hierarchy button,#hierarchy select,#hierarchy textarea,#hierarchy input').forEach(e=>e.disabled=busy||!token);
    $('hier-connect').disabled=busy;
    $('hier-answer-button').disabled=busy||!token||!last||!last.evidence.length||!$('hier-api-consent').checked;
    $('hier-search').textContent=busy?'正在执行本次操作…':'运行本地分层检索';
  }
  function table(headers,rows){return `<div class="table-scroll"><table><thead><tr>${headers.map(h=>`<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(v=>`<td>${v}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;}
  function invalidate(){if(last)$('hier-summary').innerHTML='<p><b>条件或资料已改变，请重新运行检索。</b></p><p class="subtle">下方暂时保留上一次检索结果。</p>';last=null;lastFields=null;$('hier-api-consent').checked=false;$('hier-answer-result').textContent='';controls();}
  function example(){
    const s=catalog.scenarios[Number($('hier-example').value)];if(!s)return;
    $('hier-question').value=s.question;$('hier-device').value=s.device||'all';$('hier-category').value='all';$('hier-jurisdiction').value=s.jurisdiction||'all';$('hier-edition').value='all';
    document.querySelectorAll('[data-hier-document]').forEach(c=>c.checked=!s.document_ids||s.document_ids.includes(c.value));invalidate();
  }
  function renderReport(report){
    if(!report){$('hier-evaluation').textContent='尚无开发评测记录。';return;}
    $('hier-evaluation').innerHTML=`<p><b>${report.passed} / ${report.total} 项开发检索检查通过</b> · 新增云端模型调用 ${report.model_api_calls} 次</p><p class="subtle">${report.fingerprint===catalog.fingerprint?'评测对应当前资料集合':'历史开发评测；当前资料可能已更新'} · ${esc(new Date(report.created_at).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}))}</p>`+table(['问题','检查'],report.cases.map(c=>[esc(c.label),`<span class="${c.passed?'hier-pass':'hier-fail'}">${c.passed?'通过':'未通过'}</span>`]));
  }
  async function connect(preserve=false){
    if(location.protocol==='file:'){$('hier-status').textContent='当前为本地 HTML 预览';$('hier-file-help').hidden=false;controls();return;}
    busy=true;controls();error('');
    try{
      const hello=await fetch('/api/knowledge/state',{cache:'no-store'}).then(r=>r.json());
      if(!hello.capabilities?.includes('hierarchical-retrieval-v1'))throw Error('请关闭旧知识库服务，再双击“启动知识库展示.cmd”加载本次更新。');
      token=hello.token;
      const response=await fetch('/api/knowledge/hierarchy',{cache:'no-store'});const data=await response.json();if(!response.ok)throw Error(data.error||'目录读取失败');
      const selected=preserve?[...document.querySelectorAll('[data-hier-document]:checked')].map(c=>c.value):null;
      catalog=data;const ordinary=catalog.documents.filter(d=>d.category!=='feedback');
      $('hier-status').textContent=`${ordinary.length} 份资料 · ${catalog.documents.filter(d=>d.category==='feedback').length} 份反馈 · 当前原 RAG 版本 ${catalog.active.version}`;
      $('hier-documents').innerHTML=ordinary.map(d=>`<label><input type="checkbox" data-hier-document value="${esc(d.id)}" ${!selected||selected.includes(d.id)?'checked':''}><span>${esc(d.title)}<small>${esc(device[d.device]||d.device)} · ${esc(d.edition)} · ${d.objects} 个对象 · ${esc(d.publisher)}</small><a href="${esc(d.source_url)}" target="_blank" rel="noopener">打开登记来源</a><small>SHA-256 ${esc(d.sha256.slice(0,16))}…</small></span></label>`).join('');
      const edition=$('hier-edition').value;
      $('hier-edition').innerHTML='<option value="all">全部当前登记版本</option>'+[...new Set(ordinary.map(d=>d.edition))].map(v=>`<option value="${esc(v)}">${esc(v)}</option>`).join('');
      if(preserve&&[...$('hier-edition').options].some(o=>o.value===edition))$('hier-edition').value=edition;
      if(!preserve){$('hier-example').innerHTML=catalog.scenarios.map((s,i)=>`<option value="${i}">${esc(s.label)}</option>`).join('');example();}
      renderReport(catalog.evaluation);$('hier-file-help').hidden=true;
    }catch(e){token=null;error(e);$('hier-status').textContent='分层检索尚未连接';$('hier-file-help').hidden=false;}
    finally{busy=false;controls();}
  }
  function fields(){
    const ids=[...document.querySelectorAll('[data-hier-document]:checked')].map(c=>c.value);
    if(!ids.length)throw Error('请至少选择一份参与检索的资料。');
    return {question:$('hier-question').value,device:$('hier-device').value,category:$('hier-category').value,jurisdiction:$('hier-jurisdiction').value,edition:$('hier-edition').value,document_ids:ids,
      threshold:Number($('hier-threshold').value),lambda_document:Number($('hier-lambda-doc').value),lambda_content:Number($('hier-lambda-content').value),kd:Number($('hier-kd').value),kf:Number($('hier-kf').value),global_limit:Number($('hier-global').value)};
  }
  function render(r){
    last=r;$('hier-api-consent').checked=false;$('hier-answer-result').textContent='';
    $('hier-summary').innerHTML=`<p><b>${r.evidence.length?'已找到可核对证据':'当前范围内没有足够证据'}</b> · 本地耗时 ${r.elapsed_ms} ms</p><p class="subtle">${esc(r.mode)}</p><p>${esc(r.source_notice)}</p>${r.missing_identifiers.length?`<p class="error">未找到明确编号：${r.missing_identifiers.map(esc).join('、')}，本次未提供替代证据。</p>`:''}`;
    const chosen=r.document_ranking.filter(d=>d.selected);
    const stages=[['范围限定',`${r.scope.documents} 份文档 / ${r.scope.objects} 个对象`],['文档筛选',`${chosen.length} 份，其中反馈保留 ${chosen.filter(d=>d.reserved).length} 份`],['限定文档内容召回',`${r.local_ids.length} 个候选`],['范围内补充召回',`${r.global_ids.length} 个候选`],['合并去重与重排',`${r.candidates.length} 个候选 / ${r.evidence.length} 项证据`],['结构回查',`补齐 ${r.evidence.reduce((n,e)=>n+e.context.length,0)} 个上下文对象`]];
    $('hier-stages').innerHTML='<ol class="hier-stages">'+stages.map(([a,b])=>`<li><span>${a}</span><b>${b}</b></li>`).join('')+'</ol>';
    $('hier-trace').hidden=false;
    $('hier-trace-content').innerHTML=`<div class="hier-stage-detail"><h4>文档级筛选</h4>${table(['资料','相关性 r','加权后','选择'],r.document_ranking.map(d=>[esc(d.title),d.relevance.toFixed(3),d.final_score.toFixed(3),d.selected?(d.reserved?'反馈保留':'进入候选'):'未选择']))}<h4>范围过滤</h4>${r.scope.excluded.length?table(['资料','排除原因'],r.scope.excluded.map(d=>[esc(d.title),esc(d.reason)])):'<p>没有被范围条件排除的资料。</p>'}<h4>反馈适用性</h4>${r.feedback_checks.length?table(['反馈','判断'],r.feedback_checks.map(d=>[esc(d.document_id),esc(d.reason)])):'<p>当前范围内无反馈。</p>'}<h4>内容级候选</h4>${table(['对象','召回通道','r','最终分数'],r.candidates.map(e=>[esc(e.id),e.origins.map(esc).join('、'),e.relevance.toFixed(3),e.final_score.toFixed(3)]))}<details><summary>查看关键词扩展与预算</summary><p>${r.query_terms.map(esc).join(' · ')}</p><p>${esc(r.context_budget.note)}：${r.context_budget.used} / ${r.context_budget.limit}</p></details></div>`;
    $('hier-evidence').innerHTML=r.evidence.map(e=>`<article class="panel hier-hit"><span class="tag">${esc(e.evidence_id)} · ${esc(e.source_type==='user_feedback'?'补充反馈':e.source_type==='user_revision'?'用户修订':'原文资料')}</span><h3>${esc(e.title)}</h3><p class="hier-meta">${esc(e.id)} · 第 ${e.page} 页 · ${esc(e.version)} · ${esc(e.jurisdiction)} 来源</p><p class="hier-meta">r=${e.relevance.toFixed(3)}，最终分数=${e.final_score.toFixed(3)}${e.feedback_applied?' · 适用反馈已加权':''}</p><blockquote>${esc(e.text)}</blockquote>${e.image_url?`<img src="${esc(e.image_url)}" alt="实际检索图片">`:''}<a href="${esc(e.source_url)}" target="_blank" rel="noopener">打开本项原文来源</a>${e.context.length?`<details><summary>展开结构回查补齐的上下文（${e.context.length} 项）</summary>${e.context.map(c=>`<p class="hier-meta">${esc(c.id)} · ${esc(c.kind)}</p><blockquote>${esc(c.text)}</blockquote>${c.image_url?`<img src="${esc(c.image_url)}" alt="关联原文图片">`:''}<a href="${esc(c.source_url)}" target="_blank" rel="noopener">打开上下文来源</a>`).join('')}</details>`:''}</article>`).join('');
    controls();
  }
  async function call(action,payload={}){
    if(busy||!token)return;busy=true;controls();error('');
    try{
      const hello=await fetch('/api/knowledge/state',{cache:'no-store'}).then(r=>r.json());token=hello.token;
      const response=await fetch('/api/knowledge/hierarchy',{method:'POST',headers:{'Content-Type':'application/json','X-Knowledge-Token':token},body:JSON.stringify({action,...payload})});
      const r=await response.json();if(!response.ok)throw Error(r.error||'操作失败');
      if(action==='retrieve'){lastFields=payload.fields;render(r);$('hier-comparison').innerHTML='';}
      if(action==='compare'){
        lastFields=payload.fields;render(r.weighted);
        $('hier-comparison').innerHTML='<h4>同一范围与同一问题的加权对照</h4>'+table(['名次','λ=0 的证据','当前 λ 的证据'],Array.from({length:Math.max(r.baseline.evidence.length,r.weighted.evidence.length)},(_,i)=>[String(i+1),esc(r.baseline.evidence[i]?.id||'—'),esc(r.weighted.evidence[i]?.id||'—')]))+'<p class="subtle">范围未明确或不适用的反馈不会获得额外权重；加权前后相同也是有效结果。</p>';
      }
      if(action==='feedback_check')$('hier-rules').innerHTML=`<p class="subtle">${esc(r.notice)}</p><p>${esc(r.formula)}</p>`+table(['场景','λ=0','加权后','原因'],r.rows.map(c=>[esc(c.label),c.lambda_zero?.toFixed(3)||'排除',c.weighted?.toFixed(3)||'排除',`<span class="${c.passed?'hier-pass':'hier-fail'}">${c.passed?'通过':'未通过'}</span> · ${esc(c.reason)}`]));
      if(action==='answer'){
        const evidence=r.retrieval.evidence.flatMap(e=>[e,...e.context]);const answer=r.answer;
        $('hier-answer-result').innerHTML=`<p><b>${answer.cache_hit?'复用真实模型回答缓存':'本次真实千问回答'}</b> · ${esc(answer.model_returned)}</p><p class="hier-result-answer">${esc(answer.raw_answer.answer)}</p><p class="subtle">请求 ID ${esc(answer.request_id)}</p>`+answer.raw_answer.citations.map(c=>{const record=evidence.find(e=>e.id===answer.evidence.find(x=>x.id===c.id)?.node_id);return `<blockquote>${esc(c.quote)}</blockquote>${record?`<a href="${esc(record.source_url)}" target="_blank" rel="noopener">${esc(c.id)} 实际引用来源</a>`:''}`;}).join('');
      }
    }catch(e){error(e);}finally{busy=false;controls();}
  }
  $('hier-form').addEventListener('submit',e=>{e.preventDefault();try{call('retrieve',{fields:fields()});}catch(x){error(x);}});
  $('hier-compare').addEventListener('click',()=>{try{call('compare',{fields:fields()});}catch(x){error(x);}});
  $('hier-form').addEventListener('input',invalidate);
  $('hier-example').addEventListener('change',example);
  $('hier-connect').addEventListener('click',()=>connect(Boolean(catalog)));
  $('hier-api-consent').addEventListener('change',controls);
  $('hier-answer-button').addEventListener('click',()=>{if(lastFields&&last&&$('hier-api-consent').checked)call('answer',{fields:{...lastFields,expected_fingerprint:last.fingerprint,allow_api_call:true}});});
  $('hier-rules-button').addEventListener('click',()=>call('feedback_check',{weight:Number($('hier-rule-weight').value)}));
  window.addEventListener('rag-updated',()=>{invalidate();connect(true);});
  connect();
})();
