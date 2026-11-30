/* D-011 real browser regressions. New explicit directories, public DB, no page/store writes. */
const {chromium,expect}=require('../frontend/node_modules/@playwright/test');
const {spawn,execFileSync}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),net=require('node:net'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const app=path.resolve(__dirname,'..'),root=path.resolve(process.argv[2]||''),mode=process.argv[3]||'after',fixtureRoot=path.resolve(process.argv[4]||''),baselineData=process.argv[5]&&path.resolve(process.argv[5]);
assert(root.startsWith(path.join(app,'artifacts/1c')+path.sep)&&!fs.existsSync(root));fs.mkdirSync(root,{recursive:true});
const python=path.join(app,'.venv/Scripts/python.exe'),beforeApp=path.join(fixtureRoot,'baseline-app');
const serverApp=mode==='before'?beforeApp:app;
const report={nature:'public-synthetic',mode,node:process.version,checks:[],cases:{},errors:[]};
const save=(p,obj)=>fs.writeFileSync(p,JSON.stringify(obj,null,2));
const check=(name,actual,want)=>{const passed=JSON.stringify(actual)===JSON.stringify(want);report.checks.push({name,actual,want,passed});console.log(passed?'PASS':'FAIL',name,JSON.stringify(actual));};
async function scenario(name){
 const folder=path.join(root,name),db=path.join(folder,'study.db');
 const env={...process.env,DATABASE_URL:'sqlite:///'+db.replaceAll('\\','/'),IMAGE_ROOT:path.join(folder,'images'),NOTES_ROOT:path.resolve(app,'../examples/notes'),NOTES_SYNC_CONFIG:path.join(app,'importer/notes.json'),BANK_SNAPSHOT:path.resolve(app,'../examples/bank.json'),PYTHONIOENCODING:'utf-8',PYTHONDONTWRITEBYTECODE:'1',PYTHONPATH:serverApp+path.delimiter+app};
 if(baselineData){fs.mkdirSync(folder,{recursive:true});fs.copyFileSync(path.join(baselineData,name,'initial.db'),db)}
 else{
  fs.writeFileSync(path.join(root,name+'-setup.stdout.txt'),execFileSync(python,['-B','scripts/verify_review_integration.py','--prepare-only','--output-dir',folder],{cwd:app,env,windowsHide:true}));
  if(name==='switch')execFileSync(python,['-B',path.join(fixtureRoot,'seed_browser.py'),'switch'],{cwd:serverApp,env,windowsHide:true});
 }
 execFileSync(python,['-B','-c',"import sqlite3,sys; from contextlib import closing; s=sqlite3.connect(sys.argv[1]); t=sqlite3.connect(sys.argv[2]); s.backup(t); t.close(); s.close()",db,path.join(folder,'initial.db')],{cwd:app,env,windowsHide:true});
 save(path.join(folder,'input-manifest.json'),{database:db,baseline:baselineData||null,sha256:crypto.createHash('sha256').update(fs.readFileSync(path.join(baselineData||root,name,'initial.db'))).digest('hex'),serverApp});
 const port=await new Promise(resolve=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>resolve(p))})});
 const base='http://127.0.0.1:'+port,fd=fs.openSync(path.join(folder,'server.log'),'w');
 const server=spawn(python,['-B','-m','uvicorn','backend.main:app','--host','127.0.0.1','--port',String(port)],{cwd:serverApp,env,windowsHide:true,stdio:['ignore',fd,fd]});
 let browser;
 try{
  for(let i=0;i<200;i++){try{if((await fetch(base+'/api/health')).ok)break}catch{};await new Promise(r=>setTimeout(r,100))}
  browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});report.chrome=browser.version();
  const page=await browser.newPage({viewport:{width:1440,height:1100}}),requests=[];
  page.on('pageerror',e=>report.errors.push(String(e)));
  page.on('request',r=>{if(r.url().includes('/api/'))requests.push({method:r.method(),path:new URL(r.url()).pathname,body:r.postData()})});
  const get=async suffix=>{const r=await page.request.get(base+'/api'+suffix);assert(r.ok(),await r.text());return r.json()};
  const store=async()=>page.evaluate(()=>{const p=document.querySelector('#app').__vue_app__.config.globalProperties.$pinia;const r=p._s.get('review'),l=p._s.get('learning');return JSON.parse(JSON.stringify({states:r.states,queues:r.queues,ratingHistory:r.ratingHistory,preferences:l.preferences,pool:l.pool.map(q=>q.id),current:l.current?.id||null,position:l.position}))});
  const snapshot=async label=>{const q=await get('/review/queue?scope=due'),s=await store();const data={apiDue:q.actionable_total,apiPlanned:(await get('/review/queue?scope=planned')).actionable_total,pageRows:await page.locator('.review-list > button').count(),dueButton:await page.locator('.review-heading').innerText(),...s};save(path.join(folder,label+'.json'),data);await page.screenshot({path:path.join(folder,label+'.png'),fullPage:true});return data};
  const enter=async name=>{await page.locator('.app-nav').getByRole('button',{name}).click();await expect(page.locator('.live-notice')).not.toHaveText('正在保存与更新…');};
  const filter=async()=>{await page.getByRole('searchbox').fill('什么');await expect.poll(async()=>(await store()).preferences.review.filters.search).toBe('什么');await expect(page.locator('.live-notice')).not.toHaveText('正在保存与更新…')};
  await page.goto(base);await page.locator('.question-card').waitFor();
  const identity=await page.locator('.question-card').getAttribute('data-question-id');
  if(name==='import'){
   await enter(/复习计划/);await page.locator('.review-overview').waitFor();await filter();await snapshot('initial');
   async function upload(payload,filename){
    await enter('数据管理');await page.locator('.data-page').waitFor();
    await page.locator('.data-page input[accept=".json,application/json"]').setInputFiles({name:filename,mimeType:'application/json',buffer:Buffer.from(JSON.stringify(payload))});
    await page.getByRole('heading',{name:/导入预览/}).waitFor();await page.getByRole('button',{name:'确认导入并合并'}).click();
    await expect(page.getByText('备份导入完成，学习记录已合并。',{exact:true})).toBeVisible();
   }
   const input=baselineData?JSON.parse(fs.readFileSync(path.join(baselineData,'import/input-v1.json'),'utf8')):{format:'interview-study-backup',version:1,state:{progress:{},checkins:{version:1,records:{[identity]:{'2026-11-01':{checked:true,forgotten:false,priorStatus:''}}}},daily:{},preferences:{}}};save(path.join(folder,'input-v1.json'),input);
   const preferences=(await store()).preferences;
   await upload(input,'public-v1.json');await enter(/复习计划/);await page.locator('.review-overview').waitFor();
   const first=await snapshot('after-v1');check('ACC003 v1 import API/page agree without reload',first.pageRows,first.apiDue);check('ACC003 due store matches API',first.queues.due.actionable_total,first.apiDue);check('ACC003 planned store matches API',first.queues.planned.actionable_total,first.apiPlanned);
   const source=path.join(root,'rating-source');const sourceEnv={...env,DATABASE_URL:'sqlite:///'+path.join(source,'study.db').replaceAll('\\','/'),IMAGE_ROOT:path.join(source,'images')};
   if(!baselineData){
    execFileSync(python,['-B','scripts/verify_review_integration.py','--prepare-only','--output-dir',source],{cwd:app,env:sourceEnv,windowsHide:true});
    execFileSync(python,['-B',path.join(fixtureRoot,'seed_browser.py'),'rating',identity],{cwd:serverApp,env:sourceEnv,windowsHide:true});
   }
   const rated=JSON.parse(fs.readFileSync(path.join(baselineData||root,'rating-source/rating-source.json'),'utf8'));save(path.join(folder,'input-v3.json'),rated);await upload(rated,'public-v3.json');
   const loaded=await store(),apiState=await get('/review/'+identity+'/state');
   check('ACC003 previously loaded single state refreshed',loaded.states[identity].counts,apiState.counts);
   await enter('打卡历史');await page.locator('.history-page').waitFor();
   const history=(await get('/review/ratings/history')).items;check('ACC003 rating history visible immediately',await page.locator('[aria-label="四级评分历史"] ol > li').count(),history.length);
   save(path.join(folder,'after-v3-history.json'),{apiHistory:history,loaded,apiState});await page.screenshot({path:path.join(folder,'after-v3-history.png'),fullPage:true});
   check('ACC003 current filters preserved',loaded.preferences.review.filters,preferences.review.filters);
   report.cases.import={identity,afterV1:first,afterV3:loaded};
  }else{
   await enter(/复习计划/);await page.locator('.review-overview').waitFor();await filter();await snapshot('initial-fixed');
   const initialFacts=(await get('/backup/export')).learning.events,filters=(await store()).preferences.review.filters;
   async function toggle(target,label){
    await page.getByRole('button',{name:target==='fsrs'?'预览切换到FSRS':'预览切换到固定间隔'}).click();
    await page.getByLabel('我已核对日期差异及固定计划损失，确认切换策略').check();await page.locator('[data-action="confirm-policy"]').click();
    await expect(page.getByRole('button',{name:target==='fsrs'?'预览切换到固定间隔':'预览切换到FSRS'})).toBeEnabled();
    const snap=await snapshot(label);check('ACC004 '+label+' API/page agree',snap.pageRows,snap.apiDue);check('ACC004 '+label+' pool agrees',snap.pool.length,snap.apiDue);
    check('ACC004 '+label+' position agrees',snap.position.total,snap.pool.length);check('ACC004 '+label+' current membership',snap.current===null||snap.pool.includes(snap.current),true);
    check('ACC004 '+label+' filters retained',snap.preferences.review.filters,filters);
    check('ACC004 '+label+' no extra learning facts',(await get('/backup/export')).learning.events,initialFacts);
    return snap;
   }
   report.cases.switch={fsrs:await toggle('fsrs','after-fsrs'),fixed:await toggle('fixed','after-fixed')};
  }
  await page.waitForTimeout(200);check(name+' no loop requests',requests.filter(r=>r.path.endsWith('/state')).length<25,true);
  save(path.join(folder,'requests.json'),requests);
 }finally{if(browser)await browser.close();server.kill();fs.closeSync(fd)}
}
(async()=>{await scenario('import');await scenario('switch');check('no browser page errors',report.errors,[]);report.status=report.checks.every(c=>c.passed)?'passed':'failed';if(report.status==='failed')process.exitCode=1})().catch(e=>{report.status='error';report.error=String(e.stack||e);console.error(e);process.exitCode=1}).finally(()=>save(path.join(root,'report.json'),report));
