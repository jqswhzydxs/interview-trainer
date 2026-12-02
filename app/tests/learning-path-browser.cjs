/* Installed Chrome, explicit disposable source/data copy; no real reviews. */
const { chromium, expect } = require('../frontend/node_modules/@playwright/test');
const { spawn, execFileSync } = require('node:child_process');
const fs = require('node:fs'), path = require('node:path'), net = require('node:net');
const assert = require('node:assert/strict');
const app = path.resolve(__dirname, '..'), allowed = path.join(app, 'artifacts/2b-implementation');
fs.mkdirSync(allowed, { recursive: true });
const run = path.resolve(process.argv[2] || ''), python = process.argv[3];
assert(path.dirname(run) === fs.realpathSync(allowed) && !fs.existsSync(run), 'NEW explicit isolated browser directory');
assert(python && fs.existsSync(python), 'Existing Python interpreter must be explicitly supplied');
assert(process.env.LEARNING_PATH_CURSOR_SECRET && process.env.LEARNING_PATH_KEY_ID, 'Child-only signing configuration required');
fs.mkdirSync(run);
const inside = relative => { const result = path.resolve(run, relative); assert(result.startsWith(run+path.sep)); return result; };
const data = inside('public');
const env = { ...process.env, DATABASE_URL: 'sqlite:///'+path.join(data,'study.db').replaceAll('\\','/'),
  IMAGE_ROOT: path.join(data,'images'), KNOWLEDGE_TEST_MODE: '1', KNOWLEDGE_ENABLED: '1', LEARNING_PATH_ENABLED: '1' };
const report = { nature: 'public/fictional engineering simulation; not real graph publication',
  real_learning_effect: 'not measured', private_real_data: false, external_model_calls: false,
  signing: { key_id: env.LEARNING_PATH_KEY_ID, method: 'random token_hex(32), inherited child environment only; secret never archived' },
  checks: [], errors: [], screenshots: [], externalRequests: [], api: [] };
const save = (name, value) => fs.writeFileSync(inside(name), JSON.stringify(value,null,2)+'\n');
const check = (name, condition=true) => { assert(condition,name); report.checks.push(name); console.log('PASS',name); };
const sha = value => require('node:crypto').createHash('sha256').update(value).digest('hex');
const sanitize = value => Array.isArray(value) ? value.map(sanitize) : value && typeof value === 'object'
  ? Object.fromEntries(Object.entries(value).map(([k,v]) => [k, ['cursor','next_cursor','preview'].includes(k) && typeof v === 'string' ? {sha256:sha(v),redacted:true} : sanitize(v)])) : value;
