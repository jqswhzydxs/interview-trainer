'use strict';
const DATA = JSON.parse(document.getElementById('bank-data').textContent);
const BANK = DATA.questions;
const QUESTIONS = new Map(BANK.map(q => [q.id, q]));
const TOPICS = new Map(DATA.topics.map(t => [t.id, t]));
const MODULES = new Map(DATA.modules.map(m => [m[0], m[1]]));
const FREQ = {high:'高频', mid:'中频', low:'低频', unrated:'未分级'};
const STORAGE_KEY = 'interview-notebook-v3';
const CHECKIN_STORAGE_KEY = 'interview-notebook-checkins-v1';
const $ = id => document.getElementById(id);
const node = (tag, cls, text) => {const e=document.createElement(tag); if(cls)e.className=cls; if(text!==undefined)e.textContent=text; return e;};
function storageError(){ $('storage-error').hidden=false; $('storage-error').textContent='浏览器未允许本地存储，本次仍可学习，但刷新后进度无法保存。请使用普通窗口并允许本地存储。'; }
function defaults(view){return {scope:view==='review'?'全部范围':'全部简历',module:'all',frequency:'all',search:'',weak:false,topic:'',mode:view==='all'?'random':'sequential',current:null,show:false,random:null,opened:[],...(view==='review'?{tab:'due',date:day(),page:0}:{})};}
let saved={};
try {saved=JSON.parse(localStorage.getItem(STORAGE_KEY)||'{}')||{};}catch(e){storageError();}
let savedCheckins=saved.checkins;
try {const raw=localStorage.getItem(CHECKIN_STORAGE_KEY);if(raw!==null)savedCheckins=JSON.parse(raw);}catch(e){storageError();}
const state={view:['all','resume','review'].includes(saved.view)?saved.view:'resume',views:{resume:{...defaults('resume'),...saved.views?.resume},all:{...defaults('all'),...saved.views?.all},review:{...defaults('review'),...saved.views?.review}},progress:saved.progress||{},daily:saved.daily||{},checkins:ReviewModel.normalize(savedCheckins)};
function currentState(){return state.views[state.view];}
function save(){try{localStorage.setItem(CHECKIN_STORAGE_KEY,JSON.stringify(state.checkins));const {checkins,...learning}=state;localStorage.setItem(STORAGE_KEY,JSON.stringify(learning));}catch(e){storageError();}}
function day(){const d=new Date();return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;}
function matchesTopic(t,s){return s.scope==='全部简历'||t.projects.some(p=>p.name===s.scope);}
function includesSearch(q,s){const text=s.search.trim().toLocaleLowerCase();return !text||[q.q,...q.topics.map(id=>`${id} ${TOPICS.get(id).name} ${TOPICS.get(id).category}`)].join(' ').toLocaleLowerCase().includes(text);}
function eligible(q,s,{ignoreTopic=false}={}){
  if(state.view==='resume'&&(!q.resume||!q.topics.some(id=>matchesTopic(TOPICS.get(id),s))))return false;
  if(state.view==='all'&&s.module!=='all'&&q.c!==s.module)return false;
  if(!ignoreTopic&&state.view==='resume'&&s.topic&&!TOPICS.get(s.topic)?.ids.includes(q.id))return false;
  return (s.frequency==='all'||s.frequency===q.f)&&(!s.weak||state.progress[q.id]?.status==='weak')&&includesSearch(q,s);
}
function pool(){
  const s=currentState();
  if(state.view==='review')return reviewEntries().filter(e=>e.q).map(e=>e.q);
  if(state.view==='all')return BANK.filter(q=>eligible(q,s));
  const ids=s.topic?(TOPICS.get(s.topic)?.ids||[]):DATA.topics.filter(t=>matchesTopic(t,s)).flatMap(t=>t.ids);
  return [...new Set(ids)].map(id=>QUESTIONS.get(id)).filter(q=>eligible(q,s));
}
function shuffle(ids){const a=[...ids];for(let i=a.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[a[i],a[j]]=[a[j],a[i]];}return a;}
function poolKey(p){const s=currentState();return JSON.stringify([s.scope,s.module,s.frequency,s.search,s.weak,s.topic,p.map(q=>q.id)]);}
function ensurePosition(){
  const p=pool(),s=currentState();
  if(!p.length){s.current=null;s.show=false;return;}
  if(s.mode==='random'){
    const key=poolKey(p);
    if(!s.random||s.random.key!==key||!Array.isArray(s.random.order)||s.random.order.length!==p.length){
      const order=shuffle(p.map(q=>q.id));
      if(order.includes(s.current))order.splice(0,0,...order.splice(order.indexOf(s.current),1));
      s.random={key,order,index:0,round:1};s.current=order[0];s.show=false;
    }else{s.current=s.random.order[s.random.index];}
  }else if(!p.some(q=>q.id===s.current)){s.current=p[0].id;s.show=false;}
}
function announce(text){$('notice').textContent=text;$('notice').hidden=!text;}
function changeFilter(update){clearTimeout(searchTimer);Object.assign(currentState(),update);currentState().show=false;announce('');ensurePosition();save();render();}
function go(delta){
  const s=currentState(),p=pool();if(!p.length)return;
  if(s.mode==='random'){
    const r=s.random;
    if(delta>0&&r.index===r.order.length-1){
      const last=s.current;r.order=shuffle(p.map(q=>q.id));
      if(r.order.length>1&&r.order[0]===last)[r.order[0],r.order[1]]=[r.order[1],r.order[0]];
      r.index=0;r.round++;announce(`上一轮 ${p.length} 道题已全部经过，开始第 ${r.round} 轮。`);
    }else{r.index=Math.max(0,r.index+delta);announce('');}
    s.current=r.order[r.index];
  }else{
    const i=p.findIndex(q=>q.id===s.current);const next=Math.min(p.length-1,Math.max(0,i+delta));
    if(next===i)return;s.current=p[next].id;announce('');
  }
  s.show=false;save();render();$('question').focus({preventScroll:true});$('main').scrollIntoView({block:'start'});
}
function viewAnswer(){
  const s=currentState();if(!s.current)return;
  s.show=!s.show;
  if(s.show){
    const id=s.current,p=state.progress[id]||{};
    const ids=state.daily[day()]||[];
    if(!ids.includes(id))ids.push(id);
    state.daily[day()]=ids;
    state.progress[id]={...p,viewed:true};
    Object.keys(state.daily).sort().slice(0,-45).forEach(k=>delete state.daily[k]);
  }
  save();renderQuestion();renderStats();renderCatalog();
}
function mark(status){
  const s=currentState();if(!s.show||!s.current)return;
  state.progress[s.current]={...state.progress[s.current],status};save();
  // 在待巩固筛选中标为掌握后保留当前阅读，下一次切题再更新抽取池。
  renderQuestion();renderStats();renderCatalog();document.querySelector(`[data-status="${status}"]`)?.focus({preventScroll:true});announce(status==='mastered'?'已标记为已掌握；所有项目与知识点同步。':'已加入待巩固；可用上方筛选集中复习。');
}

