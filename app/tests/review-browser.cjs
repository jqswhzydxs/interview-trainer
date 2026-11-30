/* Real local Chromium and the built frontend, with a new public-only database. */
const { chromium, expect } = require('../frontend/node_modules/@playwright/test');
const { spawn, execFileSync } = require('node:child_process');
const fs = require('node:fs'), path = require('node:path'), net = require('node:net');
const assert = require('node:assert/strict');
const app = path.resolve(__dirname, '..'), run = path.resolve(process.argv[2] || '');
const allowed = path.join(app, 'artifacts', '1c') + path.sep;
if (!run.startsWith(allowed) || fs.existsSync(run)) throw Error('NEW explicit app/artifacts/1c directory required');
fs.mkdirSync(run, { recursive:true });
const archive = process.argv[3] && path.resolve(process.argv[3]);
if (archive && (!archive.startsWith(allowed) || !fs.existsSync(archive))) throw Error('isolated archive required');
const python = path.join(app,'.venv/Scripts/python.exe'), database=path.join(run,archive?'restored':'public','study.db');
const report = {nature:'public-synthetic', database, checks:[], errors:[], screenshots:[]};
const check=(name, test=true)=>{assert(test,name);report.checks.push(name);console.log('PASS',name)};
let server, browser, log;
(async()=>{
  const setup=execFileSync(python,archive ? ['-c',
    'import sys; from pathlib import Path; from backend.images.full_backup import restore_full; print(restore_full(Path(sys.argv[1]), Path(sys.argv[2])))',
    archive,path.dirname(database)] : ['scripts/verify_review_integration.py','--prepare-only','--output-dir',path.dirname(database)],
    {cwd:app,env:{...process.env,DATABASE_URL:'sqlite:///'+database.replaceAll('\\','/'),PYTHONIOENCODING:'utf-8'},encoding:'utf8'});
  fs.writeFileSync(path.join(run,'setup.log'),setup);
  const port=await new Promise(resolve=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>resolve(p))})});
  const base='http://127.0.0.1:'+port;
  log=fs.openSync(path.join(run,'server.log'),'w');
  server=spawn(python,['-m','uvicorn','backend.main:app','--host','127.0.0.1','--port',String(port)],{cwd:app,stdio:['ignore',log,log],windowsHide:true,
    env:{...process.env,DATABASE_URL:'sqlite:///'+database.replaceAll('\\','/'),IMAGE_ROOT:path.join(path.dirname(database),'images'),
      NOTES_ROOT:path.resolve(app,'../examples/notes'),NOTES_SYNC_CONFIG:path.join(app,'importer/notes.json'),BANK_SNAPSHOT:path.resolve(app,'../examples/bank.json'),PYTHONIOENCODING:'utf-8'}});
  for(let i=0;i<200;i++){try{if((await fetch(base+'/api/health')).ok)break}catch{};await new Promise(r=>setTimeout(r,100));}
  const executablePath=process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
  browser=await chromium.launch({headless:true,executablePath});report.browser={executablePath,version:browser.version()};
  const page=await browser.newPage({viewport:{width:1440,height:1100}});
  page.on('pageerror',e=>report.errors.push(String(e)));
  await page.goto(base);
  const get=async(url)=>{const r=await page.request.get(base+'/api'+url);assert(r.ok(),await r.text());return r.json()};
  if(archive){
    await expect(page.getByRole('heading',{name:'本次完整备份恢复待确认 · 只读模式'})).toBeVisible();
    const before=await get('/backup/export'), context=await get('/review/restore');
    check('restored application exposes persistent pending and no study controls',context.status==='pending'&&await page.locator('.question-card').count()===0);
    check('side-effecting GET is blocked until explicit restore confirmation',(await page.request.get(base+'/api/images/resolve?scope=question:public')).status()===409);
    check('navigation write is blocked until explicit restore confirmation',(await page.request.post(base+'/api/learning/navigate',{data:{filters:{},mode:'sequential'}})).status()===409);
    await page.reload();await expect(page.getByRole('heading',{name:'本次完整备份恢复待确认 · 只读模式'})).toBeVisible();
    const confirm=page.getByRole('button',{name:'确认本次恢复并启用写入'});
    await expect(confirm).toBeDisabled();
    await page.screenshot({path:path.join(run,'restore-pending.png'),fullPage:true});report.screenshots.push('restore-pending.png');
    await page.getByLabel('我已核对本次恢复和复习策略，确认启用写入').check();await confirm.click();
    await page.locator('.question-card').waitFor();
    const after=await get('/backup/export');
    check('explicit confirmation preserves immutable facts and historical command receipts',JSON.stringify(before.learning)===JSON.stringify(after.learning));
    check('source FSRS policy is preserved after explicit confirmation',(await get('/review/policy')).profile_id===context.source_policy.profile_id);
    await page.reload();await page.locator('.question-card').waitFor();
    check('confirmed restoration remains writable after browser reload',(await get('/review/restore')).status==='confirmed');
    check('restored application has no uncaught page errors',report.errors.length===0);
    report.status='passed';return;
  }
  await page.locator('.question-card').waitFor();
  let identity=await page.locator('.question-card').getAttribute('data-question-id');
  check('initialization/navigation creates no learning facts',(await get('/backup/export')).learning.events.length===0);
  const answer=page.getByRole('button',{name:/查看答案|显示答案/}).first();if(await answer.count())await answer.click();
  check('viewing answer never creates a rating',(await get('/backup/export')).learning.events.length===0);
  await page.getByRole('button',{name:/复习计划/}).first().click();
  await page.getByRole('button',{name:'预览切换到FSRS'}).click();
  await page.getByLabel('我已核对日期差异及固定计划损失，确认切换策略').check();
  await page.locator('[data-action="confirm-policy"]').click();
  await expect(page.getByRole('heading',{name:'复习策略：FSRS 自适应复习'})).toBeVisible();
  await page.getByRole('button',{name:'全部题库',exact:true}).click();await page.locator('.rating-panel').waitFor();
  identity=await page.locator('.question-card').getAttribute('data-question-id');
  await page.locator('[data-rating="1"]').click();await expect(page.getByText('今日评分：忘记',{exact:true})).toBeVisible();
  let state=await get('/review/'+identity+'/state');check('first Again is explicit, converted and has a due date',state.active_rating.rating===1&&state.schedule.converted&&!!state.schedule.due_day);
  await page.screenshot({path:path.join(run,'first-again.png'),fullPage:true});report.screenshots.push('first-again.png');
  await page.reload();await page.locator('[data-action="edit-rating"]').waitFor();
  await page.locator('[data-action="edit-rating"]').click();await page.locator('[data-rating="3"]').click();
  await expect(page.getByText('今日评分：一般',{exact:true})).toBeVisible();
  state=await get('/review/'+identity+'/state');check('refresh supplies target identity for replace',state.active_rating.rating===3&&state.counts.effective_rating_days===1&&state.counts.success_days===1);
  await page.locator('[data-action="retract-rating"]').click();await page.locator('[data-rating="1"]').waitFor();
  state=await get('/review/'+identity+'/state');check('all ratings retracted returns unconverted empty plan',state.active_rating===null&&state.schedule.due_day===null&&!state.schedule.converted);
  await page.locator('[data-rating="1"]').click();await expect(page.getByText('今日评分：忘记',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:/复习计划/}).first().click();await page.getByRole('button',{name:'预览切换到固定间隔'}).click();
  await expect(page.getByText(/需要确认的固定计划损失/)).toBeVisible();
  await page.screenshot({path:path.join(run,'fixed-rollback-preview.png'),fullPage:true});report.screenshots.push('fixed-rollback-preview.png');
  await page.getByLabel('我已核对日期差异及固定计划损失，确认切换策略').check();await page.locator('[data-action="confirm-policy"]').click();
  await expect(page.getByRole('heading',{name:'复习策略：固定间隔'})).toBeVisible();
  const payload=await get('/backup/export');fs.writeFileSync(path.join(run,'final-v3.json'),JSON.stringify(payload,null,2));
  check('compatible fixed rollback keeps all rating/retraction facts and switch receipts',payload.version===3&&payload.learning.events.length===5&&payload.learning.commands.filter(c=>c.payload.action==='switch').length===2);
  check('application has no uncaught page errors',report.errors.length===0);
  report.status='passed';
})().catch(e=>{report.status='failed';report.error=String(e.stack||e);console.error(e);process.exitCode=1;}).finally(async()=>{
  if(browser)await browser.close();if(server)server.kill();if(log!==undefined)fs.closeSync(log);
  fs.writeFileSync(path.join(run,'report.json'),JSON.stringify(report,null,2));
});
