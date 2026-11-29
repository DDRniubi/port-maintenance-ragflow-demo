(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const safe = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'})[c]);
  const date = value => new Intl.DateTimeFormat('zh-CN', {timeZone:'Asia/Shanghai',month:'long',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(value));
  const example = globalThis.KNOWLEDGE_FEEDBACK_EXAMPLE;
  let state = example?.stages[0];
  let liveState = null;
  let mode = 'example';
  let exampleStep = 0;
  let token = null;
  let busy = false;

  function report(message) {
    $('feedback-error').hidden = !message;
    $('feedback-error').textContent = message || '';
  }
  function activeStep() {
    if (state?.recheck?.passed && state.current_document?.id === state.recheck.document_id) return 3;
    if (state?.current_document?.status === 'PUBLISHED') return 2;
    return state?.current_document ? 1 : 0;
  }
  function setControls() {
    const editable = mode === 'live' && Boolean(token) && !busy;
    document.querySelectorAll('#feedback-form textarea, #feedback-form select, #feedback-form input').forEach(control => { control.disabled = !editable; });
    $('feedback-submit').disabled = !editable;
    $('feedback-review').disabled = !editable || state?.current_document?.status !== 'DRAFT';
    $('feedback-publish').disabled = !editable || state?.current_document?.status !== 'DRAFT' || !$('feedback-review').checked;
    $('feedback-recheck').disabled = !editable || state?.current_document?.status !== 'PUBLISHED';
    $('feedback-retry').hidden = state?.current_document?.status !== 'FAILED';
    $('feedback-retry').disabled = !editable;
    $('feedback-new').disabled = !token || busy;
    $('feedback-live').disabled = !token || busy;
    $('feedback-example').disabled = !example || busy;
    $('feedback-example-next').hidden = mode !== 'example';
    $('feedback-example-next').disabled = busy || exampleStep >= 3;
    $('feedback-example-next').textContent = ['样例：查看已提交的反馈文档 ','样例：查看已确认入库 ','样例：查看原问题复查 ','样例流程已完成'][exampleStep];
    $('feedback-submit').textContent = busy ? '操作处理中…' : '提交纠正依据并生成文档';
  }
  function answerCard(result) {
    if (!result) return '<p class="subtle">该阶段尚未产生回答。</p>';
    return `<span class="tag">${safe(result.version)} · ${result.answer_mode === 'qwen_api_raw_no_fallback' ? '千问真实回答' : '历史本地摘录样例'}</span><p class="feedback-answer">${safe(result.answer)}</p>${result.request_id ? `<p class="subtle">模型 ${safe(result.model)} · 请求 ID ${safe(result.request_id)}${result.cache_hit ? ' · 真实回答缓存' : ''}</p>` : ''}<div class="feedback-cites">${result.citations.map(c => `<a href="${safe(c.url)}" target="_blank" rel="noopener">[${safe(c.id)}] 打开实际命中的来源 </a>`).join('')}</div>`;
  }
  function render(populate = false) {
    if (!state) { report('缺少反馈样例。请使用“启动知识库展示.cmd”启动服务。'); return; }
    const scenario = state.scenario;
    const doc = state.current_document;
    const step = activeStep();
    document.querySelectorAll('[data-feedback-step]').forEach(button => {
      const number = Number(button.dataset.feedbackStep);
      button.classList.toggle('done', step >= number);
      button.setAttribute('aria-current', step === number-1 ? 'step' : 'false');
      button.disabled = mode !== 'example' || busy;
    });
    $('feedback-mode').textContent = mode === 'live' ? '统一 RAG 实时流程 · 与原手册同库检索' : '已保存的完整样例 · 可逐步回放';
    $('feedback-live').setAttribute('aria-pressed', String(mode === 'live'));
    $('feedback-example').setAttribute('aria-pressed', String(mode === 'example'));
    $('feedback-version').textContent = `${state.version} · ${state.counts.published} 份当前有效反馈 · ${state.counts.indexed_chunks} 个原 RAG 内容对象`;
    $('feedback-question').textContent = scenario.question;
    $('feedback-scope').textContent = `${scenario.work_order_id} · ${scenario.scope}`;
    if (populate) {
      $('feedback-problem').value = doc?.payload.problem || scenario.default_problem;
      $('feedback-correction').value = doc?.payload.correction || scenario.default_correction;
      $('feedback-device').value = doc?.payload.device || 'wire_rope';
      $('feedback-target-revision').value = doc?.payload.target_revision || '';
      $('feedback-sources').innerHTML = scenario.sources.map(source => {
        const submitted = doc?.payload.evidence.find(e => e.source_id === source.source_id);
        return `<div class="feedback-source"><div><b>${safe(source.source_id)} · ${safe(source.title)}</b><a class="text-link" href="${safe(source.url)}" target="_blank" rel="noopener">原文第 ${source.source_page} 页 </a></div><label><input type="checkbox" data-feedback-include="${safe(source.source_id)}" checked> 引用本项依据</label><label for="feedback-quote-${source.source_id}">逐字引文（提交时会核验）</label><textarea id="feedback-quote-${source.source_id}" data-feedback-source="${source.source_id}" rows="5" maxlength="8000">${safe(submitted?.quote || source.text)}</textarea><small>摘录 PDF 第 ${source.package_page} 页 · SHA-256 ${source.pdf_sha256.slice(0,16)}…</small></div>`;
      }).join('');
      $('feedback-review').checked = doc?.status === 'PUBLISHED';
    }
    $('feedback-document-empty').hidden = Boolean(doc);
    $('feedback-document').hidden = !doc;
    if (doc) {
      $('feedback-document-title').textContent = `${doc.document_id || doc.id}${doc.revision ? ' · 修订 ' + doc.revision : ''}`;
      $('feedback-document-state').textContent = {DRAFT:'已完成向量入库准备 · 等待确认',PUBLISHED:'已发布到原 RAG',FAILED:'索引未完成 · 可以重试',SUPERSEDED:'已由新版反馈替代'}[doc.status] || doc.status;
      $('feedback-document-state').className = 'status ' + (doc.status === 'PUBLISHED' ? 'good' : 'warn');
      $('feedback-document-meta').textContent = `生成于 ${date(doc.created_at)} · 确认指纹 ${doc.binding.slice(0,16)}…`;
      $('feedback-document-preview').textContent = doc.payload.correction;
      $('feedback-document-md').href = doc.urls.md;
      $('feedback-document-html').href = doc.urls.html;
      $('feedback-document-evidence').textContent = `包含原问题、关联工单、问题说明、纠正内容、${doc.payload.evidence.length} 项引用依据及提交时检索快照。`;
    }
    $('feedback-publication-note').textContent = doc?.status === 'PUBLISHED' ? `已发布到原 RAG 版本 ${doc.version || state.version}。反馈经过同一依赖处理、向量入库与版本发布流程；原手册文件保留。` : '提交与生成文档不会立即改变检索结果。确认后才写入反馈知识索引并推进有效版本。';
    const check = state.recheck?.document_id === doc?.id ? state.recheck : null;
    const before = check?.before || doc?.payload.before || state.current_query;
    $('feedback-before').innerHTML = answerCard(before);
    $('feedback-after').innerHTML = answerCard(check?.after);
    $('feedback-checks').innerHTML = check ? check.checks.map(c => `<span class="feedback-check ${c.passed ? 'passed' : 'failed'}">${c.passed ? '✓' : '×'} ${safe(c.name)}</span>`).join('') : '<p class="subtle">复查将核对问题原文、入库版本、新文档命中和逐字引用。</p>';
    $('feedback-check-result').textContent = check ? `${check.passed ? '5 项链路检查通过' : '复查存在未通过项'} · 问题指纹 ${check.after.question_sha256.slice(0,16)}…` : '等待用原问题复查';
    $('feedback-supporting').innerHTML = check ? check.after.supporting_sources.map(s => `<details class="feedback-support"><summary>${safe(s.id)} · ${safe(s.title)}</summary><blockquote>${safe(s.text)}</blockquote><a href="${safe(s.url)}" target="_blank" rel="noopener">打开引用依据 </a></details>`).join('') : '';
    $('feedback-audit').innerHTML = state.events.map(event => `<tr><td>${date(event.time)}</td><td>${safe({initialize:'初始化演示旧版',submit:'提交并生成反馈文档',publish:'模拟确认并入库',recheck:'用原问题复查'}[event.action] || event.action)}</td><td>${safe(event.detail.id || event.detail.source_id || '—')}${event.detail.generation === undefined ? '' : ` · 代次 ${event.detail.generation}`}</td></tr>`).join('');
    setControls();
  }
  async function call(action, payload = {}) {
    if (!token || busy || mode !== 'live') return;
    busy = true;
    report('');
    setControls();
    try {
      const handshake = await fetch('/api/knowledge/state', {cache:'no-store'}).then(r => r.json());
      if (!handshake.capabilities?.includes('unified-rag-v1')) throw Error('当前服务版本较旧，请重新启动知识库展示');
      token = handshake.token;
      const response = await fetch('/api/knowledge/feedback', {method:'POST',headers:{'Content-Type':'application/json','X-Knowledge-Token':token},body:JSON.stringify({action,...payload})});
      const result = await response.json();
      if (!response.ok) throw Error(result.error || '操作未完成');
      liveState = result;
      state = result;
      render(true);
      window.dispatchEvent(new CustomEvent('rag-updated',{detail:{source:'feedback'}}));
    } catch (error) {
      report(error.message);
      if (mode==='live') { try { const response=await fetch('/api/knowledge/feedback',{cache:'no-store'}); if(response.ok){state=await response.json();liveState=state;render(true);} } catch (_) {} }
    } finally {
      busy = false;
      setControls();
    }
  }
  $('feedback-form').addEventListener('submit', event => {
    event.preventDefault();
    call('submit', {fields:{question:state.scenario.question,work_order_id:state.scenario.work_order_id,
      problem:$('feedback-problem').value,correction:$('feedback-correction').value,
      device:$('feedback-device').value,target_revision:$('feedback-target-revision').value.trim(),
      evidence:[...document.querySelectorAll('[data-feedback-source]')].filter(control=>[...document.querySelectorAll('[data-feedback-include]')].some(c=>c.dataset.feedbackInclude===control.dataset.feedbackSource && c.checked)).map(control => ({source_id:control.dataset.feedbackSource,quote:control.value}))}});
  });
  $('feedback-review').addEventListener('change',setControls);
  $('feedback-retry').addEventListener('click',()=>call('retry',{document_id:state.current_document.id}));
  $('feedback-publish').addEventListener('click', () => call('publish', {document_id:state.current_document.id,binding:state.current_document.binding,reviewed:$('feedback-review').checked}));
  $('feedback-recheck').addEventListener('click', () => call('recheck',{document_id:state.current_document.id}));
  $('feedback-new').addEventListener('click', () => { mode = 'live'; call('new_session'); });
  $('feedback-live').addEventListener('click', () => { if (liveState) { mode='live'; state=liveState; report(''); render(true); } });
  $('feedback-example').addEventListener('click', () => { if (example) { mode='example'; exampleStep=0; state=example.stages[0]; report(''); render(true); } });
  $('feedback-example-next').addEventListener('click', () => { exampleStep=Math.min(3,exampleStep+1); state=example.stages[exampleStep]; render(true); });
  document.querySelectorAll('[data-feedback-step]').forEach(button => button.addEventListener('click', () => {
    if (mode !== 'example') return;
    exampleStep=Number(button.dataset.feedbackStep);
    state=example.stages[exampleStep];
    render(true);
  }));
  window.addEventListener('rag-feedback-question', async event => { if (!token) return; try { const response=await fetch('/api/knowledge/feedback?question='+encodeURIComponent(event.detail.question),{cache:'no-store'}); if(!response.ok)throw Error('读取当前问题依据失败'); mode='live'; state=await response.json(); state.current_query=event.detail; render(true); } catch(e){report(e.message);} });
  window.addEventListener('rag-updated',async event=>{if(event.detail?.source!=='editor'||mode!=='live'||busy)return;try{const response=await fetch('/api/knowledge/feedback',{cache:'no-store'});if(response.ok){state=await response.json();liveState=state;render(false);}}catch(e){report(e.message);}});
  async function connect() {
    if (!['http:','https:'].includes(location.protocol)) return;
    try {
      const hello=await fetch('/api/knowledge/state',{cache:'no-store'}).then(r=>r.json());
      if (!hello.capabilities?.includes('unified-rag-v1')) return;
      token=hello.token;
      const response=await fetch('/api/knowledge/feedback',{cache:'no-store'});
      const result=await response.json();
      if (!response.ok) throw Error(result.error || '反馈状态加载失败');
      liveState=result;
      state=result;
      mode='live';
      $('feedback-service').textContent='原 RAG 已连接；反馈文档与手册使用同一数据库和检索链路。新建草稿保留已有知识和历史记录。';
      render(true);
    } catch (error) { report(`实时流程暂不可用：${error.message}。可查看已保存样例。`); }
  }
  try { render(true); connect(); } catch (error) { report(`知识反馈加载失败：${error.message}`); }
})();
