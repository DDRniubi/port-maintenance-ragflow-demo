(function(){
 'use strict';
 const $=id=>document.getElementById(id),esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 let catalog=null,current=null,lastKey='',epoch=0,query=null,zoom=1,viewMode='overview',changeReport=null,changesEpoch=0;
 const localTime=value=>{const d=new Date(value);return Number.isFinite(d.valueOf())?d.toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false}):value;};
 const colors=['#087e83','#735a9a','#bb7137','#467da3','#728247'];
 function pages(values,base){if(base&&!/\.pdf(?:#|$)/i.test(base))return `<a href="${esc(base)}" target="_blank" rel="noopener">打开实际来源位置</a>`;return (values||[]).slice(0,12).map(p=>`<a href="${esc((base||'').split('#')[0])}#page=${p}" target="_blank" rel="noopener">原文第 ${p} 页</a>`).join(' ');}
 function relationName(value){const nodes=[...(current?.nodes||[]),...(query?.knowledge_graph?.graph?.nodes||[]),...(catalog?.graph?.nodes||[])];return [value.source,value.target].map(name=>nodes.find(n=>n.id===name)?.label||name).join(' / ');}
 function relationDetails(value){
  const base=value.source_url||'/graphrag_manual_demo/source/EM_1110-2-3200.pdf';
  if(value.dynamic)return `<h4>${esc(relationName(value))}</h4><p>${esc(value.description)}</p><p class="subtle">当前有效资料的领域关系；下面是实际支持原文，图谱抽取本身不等于业务审核。</p>${(value.supports||[]).map(s=>`<blockquote>${esc(s.quote)}</blockquote><p>${esc(s.title)} · ${esc(s.version)} · ${esc(s.source_type==='user_feedback'?'用户反馈':'来源资料')} · <a href="${esc(s.source_url)}" target="_blank" rel="noopener">核对这项依据</a></p>`).join('')}`;
  return `<h4>${esc(relationName(value))}</h4><p>${esc(value.description)}</p><p class="subtle">以上为图谱中保存的关系描述。请打开对应手册页核对原文。</p><p class="kg-page-links">${pages(value.pages,base)||'当前没有登记可打开的原文页。'}</p><details class="kg-technical"><summary>技术追溯编号（可忽略）</summary><p>这些编号供系统定位关系与来源，不是资料正文，也不需要记住。</p><p>关系编号：<code>${esc(value.id)}</code></p><p>来源文本块编号：</p><ul>${(value.units||value.text_unit_ids||[]).map(id=>`<li><code>${esc(id)}</code></li>`).join('')}</ul></details>`;
 }
 function renderGraph(graph,label){
  current=graph;zoom=1;$('kg-view-label').textContent=label;
  const nodes=(graph?.nodes||[]).slice(0,viewMode==='document'?80:24).map(n=>({...n})).sort((a,b)=>b.degree-a.degree);
  nodes.forEach((n,i)=>{const angle=(i-1)*2*Math.PI/Math.max(1,nodes.length-1)-Math.PI/2;n.x=i?450+270*Math.cos(angle):450;n.y=i?220+170*Math.sin(angle):220;});
  const byId=new Map(nodes.map(n=>[n.id,n])),edges=(graph?.edges||[]).filter(e=>byId.has(e.source)&&byId.has(e.target));
  const types=[...new Set(nodes.map(n=>n.type))];
  $('kg-svg').innerHTML=nodes.length?`<g id="kg-scene">${edges.map(e=>`<line x1="${byId.get(e.source).x}" y1="${byId.get(e.source).y}" x2="${byId.get(e.target).x}" y2="${byId.get(e.target).y}" class="kg-edge" data-kg-edge="${esc(e.id)}" tabindex="0" role="button" aria-label="关系：${esc(e.source)} 与 ${esc(e.target)}"><title>${esc(e.source)} / ${esc(e.target)}：${esc(e.description)}</title></line>`).join('')}${nodes.map(n=>`<g class="kg-node" data-kg-node="${esc(n.id)}"><circle tabindex="0" role="button" aria-label="概念：${esc(n.label)}" cx="${n.x}" cy="${n.y}" r="${n.focus?10:8}" fill="${colors[types.indexOf(n.type)%colors.length]}"></circle><text x="${n.x>650?n.x-12:n.x+12}" y="${n.y+5}" text-anchor="${n.x>650?'end':'start'}">${esc(n.label.length>24?n.label.slice(0,23)+'…':n.label)}</text><title>${esc(n.name)}</title></g>`).join('')}</g>`:'<text x="450" y="210" text-anchor="middle" class="kg-empty">当前范围没有可用图谱关系</text>';
  if(viewMode==='document')for(const edge of $('kg-svg').querySelectorAll('[data-kg-edge]'))if(graph.edges.find(e=>e.id===edge.dataset.kgEdge)?.added)edge.classList.add('kg-added');
  $('kg-inspector').innerHTML=nodes.length?`当前绘制 ${nodes.length} 个概念、${edges.length} 条关系。${viewMode==='overview'?'这是全库代表性概览，并非把全部节点一次铺开。':viewMode==='document'?'仅显示所选资料；绿色连线表示本次新增关系。':'这是本次检索的关系子图。'}点击概念或连线查看原文依据。`:'当前视图没有可用关系；可返回全库图谱或查看建图明细。';
 }
 function inspect(target){
  const node=target.closest('[data-kg-node]'),edge=target.closest('[data-kg-edge]');if(!node&&!edge)return;
  const value=node?current?.nodes.find(n=>n.id===node.dataset.kgNode):
   current?.edges.find(e=>e.id===edge.dataset.kgEdge)||query?.knowledge_graph?.relations?.find(e=>e.id===edge.dataset.kgEdge)||catalog?.graph?.edges.find(e=>e.id===edge.dataset.kgEdge);
  if(!value){$('kg-inspector').textContent='当前关系详情已变化，请重新检索后查看。';return;}
  const card=edge?.closest('.kg-relation-card');
  if(card){
   const detail=card.querySelector('.kg-relation-content'),show=detail.hidden;
   detail.innerHTML=relationDetails(value);detail.hidden=!show;edge.setAttribute('aria-expanded',String(show));
   edge.textContent=(show?'收起关系：':'查看关系：')+relationName(value);
   if(show){detail.focus({preventScroll:true});detail.scrollIntoView({behavior:'smooth',block:'nearest'});}
  }
  const base=catalog?.legacy?.length?catalog.graph.nodes[0]?.source_url:'/graphrag_manual_demo/source/EM_1110-2-3200.pdf';
  $('kg-inspector').innerHTML=node?`<b>${esc(value.label)}</b><p class="full-source-meta">${esc(value.name)} · ${esc(value.type)}</p><p>${esc(value.description)}</p><p class="kg-page-links">${pages(value.pages,value.source_url||base||'/graphrag_manual_demo/source/EM_1110-2-3200.pdf')}</p><p class="subtle">这是模型抽取的实体描述；原文内容才是最终依据。</p>`:relationDetails(value);
  $('kg-svg').querySelectorAll('.kg-selected').forEach(e=>e.classList.remove('kg-selected'));(node||edge).classList.add('kg-selected');
  if(edge){const line=[...$('kg-svg').querySelectorAll('[data-kg-edge]')].find(e=>e.dataset.kgEdge===value.id);line?.classList.add('kg-selected');if(!card)$('kg-inspector').scrollIntoView({behavior:'smooth',block:'nearest'});}
 }
 function updateCatalog(s){
  catalog=s;const stats=s.stats;
  $('kg-stats').innerHTML=[['分页文档',stats.documents],['文本块',stats.text_units],['实体',stats.entities],['关系',stats.relationships],['社区',stats.communities]].map(([k,v])=>`<div><b>${v.toLocaleString('zh-CN')}</b><span>${k}</span></div>`).join('');
  $('kg-validity').textContent=`当前可用文本块 ${s.active_units} / ${stats.text_units}；可用关系 ${s.active_relationships} / ${stats.relationships}。`+(s.invalidated_relationships?'部分来源已变更或退出，对应旧关系暂停参与检索，等待重新抽取。':'原有索引与登记来源一致。');
  if(s.dynamic?.versions.length)$('kg-validity').textContent+=` 动态领域图谱：${s.dynamic.entities} 个实体、${s.dynamic.relationships} 条关系，${s.dynamic.versions.length} 个资料图谱版本。${s.dynamic.notice}`;
  $('kg-legacy').innerHTML=s.legacy.map(x=>`<p><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title.replace(/ → /g,"、"))}</a></p>`).join('');
  $('kg-feedback-links').innerHTML=s.feedback_links.length?s.feedback_links.slice(0,15).map(x=>`<p><b>${esc(x.question)}</b><br>${x.valid?'引用有效':'引用已失效，反馈不适用'} · ${esc(x.location)}${x.source_url?` · <a href="${esc(x.source_url)}" target="_blank" rel="noopener">查看依据</a>`:''}</p>`).join(''):'当前没有可展示的反馈引用关系。';
  if(s.validation){let box=$('kg-validation');if(!box){box=document.createElement('div');box.id='kg-validation';$('full-validation').after(box);}const v=s.validation;box.innerHTML=`<h3>GraphRAG 接入验证</h3><p><b>${v.passed?'接入链路验证通过':'存在待处理项'}</b> · 本轮云端调用 ${v.cloud_calls} 次。</p><p>${v.fingerprint===s.fingerprint?'验证对应当前资料集合。':'这是此前资料集合的验证记录。'}</p><details><summary>查看实际检索、反馈和恢复检查</summary><ul>${Object.entries(v.checks).map(([k,value])=>`<li>${value?'通过':'未通过'} · ${esc(k)}</li>`).join('')}</ul></details><p><a href="/outputs/graphrag_integration_validation/report.json" target="_blank" rel="noopener">打开 GraphRAG 接入记录</a></p>`;}
  const selected=$('kg-change-document').value;
  $('kg-change-document').innerHTML=(s.graph_documents||[]).map(d=>`<option value="${esc(d.id)}">${esc(d.title)} · ${esc(d.version)}</option>`).join('');
  if((s.graph_documents||[]).some(d=>d.id===selected))$('kg-change-document').value=selected;
  if(!$('kg-changes-panel').hidden)loadChanges();
  if(viewMode==='overview')renderGraph(s.graph,'全库图谱概览');
 }
 function relationCards(relations){
  return relations.map(r=>`<article class="kg-change-relation"><b>${esc(r.description)}</b>${r.condition?`<p>条件：${esc(r.condition)}</p>`:''}<details><summary>查看原文依据</summary>${r.supports.map(s=>`<blockquote>${esc(s.quote)}</blockquote><p>${esc(s.title)} · ${esc(s.version)}${s.page!=null?' · 第 '+esc(s.page)+' 页':''}${s.source_url?` · <a href="${esc(s.source_url)}" target="_blank" rel="noopener">打开对应原文</a>`:' · 历史来源仅保留摘录，不跳转至当前文件'}</p>`).join('')}</details></article>`).join('')||'<p class="subtle">无</p>';
 }
 async function loadChanges(){
  const sequence=++changesEpoch,role=$('full-role').value,identifier=$('kg-change-document').value;changeReport=null;
  if(!identifier){$('kg-change-content').textContent='当前角色没有可查看的已发布领域图谱。';return;}
  $('kg-change-content').textContent='正在读取已保存的建图记录，不重新调用模型…';
  try{
   const r=await fetch('/api/knowledge/workspace?'+new URLSearchParams({action:'graph_catalog',document_id:identifier,role}),{cache:'no-store'}),v=await r.json();
   if(sequence!==changesEpoch||role!==$('full-role').value)return;
   if(!r.ok)throw Error(v.error||'建图记录读取失败');changeReport=v;
   const c=v.counts;
   $('kg-change-content').innerHTML=`<p><b>${esc(v.document.title)} · ${esc(v.document.version)}</b><br><span class="subtle">建图记录时间（北京时间）：${esc(localTime(v.created))} · 已发布生效</span></p><p>${esc(v.comparison.label)}${v.comparison.previous_version?'（'+esc(v.comparison.previous_version)+'）':''}。</p><div class="kg-change-counts"><span>新增关系 <b>${c.added}</b></span><span>退出关系 <b>${c.removed}</b></span><span>沿用关系 <b>${c.retained}</b></span></div><p class="subtle">本版涉及 ${c.entities} 个实体，其中 ${c.new_entities} 个是这份资料图谱中的新实体。${esc(v.notice)}</p><button type="button" id="kg-show-document" class="kg-return">只看这份资料的图谱</button><details open><summary>新增关系（${c.added}）</summary>${relationCards(v.added)}</details><details><summary>退出的历史关系（${c.removed}）</summary>${relationCards(v.removed)}</details><details><summary>沿用关系（${c.retained}）</summary>${relationCards(v.retained)}</details><details><summary>查看建图加工记录</summary><p class="subtle">处理 ${v.stats.segments} 段；缓存或加工结果复用 ${v.stats.cache_hits} 段，新抽取 ${v.stats.cloud_calls} 段。这是建图时保存的记录，本次查看不调用模型。</p></details>`;
  }catch(e){if(sequence===changesEpoch)$('kg-change-content').textContent=e.message;}
 }
 function overview(){
  query=null;viewMode='overview';$('kg-paths').textContent='已返回全库概览。下方检索结果保留；再次检索会显示新的关系子图。';$('kg-community-wrap').hidden=true;
  if(catalog)renderGraph(catalog.graph,'全库图谱概览');
 }
 async function load(force=false){
  const role=$('full-role').value,sequence=++epoch;try{
   const r=await fetch('/api/knowledge/workspace?'+new URLSearchParams({action:'graph_catalog',role}),{cache:'no-store'});const value=await r.json();if(!r.ok)throw Error(value.error||'图谱加载失败');
   if(sequence!==epoch||role!==$('full-role').value)return;updateCatalog(value);
  }catch(e){$('kg-stats').textContent='图谱未连接：'+e.message;}
 }
 window.addEventListener('knowledge-state',e=>{
  const key=e.detail.role+':'+e.detail.fingerprint;if(key===lastKey)return;lastKey=key;
  query=null;viewMode='overview';changeReport=null;++changesEpoch;$('kg-paths').textContent='资料或角色已变化，请重新查询查看当前版本的图谱路径。';$('kg-community-wrap').hidden=true;
  load();
 });
 window.addEventListener('knowledge-graph-open',()=>{if(!catalog)load();});
 window.addEventListener('knowledge-query',e=>{
  query=e.detail;const g=query.knowledge_graph;
  if(!g){viewMode='overview';if(catalog)renderGraph(catalog.graph,'全库图谱概览（本次查询未使用 GraphRAG）');$('kg-paths').textContent='本次未使用图谱召回。文字问题可选择“RAGFlow + 领域 GraphRAG”查看实际关系路径。';$('kg-community-wrap').hidden=true;return;}
  viewMode='query';renderGraph(g.graph,'本次查询命中的关系子图');
  const actual=query.evidence.filter(x=>x.graph_unit_id);
  $('kg-paths').innerHTML=`<p><b>图谱提供 ${actual.length} 项最终原文证据</b>；召回阶段使用 ${g.relations.length} 条关系、${g.communities.length} 个社区或动态分组。</p>${g.dynamic_versions?.length?`<p class="subtle">动态关系已使用当前发布版本；动态分组为原文摘录，未冒充新版模型社区报告。</p>`:''}${g.paths.map(p=>`<div class="kg-path"><b>${p.entities.map(n=>esc(g.graph.nodes.find(x=>x.id===n)?.label||n)).join(' — ')}</b><p class="kg-page-links">${pages(p.pages,p.source_url||'/graphrag_manual_demo/source/EM_1110-2-3200.pdf')}</p></div>`).join('')||'<p>当前范围没有匹配关系。</p>'}<p>${actual.map(x=>`<a href="#evidence-${esc(x.evidence_id)}">查看 ${esc(x.evidence_id)} 原文证据</a>`).join(' · ')}</p><details><summary>查看关系明细与原文追溯</summary>${g.relations.map((r,i)=>`<article class="kg-relation-card"><button type="button" class="text-button" data-kg-edge="${esc(r.id)}" aria-expanded="false" aria-controls="kg-relation-detail-${i}">查看关系：${esc(g.graph.nodes.find(x=>x.id===r.source)?.label||r.source)} / ${esc(g.graph.nodes.find(x=>x.id===r.target)?.label||r.target)}</button><p class="subtle">${r.dynamic?'当前有效资料及逐字依据':'原手册第 '+esc((r.pages||[]).join('、'))+' 页'}</p><div id="kg-relation-detail-${i}" class="kg-relation-content" tabindex="-1" hidden></div></article>`).join('')}</details>`;
  $('kg-community-wrap').hidden=!g.communities.length;$('kg-communities').innerHTML=g.communities.map(c=>`<p><b>${esc(c.title)}</b><br>${esc(c.summary)}</p>`).join('');
  $('kg-process').open=false;
 });
 $('kg-svg').addEventListener('click',e=>inspect(e.target));$('kg-paths').addEventListener('click',e=>inspect(e.target));$('kg-svg').addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();inspect(e.target);}});
 $('kg-reset').addEventListener('click',overview);
 $('kg-changes-toggle').addEventListener('click',()=>{const box=$('kg-changes-panel');box.hidden=!box.hidden;$('kg-changes-toggle').setAttribute('aria-expanded',String(!box.hidden));if(!box.hidden)loadChanges();});
 $('kg-change-document').addEventListener('change',loadChanges);
 $('kg-change-content').addEventListener('click',e=>{if(!e.target.closest('#kg-show-document')||!changeReport)return;viewMode='document';$('kg-changes-panel').hidden=true;$('kg-changes-toggle').setAttribute('aria-expanded','false');const added=new Set(changeReport.added.map(r=>r.id));renderGraph({...changeReport.graph,edges:changeReport.graph.edges.map(r=>({...r,added:added.has(r.id)}))},changeReport.document.title+' · '+changeReport.document.version+' · 资料图谱');$('kg-paths').textContent='当前仅展示所选资料。绿色连线是本版新增关系；点击“查看建图变化”可逐条核对原文。';$('kg-community-wrap').hidden=true;$('kg-view-label').scrollIntoView({behavior:'smooth',block:'center'});});
 for(const [id,factor] of [['kg-zoom-in',1.2],['kg-zoom-out',1/1.2]])$(id).addEventListener('click',()=>{zoom=Math.max(.5,Math.min(2.5,zoom*factor));$('kg-scene')?.setAttribute('transform',`translate(${450*(1-zoom)},${220*(1-zoom)}) scale(${zoom})`);});
})();