let server, browser, log, page;
const tasks=[];
async function audit(name) {
  const output = execFileSync(python,['-B','-c',
    'import json,sqlite3,hashlib,os; from pathlib import Path; p=Path(os.environ["DATABASE_URL"][10:]).resolve(); assert p.is_relative_to(Path(os.environ["IMAGE_ROOT"]).resolve().parent); c=sqlite3.connect(p.as_uri()+"?mode=ro",uri=True); ts=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type=\'table\' AND name NOT LIKE \'sqlite_%\'")]; out={};\nfor t in ts:\n rows=c.execute(\'SELECT * FROM "\'+t+\'"\').fetchall(); out[t]={"rows":len(rows),"sha256":hashlib.sha256(json.dumps(sorted(json.dumps(r,default=str) for r in rows)).encode()).hexdigest()}\nprint(json.dumps(out)); c.close()',
  ],{cwd:app,env,encoding:'utf8',windowsHide:true});
  const value=JSON.parse(output);save(name,value);return value;
}
(async()=>{
  fs.writeFileSync(inside('build.log'),execFileSync(process.execPath,['frontend/node_modules/vite/bin/vite.js','build','frontend','--config='+path.join(app,'frontend/vite.config.ts')],{cwd:app,env,encoding:'utf8',windowsHide:true}));
  fs.writeFileSync(inside('setup.log'),execFileSync(python,['-B','tests/prepare_learning_path_browser.py',data],{cwd:app,env,encoding:'utf8',windowsHide:true}));
  const prepared=JSON.parse(fs.readFileSync(path.join(data,'prepared.json'),'utf8'));
  check('Fresh 0011 fictional data is explicitly isolated',prepared.schema_head==='0011');
  const port=await new Promise(resolve=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>resolve(p));});});
  const base='http://127.0.0.1:'+port;
  report.environment={DATABASE_URL:env.DATABASE_URL,IMAGE_ROOT:env.IMAGE_ROOT,NOTES_ROOT:env.NOTES_ROOT,
    NOTES_SYNC_CONFIG:env.NOTES_SYNC_CONFIG,BANK_SNAPSHOT:env.BANK_SNAPSHOT,origin:base};
  log=fs.openSync(inside('server.log'),'w');
  server=spawn(python,['-B','-m','uvicorn','backend.main:app','--host','127.0.0.1','--port',String(port)],{cwd:app,env,windowsHide:true,stdio:['ignore',log,log]});
  let ready=false;
  for(let i=0;i<300;i++) {try {if((await fetch(base+'/api/health')).ok){ready=true;break;}}catch{} if(server.exitCode!==null)throw Error('Server exited');await new Promise(r=>setTimeout(r,100));}
  assert(ready,'Isolated server starts');
  const executablePath=process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe';
  browser=await chromium.launch({executablePath,headless:true});
  report.browser={executablePath,version:browser.version()};
  page=await browser.newPage({viewport:{width:1440,height:1050}});page.setDefaultTimeout(15000);
  page.on('pageerror',error=>report.errors.push(String(error)));
  await page.route('**/*',route=>{if(new URL(route.request().url()).origin===base)return route.continue();report.externalRequests.push(route.request().url());return route.abort();});
  page.on('response',response=>{if(new URL(response.url()).pathname.startsWith('/api/learning-path'))tasks.push((async()=>{
    let value;try{value=await response.json();}catch{}
    report.api.push({path:new URL(response.url()).pathname,status:response.status(),method:response.request().method(),body:sanitize(value),cache_control:response.headers()['cache-control']});
  })());});
  const button=name=>page.getByRole('button',{name,exact:true});
  const nav=()=>page.getByRole('navigation',{name:'主导航'}).getByRole('button',{name:'学习路径',exact:true});
  const post=async(url,body)=>{const r=await page.request.post(base+'/api'+url,{data:body});assert(r.ok(),url+': '+await r.text());return r.json();};
  const screenshot=async(name)=>{await page.screenshot({path:inside(name+'.png'),fullPage:true});report.screenshots.push(name+'.png');};
  const compute=async()=>{const pending=page.waitForResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname==='/api/learning-path/compute');await button('生成 / 刷新路径').click();const r=await pending;assert(r.ok(),await r.text());await expect(button('生成 / 刷新路径')).toBeEnabled();return r.json();};
  await page.goto(base);await nav().click();await expect(page.locator('#path-goal')).toBeEnabled();
  await page.locator('#path-goal').selectOption(prepared.public_goal.id);
  const before=await audit('before-path-read.json'), first=await compute(), after=await audit('after-path-read.json');
  assert.deepEqual(before,after);check('Path API/page read changes no database table');
  assert.deepEqual(first.path_ids,[prepared.knowledge_ids[0],prepared.knowledge_ids[2]]);
  assert.deepEqual(first.steps[1].blocked_by,[prepared.knowledge_ids[0]]);
  assert.equal(first.steps[1].executable_now,false);
  assert(first.ready_annotations.some(r=>r.id===prepared.knowledge_ids[1]&&r.blocked_by.includes(prepared.knowledge_ids[0])));
  check('Unknown A blocks weak C through omitted ready B, preserving original reason DAG');
  await screenshot('public-before-practice');
  const request={scope:'public',goal_id:prepared.public_goal.id,goal_revision_id:prepared.public_goal.current_revision.id,page_size:1};
  const p1=await post('/learning-path/compute',request),p2=await post('/learning-path/compute',{...request,cursor:p1.next_cursor});
  const repeated=await post('/learning-path/compute',{...request,cursor:p1.next_cursor});
  assert.deepEqual([...p1.path_ids,...p2.path_ids],first.path_ids);assert.deepEqual(p2.path_ids,repeated.path_ids);
  check('Real server signed two-page continuation/retry has no duplicates or omissions');
  const open=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/learning-path/open/validate');
  await page.locator('[data-step-id="'+prepared.knowledge_ids[0]+'"]').getByRole('button',{name:'打开题目练习',exact:true}).click();
  assert((await open).ok());await expect(page.locator('.question-card')).toHaveAttribute('data-question-id',prepared.public_question_ids[0]);
  const rated=page.waitForResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname.endsWith('/ratings'));
  await page.locator('[data-rating="3"]').click();assert((await rated).ok());
  await expect(page.getByText('今日评分：一般',{exact:true})).toBeVisible();
  await nav().click();await expect(button('生成 / 刷新路径')).toBeEnabled();const progressed=await compute();
  assert.deepEqual(progressed.path_ids,[prepared.knowledge_ids[2]]);assert.equal(progressed.steps[0].executable_now,true);
  check('Actual Chrome feedback supplies third qualifying day; regenerated C becomes executable');
  await screenshot('public-after-practice');
  // Explicitly chosen fixed switch for this isolated demonstration only.
  const caps=await (await page.request.get(base+'/api/review/capabilities')).json(), profile=caps.profiles.fixed;
  const pp=await post('/review/policy/preview',{target_profile_id:profile.id,target_profile_hash:profile.config_hash,expected_policy_revision:caps.policy.policy_revision});
  await post('/review/policy/confirm',{request_key:require('node:crypto').randomUUID(),preview_token:pp.preview_token,preview_digest:pp.preview_digest,ack_loss_digest:pp.loss_digest});
  const fixed=await compute();assert.equal(fixed.progress_mode,'diagnostic_only');assert.equal(fixed.steps[0].can_produce_new_qualified_rating,false);
  await expect(page.getByText(/当前固定间隔模式不记录四级评分/)).toBeVisible();check('Fixed mode explicitly remains limited; no automatic policy switch');
  // Save, revise/archive, and delete a new goal entirely through real UI.
  await button('新建目标').click();await page.locator('#path-role').fill('Chrome手动目标（合成）');
  await page.locator('#path-reference').fill('isolated-browser-v1');
  await page.locator('#path-required-'+prepared.requirement_id).selectOption('must');
  await page.getByLabel('我选择按这些已审核来源快照制定学习目标；不据此断言当前在招状态。').check();
  await button('预览目标').click();await expect(page.locator('[data-testid="path-goal-preview"]')).toBeVisible();
  await expect(button('确认保存目标')).toBeDisabled();
  await page.locator('#path-reviewer').fill('浏览器工程模拟');await page.locator('#path-confirmed').check();
  await button('确认保存目标').click();await expect(button('生成 / 刷新路径')).toBeEnabled();
  const newId=await page.locator('#path-goal').inputValue();assert(newId&&newId!==prepared.public_goal.id);
  await button('编辑或更新版本').click();await page.locator('#path-goal-status').selectOption('archived');
  await page.getByLabel('我选择按这些已审核来源快照制定学习目标；不据此断言当前在招状态。').check();
  await button('预览目标').click();await expect(button('确认保存目标')).toBeDisabled();
  await page.locator('#path-reviewer').fill('浏览器工程模拟');await page.locator('#path-confirmed').check();await button('确认保存目标').click();
  await expect(button('编辑或更新版本')).toBeEnabled();
  const archived=await (await page.request.get(base+'/api/learning-path/goals/'+newId+'?scope=public')).json();assert.equal(archived.revision_counter,2);
  check('Goal creation and CAS revision require exact source preview and explicit separate confirmation');
  await button('删除目标').click();await expect(page.getByText(/无限期/)).toBeVisible();await screenshot('goal-delete-retention');
  await page.locator('#path-reviewer').fill('浏览器工程模拟');await page.locator('#path-confirmed').check();await button('确认删除目标').click();
  await expect(button('新建目标')).toBeEnabled();assert.equal((await page.request.get(base+'/api/learning-path/goals/'+newId+'?scope=public')).status(),404);
  check('Deletion UI discloses persistent unlinked key retention and removes goal without recreation');
  await page.locator('#path-scope').selectOption('resume:browser-owner-a');await expect(page.locator('#path-goal')).toBeEnabled();
  await page.locator('#path-goal').selectOption(prepared.private_goal.id);const privateResult=await compute();
  assert.equal(privateResult.steps[0].action,'read_only_gap');assert.equal(privateResult.steps[0].can_open,true);assert.equal(privateResult.steps[0].executable_now,false);
  assert(!JSON.stringify(privateResult).includes(prepared.other_owner_question_id));
  await expect(page.getByText('此私有题暂无独立评分；阅读及公共原题反馈不计入本题掌握证据。')).toBeVisible();
  await screenshot('private-read-only-gap');
  await button('阅读私有题目').click();await expect(page.getByText('A范围合成私有题',{exact:true}).first()).toBeVisible();
  await expect(page.getByText(/从学习路径打开：此私有题仅供阅读/)).toBeVisible();assert.equal(await page.locator('[data-rating]').count(),0);
  check('Private path opens exact owner/question, exposes no independent rating or foreign-owner evidence');
  await screenshot('private-opened-question');
  await nav().click();await expect(page.locator('#path-scope')).toBeEnabled();
  await page.locator('#path-scope').selectOption('public');await expect(page.locator('#path-goal')).toBeEnabled();await page.locator('#path-goal').selectOption(prepared.public_goal.id);await compute();
  // Deliberate current-source failure injection inside this synthetic DB.
  execFileSync(python,['-B','-c','import os; from backend.db import make_engine,writing; from backend.catalog.models import Question; e=make_engine(os.environ["DATABASE_URL"]);\nwith writing(e) as s:\n q=s.get(Question,"'+prepared.public_question_ids[2]+'"); q.active=False; q.state="retired"\ne.dispose()'],{cwd:app,env,windowsHide:true});
  await button('打开题目练习').click();await expect(page.getByRole('alert')).toContainText('旧页面已清除');
  assert.equal(await page.locator('[data-testid="path-results"]').count(),0);check('Current source deletion is rechecked before opening; all stale path pages cleared');
  await page.setViewportSize({width:390,height:844});await screenshot('mobile-path-error');
  check('Mobile path view has no horizontal overflow',await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));
  await Promise.all(tasks);check('No browser JavaScript errors',report.errors.length===0);check('No external network requests',report.externalRequests.length===0);
  assert(report.api.every(r=>r.cache_control==='no-store'));check('Every path API response prohibits browser caching');
  await audit('final-tables.json');report.status='passed';
})().catch(error=>{report.status='failed';report.failure=String(error.stack||error);console.error(report.failure);process.exitCode=1;})
 .finally(async()=>{await Promise.allSettled(tasks);if(browser)await browser.close();if(server){server.kill();await new Promise(r=>{if(server.exitCode!==null)return r();server.once('exit',r);setTimeout(r,5000);});}if(log!==undefined)fs.closeSync(log);save('browser-report.json',report);});
