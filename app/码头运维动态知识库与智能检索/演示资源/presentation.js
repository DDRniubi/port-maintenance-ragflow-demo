(function () {
  'use strict';
  const safe = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'})[c]);
  let version = 'V1';
  function renderKnowledge() {
    const snapshot = KNOWLEDGE_SNAPSHOTS.find(item => item.version === version);
    document.querySelectorAll('[data-version]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.version === version)));
    const file = version === 'V1' ? '钢丝绳手册摘录_V1.pdf' : '钢丝绳手册摘录_V2_演示修订.pdf';
    const url = `../datasets/dynamic_kb_demo_materials_v1/${version}/${file}#page=7`;
    document.getElementById('knowledge-answer').innerHTML = `<div class="answer-text">${safe(snapshot.answer)}</div><blockquote class="quote">${snapshot.citations.map(c => `${safe(c.id)} · ${safe(c.quote)}`).join('<br>')}</blockquote><div class="answer-source"><span>${version} · ${version === 'V2' ? '演示修订' : '公开手册选页'} · 已保存的真实模型回答</span><a href="${url}" class="text-link" target="_blank" rel="noopener">打开 PDF 原文第 7 页</a></div>`;
  }
  document.querySelectorAll('[data-version]').forEach(button => button.addEventListener('click', () => { version = button.dataset.version; renderKnowledge(); }));
  renderKnowledge();
})();
