/* D-016 positive browser contracts, using the unchanged coordinator seed copy. */
const fs=require('node:fs'),path=require('node:path'),net=require('node:net');
const {spawn,execFileSync}=require('node:child_process'),assert=require('node:assert/strict');
const app=path.resolve(__dirname,'..'),{chromium,expect}=require('../frontend/node_modules/@playwright/test');
const root=path.resolve(process.argv[2]),seedScript=path.resolve(process.argv[3]);
assert(root.startsWith(path.join(app,'artifacts/2a-implementation')+path.sep)&&!fs.existsSync(root));
assert(seedScript.startsWith(path.join(app,'artifacts/2a-implementation')+path.sep));
fs.mkdirSync(root);const python=path.join(app,'.venv/Scripts/python.exe'),database=path.join(root,'public/study.db');
const env={...process.env,DATABASE_URL:'sqlite:///'+database.replaceAll('\\','/'),IMAGE_ROOT:path.join(root,'public/images'),
  KNOWLEDGE_ENABLED:'1',KNOWLEDGE_TEST_MODE:'1',PYTHONIOENCODING:'utf-8',PYTHONUTF8:'1',PYTHONDONTWRITEBYTECODE:'1',
  NOTES_ROOT:path.resolve(app,'../examples/notes'),NOTES_SYNC_CONFIG:path.join(app,'importer/notes.json'),
  BANK_SNAPSHOT:path.resolve(app,'../examples/bank.json'),RUN_PRIVATE_BASELINE_TESTS:'0',LLM_API_KEY:'',LLM_MODEL:'',LLM_BASE_URL:'http://127.0.0.1:1/v1'};