// Marked 只负责结构解析；原始 HTML 转义，再以允许标签重建 DOM。
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
marked.use({gfm:true,breaks:false,renderer:{
  html(token){return esc(token.text);},
  image(token){return `<p class="image-note">原文插图：${esc(token.text||'图片')}（请在原笔记中查看）</p>`;},
  link(token){const label=this.parser.parseInline(token.tokens);const href=token.href.trim();return /^(https?:\/\/|mailto:)/i.test(href)?`<a href="${esc(href)}" target="_blank" rel="noopener noreferrer">${label}</a>`:label;},
  heading(token){const level=Math.min(6,token.depth+2);return `<h${level}>${this.parser.parseInline(token.tokens)}</h${level}>`;}
}});
function markdown(md){
  const template=document.createElement('template');template.innerHTML=marked.parse(md);
  const allowed=new Set('P BR HR H3 H4 H5 H6 UL OL LI STRONG EM DEL CODE PRE BLOCKQUOTE TABLE THEAD TBODY TR TH TD A'.split(' '));
  function clean(src){
    const frag=document.createDocumentFragment();
    for(const child of src.childNodes){
      if(child.nodeType===Node.TEXT_NODE){frag.append(document.createTextNode(child.textContent));continue;}
      if(child.nodeType!==Node.ELEMENT_NODE)continue;
      if(!allowed.has(child.tagName)){frag.append(clean(child));continue;}
      const el=document.createElement(child.tagName.toLowerCase());
      if(child.tagName==='A'&&/^(https?:\/\/|mailto:)/i.test(child.getAttribute('href')||'')){
        el.href=child.getAttribute('href');el.target='_blank';el.rel='noopener noreferrer';
      }
      if(child.tagName==='OL'&&/^\d+$/.test(child.getAttribute('start')||''))el.start=Number(child.getAttribute('start'));
      if(child.tagName==='CODE'&&/^language-[\w-]+$/.test(child.className))el.className=child.className;
      el.append(clean(child));frag.append(el);
    }
    return frag;
  }
  const content=node('div','prose');content.append(clean(template.content));
  content.querySelectorAll('pre').forEach(pre=>{
    const wrapper=node('div','code-wrap'),head=node('div','code-head');
    head.append(node('span','',(pre.querySelector('code')?.className||'').replace('language-','')||'代码'));
    const copy=node('button','','复制代码');copy.type='button';copy.onclick=()=>copyCode(pre.textContent,copy);
    head.append(copy);pre.before(wrapper);wrapper.append(head,pre);
  });
  content.querySelectorAll('table').forEach(table=>{const w=node('div','table-wrap');w.tabIndex=0;w.setAttribute('role','region');w.setAttribute('aria-label','表格，可横向滚动');table.before(w);w.append(table);});
  return content;
}
async function copyCode(text,button){
  try{if(navigator.clipboard?.writeText)await navigator.clipboard.writeText(text);else throw Error();}
  catch(e){const input=node('textarea');input.value=text;input.style.position='fixed';input.style.opacity='0';document.body.append(input);input.select();const ok=document.execCommand('copy');input.remove();if(!ok){button.textContent='请选中代码复制';button.focus();return;}button.focus();}
  button.textContent='已复制';setTimeout(()=>{if(button.isConnected)button.textContent='复制代码';},1600);
}
function sourceMeta(s){return `${s.file} · 第 ${s.line}–${s.end} 行`;}
function renderAnswer(q){
  const answer=$('answer');answer.replaceChildren();const primary=q.sources[q.primary];
  answer.append(node('h3','answer-heading','参考答案 / 原文摘录'));
  if(primary.markdown){
    if(primary.brief){answer.append(markdown(primary.brief));const full=node('details','full-answer');full.append(node('summary','','展开完整解析（含简要回答）'),markdown(primary.markdown));answer.append(full);}
    else answer.append(markdown(primary.markdown));
  }else answer.append(node('p','hint',primary.missing));
  const marking=node('div','marking');marking.append(node('span','','这道题，掌握得如何？'));
  for(const [status,label] of [['weak','待巩固'],['mastered','已掌握']]){const b=node('button','',label);b.dataset.status=status;b.setAttribute('aria-pressed',String(state.progress[q.id]?.status===status));b.onclick=()=>mark(status);marking.append(b);}
  answer.append(marking);
  const bottomCheckin=node('div','answer-review-actions');bottomCheckin.append(checkinActions(q.id,true));answer.append(bottomCheckin);
  const sources=node('div','sources');sources.append(node('h3','',`来源与完整原文 · ${q.sources.length} 处`));
  q.sources.forEach((s,i)=>{
    const block=node('div','source');block.append(node('p','',sourceMeta(s)+(i===q.primary?' · 当前答案':'')),node('p','',s.section));
    if(s.missing)block.append(node('p','',s.missing));
    if(i!==q.primary&&s.markdown){const alt=node('details');alt.append(node('summary','','查看此出处的参考答案'));alt.addEventListener('toggle',()=>{if(alt.open&&alt.childElementCount===1)alt.append(markdown(s.markdown));});block.append(alt);}
    const raw=node('details');raw.append(node('summary','','展开对应原文片段（Markdown）'));raw.addEventListener('toggle',()=>{if(raw.open&&raw.childElementCount===1)raw.append(node('pre','source-raw',s.raw));});block.append(raw);sources.append(block);
  });
  answer.append(sources);
}
function renderAssociations(q){
  $('association-body').replaceChildren();$('associations').hidden=!q.topics.length;$('association-count').textContent=`· ${q.topics.length} 个知识点`;
  const s=currentState();
  q.topics.forEach(id=>{
    const t=TOPICS.get(id),block=node('div','association');
    block.append(node('h3','',`${id} ${t.name}`),node('span','badge',t.relation),node('p','',`题单依据：${t.evidence}`));
    const projects=t.projects.filter(p=>s.scope==='全部简历'||s.scope==='全部范围'||p.name===s.scope||state.view==='all');
    for(const p of projects){const quote=node('div','evidence');quote.append(node('b','',p.name),node('p','',p.text),node('cite','',`${p.file} · 第 ${p.line} 行`));block.append(quote);}
    if(t.partial)block.append(node('p','',`部分覆盖：${t.gap}`));
    $('association-body').append(block);
  });
}
function renderQuestion(){
  const s=currentState(),p=pool(),q=QUESTIONS.get(s.current);
  $('question-content').hidden=!q;$('empty').hidden=!!q;
  if(!q){
    if(state.view==='review'){renderReviewEmpty();return;}
    const t=TOPICS.get(s.topic);$('empty').replaceChildren(node('h2','',t&&!t.ids.length?'暂无专属原题':'当前筛选下没有题目'),node('p','',t&&!t.ids.length?'该知识点保留在目录中。相关基础入口见上方，专属题数仍为 0。':'可调整项目、频率、搜索词或“只看待巩固”条件。'));
    const b=node('button','','清除当前筛选');b.onclick=()=>changeFilter({scope:'全部简历',module:'all',frequency:'all',search:'',weak:false,topic:''});$('empty').append(b);return;
  }
  $('question').textContent=q.q;
  $('topic-labels').textContent=q.topics.map(id=>`${id} ${TOPICS.get(id).name} · ${TOPICS.get(id).relation}`).join(' / ');
  $('topic-labels').hidden=!q.topics.length;
  const status=state.progress[q.id]?.status;$('question-state').textContent=status==='mastered'?'已掌握':status==='weak'?'待巩固':state.progress[q.id]?.viewed?'已查看答案':'尚未查看';
  $('badges').replaceChildren(node('span','badge',MODULES.get(q.c)),node('span','badge freq-'+q.f,FREQ[q.f]));
  $('question-state').className=status==='mastered'?'badge status-mastered':'';
  renderAssociations(q);
  $('toggle-answer').textContent=s.show?'收起参考答案':'查看参考答案';$('toggle-answer').setAttribute('aria-expanded',String(s.show));
  $('answer').hidden=!s.show;if(s.show)renderAnswer(q);else $('answer').replaceChildren();
  renderCheckin(q);
  renderNavigation(q,p);
}
function renderNavigation(q,p=pool()){
  const s=currentState();
  const i=p.findIndex(x=>x.id===q.id);
  $('previous').disabled=s.mode==='random'?s.random.index===0:i<=0;
  $('next').disabled=s.mode==='sequential'&&i>=0&&i===p.length-1;
  $('next').textContent=i<0?(state.view==='review'&&p.length?'下一道待复习 →':'返回筛选结果 →'):s.mode==='random'?(s.random.index===s.random.order.length-1?'开始下一轮 →':'随机下一题 →'):'下一题 →';
  $('position').textContent=i<0?(state.view==='review'?'已完成本次复习':'已移出当前筛选'):s.mode==='random'?`第 ${s.random.round} 轮 · ${s.random.index+1} / ${s.random.order.length}`:`${i+1} / ${p.length}${state.view==='review'?' · 复习清单':' · 按目录顺序'}`;
}
function renderOverview(){
  const t=TOPICS.get(currentState().topic),box=$('topic-overview');box.replaceChildren();box.hidden=state.view!=='resume'||!t;
  if(box.hidden)return;
  box.append(node('h2','',`${t.id} ${t.name}`),node('span','badge',t.status),node('p','',`${t.ids.length} 道专属/对应原题 · ${t.relation}`));
  if(t.gap)box.append(node('p','',t.gap));
  if(t.prerequisites.length){box.append(node('p','', '相关前置知识（不计为本项专属题）：'));const links=node('div','prereqs');for(const id of t.prerequisites){const target=TOPICS.get(id),b=node('button','',`${id} ${target.name}`);b.onclick=()=>{changeFilter({topic:id,search:'',frequency:'all',weak:false});announce('已进入相关前置知识；原缺口项专属题数仍为 0。');};links.append(b);}box.append(links);}
}
function renderCatalog(){
  const s=currentState();if(state.view!=='resume')return;
  const catalog=$('catalog');catalog.replaceChildren();
  const available=DATA.topics.filter(t=>matchesTopic(t,s));
  $('topic-total').textContent=`${available.length} 个知识点`;$('catalog-top').textContent=`${available.length} 个知识点 · 计数为掌握 / 总题数`;
  $('all-topics').setAttribute('aria-pressed',String(!s.topic));
  const query=s.search.trim().toLocaleLowerCase();
  for(const category of DATA.categories){
    const topics=available.filter(t=>t.category===category&&(!query||`${t.id} ${t.name} ${category}`.toLocaleLowerCase().includes(query)||t.ids.some(id=>includesSearch(QUESTIONS.get(id),s))));
    if(!topics.length)continue;
    const group=node('details','category');group.dataset.category=category;group.open=s.opened.includes(category)||topics.some(t=>t.id===s.topic)||!!query;
    const allids=[...new Set(topics.flatMap(t=>t.ids))],mastered=allids.filter(id=>state.progress[id]?.status==='mastered').length;
    const summary=node('summary','',category);summary.append(node('span','cat-count',`${mastered} / ${allids.length} 题 · ${topics.length} 个知识点`));group.append(summary);
    group.addEventListener('toggle',()=>{const set=new Set(s.opened);if(group.open)set.add(category);else set.delete(category);s.opened=[...set];save();});
    for(const t of topics){const b=node('button','topic-button');b.dataset.topic=t.id;b.setAttribute('aria-pressed',String(s.topic===t.id));b.append(node('span','topic-code',t.id),document.createTextNode(t.name));
      const mastered=t.ids.filter(id=>state.progress[id]?.status==='mastered').length;
      const filtered=t.ids.filter(id=>eligible(QUESTIONS.get(id),s,{ignoreTopic:true})).length;
      b.append(node('small','',t.ids.length?`${mastered} / ${t.ids.length} 已掌握 · 当前 ${filtered} 题${t.partial?' · 部分覆盖':''}`:'暂无专属原题 · 未覆盖'));
      b.onclick=()=>{changeFilter({topic:t.id,current:null});if(matchMedia('(max-width:720px)').matches)$('catalog-panel').open=false;($('question-content').hidden?$('main'):$('question')).focus({preventScroll:true});};group.append(b);}
    catalog.append(group);
  }
  if(!catalog.childElementCount)catalog.append(node('p','catalog-empty','没有匹配的知识点。可清除搜索词。'));
}
function renderStats(){
  const p=pool(),ids=p.map(q=>q.id),viewed=ids.filter(id=>state.progress[id]?.viewed).length,mastered=ids.filter(id=>state.progress[id]?.status==='mastered').length;
  $('pool-info').textContent=`当前 ${p.length} 道去重原题`;
  $('stats').replaceChildren(node('span','',`当前范围：已查看 ${viewed} · 已掌握 ${mastered} · 共 ${ids.length} 题`),node('span','',`今日主动查看 ${(state.daily[day()]||[]).length} 题 · 已打卡 ${ReviewModel.onDay(state.checkins,day()).length} 题`));
}
function render(){
  const s=currentState();$('workspace').classList.toggle('all',state.view==='all');$('catalog-panel').hidden=state.view!=='resume';$('scopes').hidden=state.view!=='resume';$('module-panel').hidden=state.view!=='all';
  $('learning-filters').hidden=state.view==='review';$('learning-toolbar').hidden=state.view==='review';
  $('review-panel').hidden=state.view!=='review';$('review-sidebar').hidden=state.view!=='review';
  document.querySelectorAll('[data-view]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.view===state.view)));
  document.querySelectorAll('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===s.mode)));
  document.querySelectorAll('[data-scope]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.scope===s.scope)));
  document.querySelectorAll('[data-module]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.module===s.module)));
  $('module-current').textContent=MODULES.get(s.module)||'全部模块';$('search').value=s.search;$('frequency').value=s.frequency;$('weak-only').checked=s.weak;
  if(state.view==='review')alignReviewPage();
  renderOverview();renderQuestion();renderCatalog();renderStats();renderReminder();renderReviewPanel();
}
for(const scope of ['全部简历','质管平台','CoreCoder','协同优化平台','基础技能']){const b=node('button','',scope);b.dataset.scope=scope;b.onclick=()=>changeFilter({scope,topic:'',current:null});$('scopes').append(b);}
for(const [id,label] of [['all','全部模块'],...DATA.modules]){const b=node('button','',label);b.dataset.module=id;b.onclick=()=>changeFilter({module:id,current:null});$('modules').append(b);}
document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>switchView(b.dataset.view));
document.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>changeFilter({mode:b.dataset.mode}));
$('frequency').onchange=e=>changeFilter({frequency:e.target.value});$('weak-only').onchange=e=>changeFilter({weak:e.target.checked});
let searchTimer;$('search').oninput=e=>{clearTimeout(searchTimer);const value=e.target.value;searchTimer=setTimeout(()=>changeFilter({search:value,current:null}),120);};
$('all-topics').onclick=()=>changeFilter({topic:'',current:null});$('toggle-answer').onclick=viewAnswer;
function navigate(delta){const before=currentState().current;ensurePosition();if(before!==currentState().current){save();render();return;}go(delta);}
$('previous').onclick=()=>navigate(-1);$('next').onclick=()=>navigate(1);
document.addEventListener('keydown',e=>{if(e.altKey&&!e.ctrlKey&&!e.metaKey){if(e.key==='ArrowRight'){e.preventDefault();$('next').click();}else if(e.key==='ArrowLeft'){e.preventDefault();$('previous').click();}else if(e.key.toLowerCase()==='a'){e.preventDefault();viewAnswer();}}});
const r=DATA.report;
$('audit-content').append(node('p','',`从索引实际解析：${r.actual.categories} 类、${r.actual.topics} 个知识点、${r.actual.questions} 道去重原题、${r.actual.sources} 处索引出处。分类和知识点之间会复用题目，各项计数不能相加当作去重总数。`),node('p','',`全部题库合并后 ${r.allQuestions} 题；${r.ungraded} 题未分级。简历题中 ${r.resumeMissingAnswers} 题的本地出处没有独立答案。${r.zeroTopics.length} 个知识点暂无专属原题，${r.partialTopics.length} 个部分覆盖。定位异常 ${r.relocations.length} 处。`),node('p','', '原文插图保留说明，图片请回原笔记查看；不抓取外部题面与答案。关联为简历范围依据，出题频率沿用本地梳理规则。进度保存在当前浏览器本地，与 HTML 文件位置及浏览器相关。'));
if(DATA.build?.mode==='existing-bank')$('audit-content').append(node('p','',DATA.build.description));
$('catalog-panel').open=!matchMedia('(max-width:720px)').matches;
initReview();ensurePosition();save();render();
