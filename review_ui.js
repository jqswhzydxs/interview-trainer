/* 与现有学习页共用题目、答案和稳定 ID。由 build_bank.py 内嵌。 */
function switchView(view){
  if(!['all','resume','review'].includes(view))return;
  clearTimeout(searchTimer);clearTimeout(initReview.searchTimer);state.view=view;announce('');ensurePosition();save();render();
}
function reviewSnapshot(){
  const date=day(),cache=reviewSnapshot.cache;
  if(cache?.book===state.checkins&&cache.date===date)return cache;
  const entries=Object.keys(state.checkins.records).map(id=>({id,q:QUESTIONS.get(id),info:ReviewModel.summary(state.checkins,id,date)}));
  const planned=entries.filter(e=>e.q&&e.info.count);
  const sort=(a,b)=>a.info.nextDate.localeCompare(b.info.nextDate)||a.q.q.localeCompare(b.q.q,'zh-CN');
  const due=planned.filter(e=>e.info.due).sort(sort);
  reviewSnapshot.cache={book:state.checkins,date,entries,planned:planned.sort(sort),due,
    overdue:due.filter(e=>e.info.overdueDays).length,todayIds:ReviewModel.onDay(state.checkins,date),
    total:entries.reduce((n,e)=>n+e.info.count,0)};
  return reviewSnapshot.cache;
}
function reviewEntries(){
  const s=state.views.review,snapshot=reviewSnapshot();
  let entries=s.tab==='history'?ReviewModel.onDay(state.checkins,s.date).map(id=>({id,q:QUESTIONS.get(id),info:ReviewModel.summary(state.checkins,id,day())})):
    s.tab==='all'?snapshot.planned:snapshot.due;
  entries=entries.filter(e=>{
    if(!e.q)return s.scope==='全部范围'&&s.module==='all'&&(!s.search||e.id.includes(s.search.trim()));
    return (s.scope==='全部范围'||e.q.topics.some(id=>TOPICS.get(id).projects.some(p=>p.name===s.scope)))&&
      (s.module==='all'||e.q.c===s.module)&&includesSearch(e.q,s);
  });
  if(s.tab==='history')entries.sort((a,b)=>(a.q?.q||a.id).localeCompare(b.q?.q||b.id,'zh-CN'));
  return entries;
}
function updateReview(update){
  clearTimeout(initReview.searchTimer);Object.assign(state.views.review,{page:0,current:null,show:false},update);
  announce('');ensurePosition();save();render();
}
function alignReviewPage(){const s=state.views.review,i=reviewEntries().findIndex(e=>e.id===s.current);if(i>=0)s.page=Math.floor(i/8);}
function startDueReview(id){
  Object.assign(state.views.review,{tab:'due',scope:'全部范围',module:'all',search:'',page:0,current:id||null,show:false});
  switchView('review');
  if(currentState().current){$('question').focus({preventScroll:true});$('main').scrollIntoView({block:'start'});}
}
function openReviewItem(id){
  if(!QUESTIONS.has(id))return;
  state.views.review.current=id;state.views.review.show=false;save();render();
  $('question').focus({preventScroll:true});$('main').scrollIntoView({block:'start'});
}
function renderReminder(){
  const s=reviewSnapshot(),count=s.due.length,list=$('reminder-list');list.replaceChildren();
  $('review-due-badge').textContent=count;$('review-due-badge').hidden=!count;
  $('review-reminder').classList.toggle('has-due',!!count);
  $('reminder-title').textContent=count?`今天有 ${count} 道题等你复习`:'今日复习';
  const next=s.planned.filter(e=>!e.info.due).map(e=>e.info.nextDate).sort()[0];
  $('reminder-description').textContent=count?`${day()} · 其中逾期 ${s.overdue} 题 · 今日已打卡 ${s.todayIds.length} 题`:
    s.planned.length?`今天暂无到期题目 · 今日已打卡 ${s.todayIds.length} 题${next?` · 下次复习 ${next}`:''}`:'背完题目后点“今日已背，打卡”，明天开始收到复习提醒。';
  $('start-review').textContent=count?'开始今日复习 →':'查看复习计划 →';
  $('start-review').classList.toggle('primary',!!count);
  s.due.slice(0,3).forEach(e=>{const li=node('li'),b=node('button','reminder-question',e.q.q);b.onclick=()=>startDueReview(e.id);li.append(b,node('span','',e.info.overdueDays?`逾期 ${e.info.overdueDays} 天`:'今日到期'));list.append(li);});
  list.hidden=!count;
}
function renderReviewPanel(){
  if(state.view!=='review')return;
  const s=state.views.review,snapshot=reviewSnapshot();
  $('review-metrics').replaceChildren();
  for(const [label,count,detail] of [['今日待复习',snapshot.due.length,`含逾期 ${snapshot.overdue} 题`],['今日已打卡',snapshot.todayIds.length,'同题同日计一次'],['累计打卡',snapshot.total,`${snapshot.planned.length} 题已加入计划`]]){
    const card=node('div','review-metric');card.append(node('span','',label),node('strong','',String(count)),node('small','',detail));$('review-metrics').append(card);
  }
  document.querySelectorAll('[data-review-tab]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.reviewTab===s.tab)));
  $('review-search').value=s.search;$('review-scope').value=s.scope;$('review-module').value=s.module;
  $('history-controls').hidden=s.tab!=='history';$('history-date').value=s.date;$('history-date').max=day();
  $('history-previous').disabled=s.date<='2000-01-01';$('history-next').disabled=s.date>=day();
  const historyCount=ReviewModel.onDay(state.checkins,s.date).length;
  $('history-total').textContent=`当天共打卡 ${historyCount} 题 · 已记录 ${ReviewModel.dates(state.checkins).length} 个打卡日`;
  const entries=reviewEntries(),pageSize=8,pages=Math.max(1,Math.ceil(entries.length/pageSize));
  s.page=Math.min(Math.max(0,s.page||0),pages-1);
  $('review-list-title').textContent=s.tab==='history'?`${s.date} 的打卡`:s.tab==='all'?'全部复习计划':'今日待复习';
  $('review-list-info').textContent=`当前筛选 ${entries.length} 题${s.tab==='due'?' · 逾期优先':''}`;
  const list=$('review-list');list.replaceChildren();
  const kindNames={first:'首次学习',review:'到期复习',practice:'提前练习',relearn:'重新巩固'};
  entries.slice(s.page*pageSize,(s.page+1)*pageSize).forEach(e=>{
    const b=node('button','review-item');b.dataset.reviewId=e.id;b.setAttribute('aria-pressed',String(s.current===e.id));
    b.append(node('span','',e.q?.q||`题目暂不在当前题库（${e.id}）`));
    const status=s.tab==='history'?(kindNames[e.info.kinds[s.date]]||'已打卡'):
      e.info.overdueDays?`逾期 ${e.info.overdueDays} 天`:e.info.due?'今日到期':`下次 ${e.info.nextDate}`;
    b.append(node('small','',`${status} · 累计 ${e.info.count} 次`));
    b.disabled=!e.q;b.onclick=()=>openReviewItem(e.id);list.append(b);
  });
  if(!entries.length)list.append(node('p','hint',s.tab==='history'?'这一天没有匹配的打卡记录。':'当前清单没有匹配题目。'));
  const pagination=$('review-pagination');pagination.replaceChildren();pagination.hidden=pages<=1;
  if(pages>1){const prev=node('button','','上一页'),next=node('button','','下一页');prev.disabled=s.page===0;next.disabled=s.page===pages-1;
    prev.onclick=()=>{s.page--;save();renderReviewPanel();};next.onclick=()=>{s.page++;save();renderReviewPanel();};
    pagination.append(prev,node('span','',`${s.page+1}/${pages}`),next);
  }
}
function renderReviewEmpty(){
  const s=state.views.review,hasFilter=s.scope!=='全部范围'||s.module!=='all'||!!s.search;
  const orphanOnly=s.tab==='history'&&ReviewModel.onDay(state.checkins,s.date).length>0&&!hasFilter;
  const noPlan=!reviewSnapshot().planned.length;
  const title=hasFilter?'当前筛选下没有复习题目':orphanOnly?'这些题目暂不在当前题库':s.tab==='history'?'这一天还没有打卡记录':s.tab==='all'||noPlan?'从第一道题开始积累':'今天的到期复习已完成';
  const description=hasFilter?'可调整范围、模块或搜索词。':orphanOnly?'原打卡记录已保留；题目重新收录后可以继续打开。':s.tab==='history'?'可以切换日期查看其他打卡记录。':s.tab==='all'||noPlan?'在题库中背完一道题并打卡，它就会加入复习计划。':'背新题或提前练习都可以继续，查看答案不会自动打卡。';
  $('empty').replaceChildren(node('h2','',title),node('p','',description));
  const b=node('button','',hasFilter?'清除复习筛选':'去题库学习');b.onclick=()=>hasFilter?updateReview({scope:'全部范围',module:'all',search:''}):switchView('resume');$('empty').append(b);
}
function checkinActions(id,compact=false){
  const info=ReviewModel.summary(state.checkins,id,day()),group=node('div','checkin-actions');
  const checked=node('button',info.checkedToday?'':'primary',info.checkedToday?'今日已打卡':state.view==='review'&&info.due?'记住了，今日打卡':'今日已背，打卡');
  checked.dataset.checkinAction='checkin';if(!compact)checked.id='checkin';checked.disabled=info.checkedToday;checked.onclick=()=>performCheckin(id);group.append(checked);
  if(info.checkedToday){const undo=node('button','quiet-button','撤销今日打卡');undo.dataset.checkinAction='undo';if(!compact)undo.id='undo-checkin';undo.onclick=()=>undoTodayCheckin(id);group.append(undo);}
  if(state.view==='review'&&info.count){
    const forgot=node('button','quiet-button',info.forgottenToday?'已安排明天重新巩固':'没记住，明日再复习');forgot.dataset.checkinAction='forgot';if(!compact)forgot.id='forgot';forgot.disabled=info.forgottenToday;forgot.onclick=()=>forgetToday(id);group.append(forgot);
    if(info.forgottenToday){const undo=node('button','quiet-button','撤销本次忘记');undo.dataset.checkinAction='undo-forgot';if(!compact)undo.id='undo-forgot';undo.onclick=()=>undoTodayForget(id);group.append(undo);}
  }
  return group;
}
function renderCheckin(q){
  const s=ReviewModel.summary(state.checkins,q.id,day()),box=$('checkin-box');box.replaceChildren();
  const meta=node('div','checkin-meta');meta.append(node('strong','',`累计打卡 ${s.count} 次`),node('span','',s.lastDate?`最近 ${s.lastDate}`:'尚未打卡'),node('span','',s.nextDate?`下次复习 ${s.nextDate}`:'首次打卡后，明天开始复习'));
  box.append(meta,checkinActions(q.id));
  if(s.count){const stage=node('div','review-stage');stage.setAttribute('role','img');stage.setAttribute('aria-label',`当前复习间隔 ${ReviewModel.INTERVALS[s.stage]} 天，第 ${s.stage+1} 阶段，共 6 阶段`);
    ReviewModel.INTERVALS.forEach((n,i)=>{const segment=node('span',i<=s.stage?'reached':'',`${n}天`);stage.append(segment);});box.append(stage);
  }
  const bottom=$('answer').querySelector('.answer-review-actions');if(bottom)bottom.replaceChildren(node('span','hint',`累计打卡 ${s.count} 次`),checkinActions(q.id,true));
}
function loadLatestCheckins(){
  // 写入前读取同一浏览器其他页面的最新记录，避免覆盖另一个页面的打卡。
  if(!$('storage-error').hidden)return;
  try{const raw=localStorage.getItem(CHECKIN_STORAGE_KEY),latest=raw===null?JSON.parse(localStorage.getItem(STORAGE_KEY)||'null')?.checkins:JSON.parse(raw);if(latest?.version===1)state.checkins=ReviewModel.normalize(latest);}catch(e){storageError();}
}
function refreshReviewState(message,focusAction,persist=true){
  if(persist)save();const q=QUESTIONS.get(currentState().current);
  if(q){renderCheckin(q);renderNavigation(q);const status=state.progress[q.id]?.status;
    $('question-state').textContent=status==='mastered'?'已掌握':status==='weak'?'待巩固':state.progress[q.id]?.viewed?'已查看答案':'尚未查看';
    $('question-state').className=status==='mastered'?'badge status-mastered':'';
  }
  renderStats();renderReminder();renderReviewPanel();renderCatalog();
  if(message)announce(message);
  if(focusAction){const target=document.querySelector(`#checkin-box [data-checkin-action="${focusAction}"]:not(:disabled)`);(target||$('checkin-box')).focus({preventScroll:true});}
}
function performCheckin(id){
  if(!QUESTIONS.has(id))return;loadLatestCheckins();
  const result=ReviewModel.checkin(state.checkins,id,day());if(!result.changed){refreshReviewState('今天已经为这道题打过卡了。');return;}
  state.checkins=result.book;const s=ReviewModel.summary(state.checkins,id,day());
  refreshReviewState(`打卡成功，累计 ${s.count} 次。${s.kinds[day()]==='practice'?'本次为提前练习，原定复习日期保持不变。':''}下次复习：${s.nextDate}。`,'undo');
}
function undoTodayCheckin(id){
  loadLatestCheckins();const result=ReviewModel.undoCheckin(state.checkins,id,day());state.checkins=result.book;
  refreshReviewState('已撤销今天这道题的打卡，累计次数和复习安排已恢复。','checkin');
}
function forgetToday(id){
  loadLatestCheckins();const prior=state.progress[id]?.status||'',result=ReviewModel.forget(state.checkins,id,day(),prior);
  if(!result.changed)return;state.checkins=result.book;state.progress[id]={...state.progress[id],status:'weak'};
  refreshReviewState('已加入待巩固，明天重新复习。本次“没记住”不计成功打卡。','undo-forgot');
}
function undoTodayForget(id){
  loadLatestCheckins();const prior=state.checkins.records[id]?.[day()]?.priorStatus;
  const result=ReviewModel.undoForget(state.checkins,id,day());if(!result.changed)return;
  state.checkins=result.book;
  if(state.progress[id]?.status==='weak'){
    if(prior)state.progress[id].status=prior;else delete state.progress[id].status;
  }
  refreshReviewState('已撤销本次忘记，复习安排已恢复。','forgot');
}
function exportLearning(){
  const backup={format:'interview-notebook-backup',version:1,exportedAt:new Date().toISOString(),state};
  const url=URL.createObjectURL(new Blob([JSON.stringify(backup,null,2)],{type:'application/json'}));
  const a=node('a');a.href=url;a.download=`面试学习记录-${day()}.json`;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),10000);
  announce('学习记录已导出，可用“导入并合并”迁移到其他浏览器。');
}
function mergeLearningBackup(backup){
  if(backup?.format!=='interview-notebook-backup'||backup.version!==1||!backup.state||backup.state.checkins?.version!==1||!backup.state.checkins.records||typeof backup.state.checkins.records!=='object'||Array.isArray(backup.state.checkins.records))throw Error('文件格式不正确，请选择本页面导出的学习记录 JSON。');
  const incoming=backup.state,book=ReviewModel.merge(state.checkins,incoming.checkins);
  const progress={...state.progress},daily={...state.daily};
  if(incoming.progress&&typeof incoming.progress==='object')for(const [id,p] of Object.entries(incoming.progress)){
    if(!/^q-[a-zA-Z0-9-]{1,80}$/.test(id)||!p||typeof p!=='object')continue;
    const prior=progress[id]||{},status=['weak','mastered'].includes(prior.status)?prior.status:['weak','mastered'].includes(p.status)?p.status:undefined;
    progress[id]={...prior,viewed:prior.viewed===true||p.viewed===true};if(status)progress[id].status=status;
  }
  if(incoming.daily&&typeof incoming.daily==='object')for(const [date,ids] of Object.entries(incoming.daily)){
    if(!ReviewModel.validDay(date)||!Array.isArray(ids))continue;
    daily[date]=[...new Set([...(Array.isArray(daily[date])?daily[date]:[]),...ids.filter(id=>typeof id==='string'&&/^q-[a-zA-Z0-9-]{1,80}$/.test(id))])];
  }
  state.checkins=book;state.progress=progress;state.daily=daily;
}
function initReview(){
  const s=state.views.review;s.mode='sequential';s.tab=['due','all','history'].includes(s.tab)?s.tab:'due';
  if(!ReviewModel.validDay(s.date)||s.date>day())s.date=day();
  $('checkin-box').tabIndex=-1;
  $('start-review').onclick=()=>startDueReview();
  document.querySelectorAll('[data-review-tab]').forEach(b=>b.onclick=()=>updateReview({tab:b.dataset.reviewTab}));
  for(const [value,label] of [['全部范围','全部范围'],...['质管平台','CoreCoder','协同优化平台','基础技能'].map(x=>[x,x])]){
    const option=node('option','',label);option.value=value;$('review-scope').append(option);
  }
  for(const [value,label] of [['all','全部模块'],...DATA.modules]){const option=node('option','',label);option.value=value;$('review-module').append(option);}
  $('review-scope').onchange=e=>updateReview({scope:e.target.value});$('review-module').onchange=e=>updateReview({module:e.target.value});
  $('review-search').oninput=e=>{clearTimeout(initReview.searchTimer);const value=e.target.value;initReview.searchTimer=setTimeout(()=>updateReview({search:value}),120);};
  $('history-date').onchange=e=>{const date=e.target.value;if(ReviewModel.validDay(date)&&date<=day())updateReview({date});else{$('history-date').value=s.date;announce('请选择今天或过去的有效日期。');}};
  $('history-previous').onclick=()=>updateReview({date:ReviewModel.addDays(s.date,-1)});
  $('history-next').onclick=()=>{if(s.date<day())updateReview({date:ReviewModel.addDays(s.date,1)});};
  $('history-today').onclick=()=>updateReview({date:day()});
  $('export-learning').onclick=exportLearning;$('import-learning').onclick=()=>$('import-file').click();
  $('import-file').onchange=async e=>{
    const file=e.target.files?.[0];if(!file)return;
    try{const backup=JSON.parse(await file.text());loadLatestCheckins();mergeLearningBackup(backup);ensurePosition();save();render();announce('已合并学习记录；同题同日不重复计数，当前筛选保持不变。');}
    catch(error){announce(error instanceof SyntaxError?'文件不是有效 JSON，现有记录未改动。':error.message);}
    e.target.value='';
  };
  initReview.lastDay=day();
  const refreshDate=()=>{loadLatestCheckins();initReview.lastDay=day();refreshReviewState(undefined,undefined,false);};
  window.addEventListener('focus',refreshDate);document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshDate();});
  setInterval(()=>{if(initReview.lastDay!==day())refreshDate();},30000);
  window.addEventListener('storage',e=>{if(e.key===CHECKIN_STORAGE_KEY&&e.newValue){try{state.checkins=ReviewModel.normalize(JSON.parse(e.newValue));refreshReviewState(undefined,undefined,false);}catch(error){/* 保留当前内存状态，允许导出 */}}});
}