delete env.PROJECT_LINKS_FILE;
const report={nature:'public/synthetic test_simulation; no human labels',checks:[],errors:[],commands:[],environment:env.DATABASE_URL},traffic=[];
const save=(name,value)=>fs.writeFileSync(path.join(root,name),JSON.stringify(value,null,2)+'\n');
function child(label,args){const started=Date.now();try{const out=execFileSync(python,args,{cwd:app,env,windowsHide:true,encoding:'utf8'});fs.writeFileSync(path.join(root,label+'.stdout.txt'),out);report.commands.push({args,seconds:(Date.now()-started)/1000,exit_code:0});}catch(e){fs.writeFileSync(path.join(root,label+'.stdout.txt'),e.stdout||'');fs.writeFileSync(path.join(root,label+'.stderr.txt'),e.stderr||'');throw e;}}
const check=(name,condition=true)=>{assert(condition,name);report.checks.push(name);};
let server,browser,fd,page;
(async()=>{
  child('prepare',['-B','scripts/verify_review_integration.py','--prepare-only','--target-revision','0010','--output-dir',path.join(root,'public')]);
  child('seed',['-B',seedScript,root]);const seed=JSON.parse(fs.readFileSync(path.join(root,'seed.json'),'utf8'));
  const port=await new Promise(resolve=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>resolve(p));});});
  const base='http://127.0.0.1:'+port;fd=fs.openSync(path.join(root,'server.log'),'w');
  server=spawn(python,['-B','-m','uvicorn','backend.main:app','--host','127.0.0.1','--port',String(port)],{cwd:app,env,stdio:['ignore',fd,fd],windowsHide:true});
  let ready=false;for(let i=0;i<250;i++){try{if((await fetch(base+'/api/health')).ok){ready=true;break;}}catch{}await new Promise(r=>setTimeout(r,100));}assert(ready);
  browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
  page=await browser.newPage({viewport:{width:1440,height:1100}});const pending=[];
  page.on('pageerror',e=>report.errors.push(String(e)));
  page.on('response',r=>{if(r.url().startsWith(base+'/api/knowledge'))pending.push((async()=>{traffic.push({url:r.url(),status:r.status(),request:r.request().postData(),body:await r.json()});})().catch(()=>{}));});
  await page.route('**/*',r=>new URL(r.request().url()).origin===base?r.continue():r.abort());
  const nav=()=>page.getByRole('navigation',{name:'知识关系视图'});
  const shot=async name=>{await page.screenshot({path:path.join(root,name+'.png'),fullPage:true});fs.writeFileSync(path.join(root,name+'.html'),await page.content());};
  const approve=async(row)=>{await row.locator('[data-action="review"]').click();await page.locator('#knowledge-reviewer').fill('公开修复测试模拟员');await page.locator('#knowledge-review-reason').fill('D-016公开合成契约验证，不代表真人标签');await page.locator('#knowledge-review-confirmed').check();await page.getByTestId('submit-review').click();await expect(page.getByTestId('knowledge-review')).toHaveCount(0);};
  const confirmPreview=async()=>{await page.locator('#knowledge-publish-reviewer').fill('公开修复测试模拟员');await page.locator('#knowledge-publish-confirmed').check();const response=page.waitForResponse(r=>r.url().endsWith('/knowledge/publish/confirm'));await page.getByRole('button',{name:'确认发布',exact:true}).click();assert((await response).ok());await expect(page.getByTestId('release-preview')).toHaveCount(0);};
  await page.goto(base);await page.getByRole('navigation',{name:'主导航'}).getByRole('button',{name:'知识关系',exact:true}).click();
  await page.locator('#knowledge-scope').selectOption(seed.scope);await nav().getByRole('button',{name:'已发布关系',exact:true}).click();
  let card=page.locator(`[data-published-relation="${seed.private_edge}"]`);await card.waitFor();
  await expect(card.locator('h3')).toContainText('OLD_TERM_V1');await expect(card.locator('h3')).not.toContainText('NEW_TERM_V2');
  await expect(card).toContainText(seed.original_public_release.release_id);
  const bound=seed.old_private_graph.unavailable[0].bound_endpoints.to;
  await expect(card).toContainText(bound.revision.id);await expect(card).toContainText('领域 fixture-domain');await expect(card).toContainText('别名 无');
  check('private published V1 shows exact bound name/domain/aliases/revision/public base');await shot('01-private-bound-v1');
  await page.locator('#knowledge-scope').selectOption('public');await page.locator(`[data-relation-id="${seed.public_edge}"] [data-action="review"]`).click();
  const panel=page.getByTestId('knowledge-review');await expect(panel.locator('p').first()).toContainText('NEW_TERM_V2');await expect(panel.locator('p').first()).not.toContainText('UNREVIEWED_TERM_V3');
  await expect(panel).toContainText(seed.withdrawal.revision.payload.endpoint_revisions.from);await expect(panel).toContainText(seed.withdrawal.revision.payload.endpoint_revisions.to);
  check('review binds V2 endpoint rather than unreviewed V3');await shot('02-review-bound-v2');
  await page.getByRole('button',{name:'取消审核',exact:true}).click();await page.getByRole('button',{name:'预览发布',exact:true}).click();
  let preview=page.getByTestId('release-preview');let change=preview.locator(`[data-change-id="${seed.public_edge}"]`);
  await expect(change).toContainText('撤回');await expect(change).toContainText(seed.withdrawal.revision.id);
  await expect(change).toContainText('NEW_TERM_V2');
  const response=await page.request.post(base+'/api/knowledge/publish/preview',{data:{scope:'public'}});assert(response.ok());const body=await response.json();save('withdrawal-preview-api.json',body);
  const entry=body.changes.entries.find(x=>x.id===seed.public_edge);assert.equal(entry.action,'withdraw');assert.equal(entry.old_revision_id,seed.preview.changes.entries.find(x=>x.id===seed.public_edge).old_revision_id);assert.equal(entry.before.revision.payload.action,'assert');assert.equal(entry.new_revision_id,seed.withdrawal.revision.id);
  await expect(change).toContainText(entry.old_revision_id);check('withdrawal API and DOM show stable ID and exact old/new revisions/actions');await shot('03-withdrawal-diff');
  await page.getByRole('button',{name:'取消预览',exact:true}).click();await approve(page.locator(`[data-entity-id="${seed.public_node}"]`));
  await page.getByRole('button',{name:'预览发布',exact:true}).click();change=page.getByTestId('release-preview').locator(`[data-change-id="${seed.public_node}"]`);
  await expect(change).toContainText('修订');await expect(change).toContainText('NEW_TERM_V2');await expect(change).toContainText('UNREVIEWED_TERM_V3');check('same identity final revision diff shows both names');await shot('04-same-id-revision');await confirmPreview();
  await nav().getByRole('button',{name:'候选与审核',exact:true}).click();await page.locator(`[data-entity-id="${seed.public_node}"]`).getByRole('button',{name:'编辑修订',exact:true}).click();await page.locator('#knowledge-active').uncheck();await page.getByRole('button',{name:'保存节点候选',exact:true}).click();await expect(page.getByTestId('entity-form')).toHaveCount(0);
  await approve(page.locator(`[data-entity-id="${seed.public_node}"]`));await page.getByRole('button',{name:'预览发布',exact:true}).click();await expect(page.getByTestId('release-preview').locator(`[data-change-id="${seed.public_node}"]`)).toContainText('停用');check('final preview identifies stop action');await confirmPreview();
  await page.locator('#knowledge-scope').selectOption(seed.scope);await nav().getByRole('button',{name:'版本历史',exact:true}).click();await page.locator(`[data-release-id="${seed.private_release.release_id}"]`).getByRole('button',{name:'查看此版本',exact:true}).click();
  card=page.locator(`[data-published-relation="${seed.private_edge}"]`);await expect(card.locator('h3')).toContainText('OLD_TERM_V1');await expect(card).toContainText(bound.revision.id);check('private historical V1 remains exact after public rename and stop');await shot('05-history-after-stop');
  await page.locator('#knowledge-scope').selectOption('public');await nav().getByRole('button',{name:'版本历史',exact:true}).click();await page.locator(`[data-release-id="${seed.original_public_release.release_id}"]`).getByRole('button',{name:'预览回滚',exact:true}).click();
  change=page.getByTestId('release-preview').locator(`[data-change-id="${seed.public_edge}"]`);await expect(change).toContainText('回滚');await expect(change).toContainText('移除');await expect(change).toContainText(seed.withdrawal.revision.id);await expect(change).toContainText('新修订 无');check('rollback final preview identifies removed withdrawn relationship');await shot('06-rollback-remove');
  await Promise.all(pending);check('no page errors',report.errors.length===0);report.status='passed';report.passed=report.checks.length;report.failed=0;report.skipped=0;
})().catch(async e=>{report.status='failed';report.failure=String(e);report.failed=1;console.error(e);if(page)await page.screenshot({path:path.join(root,'failure.png'),fullPage:true}).catch(()=>{});process.exitCode=1;}).finally(async()=>{save('report.json',report);save('api-traffic.json',traffic);if(browser)await browser.close();if(server){server.kill();await new Promise(r=>server.once('exit',r));}if(fd!==undefined)fs.closeSync(fd);console.log(JSON.stringify(report));});
