/* Real installed Chrome; every write belongs to a new public/synthetic 2A run. */
const { chromium, expect } = require('../frontend/node_modules/@playwright/test');
const { spawn, execFileSync } = require('node:child_process');
const fs = require('node:fs'), path = require('node:path'), net = require('node:net');
const assert = require('node:assert/strict');
const app = path.resolve(__dirname, '..');
const allowed = fs.realpathSync(path.join(app, 'artifacts', '2a-implementation'));
const requested = process.argv[2];
if (!requested) throw Error('Explicit NEW app/artifacts/2a-implementation browser directory required');
const run = path.resolve(requested);
if (!run.startsWith(allowed + path.sep) || fs.existsSync(run) || !fs.realpathSync(path.dirname(run)).startsWith(allowed + path.sep))
  throw Error('A NEW real directory under app/artifacts/2a-implementation is required');
fs.mkdirSync(run);
function inside(relative) {
  const result = path.resolve(run, relative);
  assert(result.startsWith(run + path.sep), 'Every database/image/restore/output path stays inside this browser run');
  return result;
}
const dataRoot = inside('public'), database = inside('public/study.db'), images = inside('public/images'), restore = inside('restore');
const python = path.join(app, '.venv', 'Scripts', 'python.exe');
const env = { ...process.env, DATABASE_URL: 'sqlite:///' + database.replaceAll('\\', '/'), IMAGE_ROOT: images,
  NOTES_ROOT: path.resolve(app, '../examples/notes'), NOTES_SYNC_CONFIG: path.join(app, 'importer/notes.json'),
  BANK_SNAPSHOT: path.resolve(app, '../examples/bank.json'), RUN_PRIVATE_BASELINE_TESTS: '0',
  KNOWLEDGE_TEST_MODE: '1', KNOWLEDGE_ENABLED: '1',
  LLM_API_KEY: '', LLM_MODEL: '', LLM_BASE_URL: 'http://127.0.0.1:1/v1',
  PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1', PYTHONDONTWRITEBYTECODE: '1' };
delete env.PROJECT_LINKS_FILE;
const report = { nature: 'public-and-explicitly-synthetic-only', semantic_accuracy: 'not measured',
  real_human_labels_loaded: false, C01_automatically_published: false, external_model_calls_disabled: true,
  environment: { DATABASE_URL: env.DATABASE_URL, IMAGE_ROOT: images, restore_destination_reserved: restore,
    NOTES_ROOT: env.NOTES_ROOT, NOTES_SYNC_CONFIG: env.NOTES_SYNC_CONFIG, BANK_SNAPSHOT: env.BANK_SNAPSHOT,
    KNOWLEDGE_TEST_MODE: '1', KNOWLEDGE_ENABLED: '1', RUN_PRIVATE_BASELINE_TESTS: '0' },
  checks: [], errors: [], screenshots: [], dialogs: [], comparisons: [], externalRequests: [] };
const save = (name, value) => fs.writeFileSync(inside(name), JSON.stringify(value, null, 2) + '\n');
const check = (name, condition = true) => { assert(condition, name); report.checks.push(name); console.log('PASS', name); };
let server, browser, log, page;
const traffic = [], responseTasks = [];
async function audit(name) {
  const result = execFileSync(python, ['-B', '-c',
    'import hashlib,json,sqlite3,sys; from pathlib import Path; p=Path(sys.argv[1]).resolve(); root=Path(sys.argv[2]).resolve(); assert p.is_relative_to(root); c=sqlite3.connect(p.as_uri()+"?mode=ro",uri=True); tables=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type=\'table\' AND name NOT LIKE \'sqlite_%\'")]; result={};\nfor t in sorted(tables):\n rows=c.execute(\'SELECT * FROM "\'+t.replace(\'"\',\'""\')+\'"\').fetchall(); encoded=sorted(json.dumps(r,ensure_ascii=False,default=lambda v:v.hex() if isinstance(v,bytes) else str(v)) for r in rows); result[t]={"rows":len(rows),"sha256":hashlib.sha256(json.dumps(encoded,ensure_ascii=False).encode()).hexdigest()}\nprint(json.dumps({"tables":result,"integrity":c.execute("PRAGMA integrity_check").fetchone()[0],"foreign_keys":c.execute("PRAGMA foreign_key_check").fetchall()},ensure_ascii=False)); c.close()',
    database, run], { cwd: app, env, encoding: 'utf8', windowsHide: true });
  const value = JSON.parse(result); save(name, value); return value;
}

(async () => {
  const setup = execFileSync(python, ['-B', 'scripts/verify_review_integration.py', '--prepare-only', '--target-revision', '0010', '--output-dir', dataRoot],
    { cwd: app, env, encoding: 'utf8', windowsHide: true });
  fs.writeFileSync(inside('setup.log'), setup);
  const prepared = JSON.parse(fs.readFileSync(path.join(dataRoot, 'prepared.json'), 'utf8'));
  check('setup explicitly prepares a new 0010 database inside this run', prepared.schema_head === '0010' && fs.existsSync(database));
  const port = await new Promise(resolve => { const socket = net.createServer(); socket.listen(0, '127.0.0.1', () => { const port = socket.address().port; socket.close(() => resolve(port)); }); });
  const base = 'http://127.0.0.1:' + port;
  log = fs.openSync(inside('server.log'), 'w');
  server = spawn(python, ['-B', '-m', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1', '--port', String(port)],
    { cwd: app, env, windowsHide: true, stdio: ['ignore', log, log] });
  let ready = false;
  for (let index = 0; index < 300; index++) {
    try { if ((await fetch(base + '/api/health')).ok) { ready = true; break; } } catch {}
    if (server.exitCode !== null) throw Error('Isolated server exited before readiness: ' + server.exitCode);
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  assert(ready, 'Isolated server is healthy');
  const executablePath = process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
  browser = await chromium.launch({ executablePath, headless: true });
  report.browser = { executablePath, version: browser.version() };
  page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
  page.setDefaultTimeout(15000);
  page.on('pageerror', error => report.errors.push(String(error)));
  await page.route('**/*', route => {
    if (new URL(route.request().url()).origin === base) return route.continue();
    report.externalRequests.push(route.request().url()); return route.abort();
  });
  page.on('response', response => {
    const url = new URL(response.url());
    if (url.pathname.startsWith('/api/knowledge') || url.pathname.startsWith('/api/resumes') || url.pathname.startsWith('/api/resume-questions')) {
      responseTasks.push((async () => {
        const item = { method: response.request().method(), path: url.pathname + url.search, status: response.status(), request: response.request().postDataJSON() };
        try { item.response = await response.json(); } catch {}
        traffic.push(item);
      })());
    }
  });
  const get = async url => { const response = await page.request.get(base + '/api' + url); assert(response.ok(), url + ': ' + await response.text()); return response.json(); };
  const scopeQuery = scope => '?scope=' + encodeURIComponent(scope);
  const candidates = (scope = 'public') => get('/knowledge/candidates' + scopeQuery(scope));
  const graph = (scope = 'public') => get('/knowledge' + scopeQuery(scope));
  const screenshot = async name => { await page.screenshot({ path: inside(name + '.png'), fullPage: true }); report.screenshots.push(name + '.png'); fs.writeFileSync(inside(name + '.html'), await page.content()); };
  const nav = name => page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name, exact: true });
  const button = name => page.getByRole('button', { name, exact: true });
  async function submit(buttonName, suffix) {
    const response = page.waitForResponse(response => response.request().method() === 'POST' && new URL(response.url()).pathname.endsWith(suffix));
    await button(buttonName).click();
    const result = await response; const body = await result.json();
    assert(result.ok(), buttonName + ': ' + JSON.stringify(body));
    await expect(button('刷新')).toBeEnabled();
    return body;
  }
  async function createEntity(kind, name, external) {
    await button('新增节点').click();
    await page.locator('#knowledge-kind').selectOption(kind);
    if (external) await page.locator('#knowledge-external').selectOption(external);
    await page.locator('#knowledge-name').fill(name);
    await page.locator('#knowledge-domain').fill('浏览器合成工程样本');
    if (!external) { await page.locator('#knowledge-reference').fill('browser-synthetic-fixture §1'); await page.locator('#knowledge-evidence').fill('显式合成工程测试依据；不代表真实人工知识关系标签。'); }
    return submit('保存节点候选', '/entities');
  }
  async function reviewItem(kind, item) {
    await page.locator(`[data-${kind}-id="${item.id}"] [data-action="review"]`).click();
    await expect(page.locator('[data-testid="knowledge-review"]')).toContainText(item.revision.hash);
    await expect(page.locator('#knowledge-reviewer')).toHaveValue('测试模拟审核人');
    await page.locator('#knowledge-review-reason').fill('显式合成工程审核，仅验证精确修订和发布流程。');
    await expect(page.locator('[data-testid="submit-review"]')).toBeDisabled();
    if (!report.screenshots.includes('00-exact-review.png')) await screenshot('00-exact-review');
    await page.locator('#knowledge-review-confirmed').check();
    const result = await submit('提交审核', '/reviews');
    check('review records test_simulation for exact revision ' + item.revision.id, result.actor_kind === 'test_simulation');
    return result;
  }
  async function publish(rollbackId) {
    if (rollbackId) {
      await button('版本历史').click();
      await page.locator(`[data-release-id="${rollbackId}"]`).getByRole('button', { name: '预览回滚', exact: true }).click();
    } else await button('预览发布').click();
    await expect(page.locator('[data-testid="release-preview"]')).toBeVisible();
    const confirm = button(rollbackId ? '确认回滚' : '确认发布');
    await expect(confirm).toBeDisabled();
    if (!report.screenshots.includes('01-release-preview.png')) await screenshot('01-release-preview');
    await page.locator('#knowledge-publish-confirmed').check();
    const response = await submit(rollbackId ? '确认回滚' : '确认发布', rollbackId ? '/rollback' : '/confirm');
    check('release confirmation returns explicit mode ' + response.mode, response.mode === (rollbackId ? 'rollback' : 'publish'));
    return response.release_id;
  }
  async function comparePublished(label, scope = 'public') {
    await button('已发布关系').click();
    const value = await graph(scope);
    const dom = await page.locator('[data-published-relation]').count();
    check(label + ': API and DOM relation counts agree', dom === value.relations.length + value.unavailable.length);
    report.comparisons.push({ label, scope, api_usable: value.relations.length, api_unavailable: value.unavailable.length, dom });
    save(label + '-graph.json', value);
    return value;
  }
  async function learningSnapshot(name, questions) {
    const backup = await get('/backup/export');
    const caps = await get('/review/capabilities');
    const due = await get('/review/queue?scope=due'), planned = await get('/review/queue?scope=planned');
    const states = {};
    for (const question of questions) states[question.id] = await get('/review/' + encodeURIComponent(question.id) + '/state');
    const value = { learning: backup.learning, policy: caps.policy, profiles: caps.profiles, states,
      queues: { due: { queue_hash: due.queue_hash, facts_hash: due.facts_hash, catalog_hash: due.catalog_hash },
        planned: { queue_hash: planned.queue_hash, facts_hash: planned.facts_hash, catalog_hash: planned.catalog_hash } } };
    save(name, value); return value;
  }

  await page.goto(base); await page.locator('.question-card').waitFor();
  const options = await get('/knowledge/source-options?scope=public');
  const sourceQuestion = options.questions.find(question => question.title.includes('事务')) || options.questions[0];
  assert(sourceQuestion, 'Public fixed question exists');
  const beforeLearning = await learningSnapshot('learning-before.json', options.questions);
  const beforeAudit = await audit('database-before.json');
  await nav('知识关系').click(); await expect(page.locator('[data-testid="test-review-banner"]')).toBeVisible();
  check('initial browser candidates do not contain C01 or any other imported real-human label', (await candidates()).entities.length === 0 && (await candidates()).relations.length === 0);
  const knowledge = await createEntity('knowledge', '合成事务概念');
  const question = await createEntity('question', sourceQuestion.title, sourceQuestion.id);
  check('question node reuses the original stable public UID', question.id === sourceQuestion.id);
  await reviewItem('entity', knowledge); await reviewItem('entity', question);
  await button('新增关系').click();
  await page.locator('#knowledge-from').selectOption(question.id); await page.locator('#knowledge-to').selectOption(knowledge.id);
  await page.locator('#knowledge-relation-reason').fill('显式合成 covers 场景，仅验证工程发布链。');
  const relation = await submit('保存关系候选', '/relations');
  check('new unreviewed relation never appears in the published graph', (await graph()).relations.length === 0);
  await screenshot('01-candidates-test-simulation');
  await reviewItem('relation', relation);
  const firstRelease = await publish();
  check('first explicit release exposes exactly one usable synthetic covers relation', (await comparePublished('02-first-release')).relations.length === 1);
  await screenshot('02-first-release');

  await button('候选与审核').click();
  await page.locator(`[data-entity-id="${knowledge.id}"]`).getByRole('button', { name: '编辑修订', exact: true }).click();
  await page.locator('#knowledge-name').fill('合成事务概念（改名）'); await page.locator('#knowledge-aliases').fill('browser-transaction');
  await expect(page.locator('[data-testid="entity-form"]')).toContainText('本次修订差异');
  const renamed = await submit('保存节点候选', '/revisions');
  check('renaming preserves stable entity ID and appends revision', renamed.id === knowledge.id && renamed.revision.ordinal === 2);
  await reviewItem('entity', renamed);
  await page.locator(`[data-relation-id="${relation.id}"]`).getByRole('button', { name: '补证修订', exact: true }).click();
  const rebound = await submit('保存关系候选', '/revisions');
  check('edge rereview binds the new exact endpoint revision', rebound.revision.payload.endpoint_revisions.to === renamed.revision.id);
  await reviewItem('relation', rebound);
  const renamedRelease = await publish();
  check('renamed release remains usable after independent edge rereview', (await comparePublished('03-renamed-release')).relations.length === 1);

  await button('候选与审核').click();
  await page.locator(`[data-entity-id="${knowledge.id}"]`).getByRole('button', { name: '编辑修订', exact: true }).click();
  await page.locator('#knowledge-active').uncheck();
  const inactive = await submit('保存节点候选', '/revisions'); await reviewItem('entity', inactive); await publish();
  const inactiveGraph = await comparePublished('04-inactive-release');
  check('inactive endpoint excludes the old edge while retaining its historical fact', inactiveGraph.relations.length === 0 && inactiveGraph.unavailable.length === 1 && inactiveGraph.unavailable[0].reasons.includes('KNOWLEDGE_INACTIVE'));
  await screenshot('04-inactive-release');
  await publish(renamedRelease);
  check('rollback restores the immutable active revision and its usable edge', (await comparePublished('05-rollback')).relations.length === 1 && (await graph()).active_release_id === renamedRelease);

  await button('候选与审核').click();
  await page.locator(`[data-relation-id="${relation.id}"]`).getByRole('button', { name: '撤回候选', exact: true }).click();
  await page.locator('#knowledge-relation-reason').fill('合成工程场景撤回，不删除旧修订。');
  const withdrawn = await submit('保存关系候选', '/revisions');
  check('withdrawal is a new unreviewed exact revision', withdrawn.revision.payload.action === 'withdraw' && withdrawn.review === null);
  await reviewItem('relation', withdrawn); await publish();
  check('explicitly published withdrawal removes the usable edge', (await comparePublished('06-withdrawal')).relations.length === 0);
  await publish(firstRelease);
  check('rollback keeps old releases and restores their immutable memberships', (await comparePublished('07-history-rollback')).relations.length === 1 && (await get('/knowledge/releases?scope=public')).items.length >= 4);
  await screenshot('07-history-rollback');

  await nav('简历相关').click();
  await page.getByLabel('上传 Markdown 简历', { exact: true }).setInputFiles({ name: '公开合成浏览器简历.md', mimeType: 'text/markdown', buffer: Buffer.from('# 合成浏览器简历\n仅用于隔离工程测试，无真实个人资料。\n') });
  await page.locator('#resume-select').waitFor();
  const owner = (await get('/resumes'))[0]; assert(owner);
  await expect(button('私有知识关系')).toBeVisible();
  await button('新增自定义题目').click(); await page.getByLabel('题目标题', { exact: true }).fill('合成私有事务题');
  await page.getByLabel('Markdown 答案', { exact: true }).fill('仅用于测试的私有答案：事务具有原子性。');
  await button('保存题目').click(); await expect(page.locator('.resume-question')).toHaveCount(1);
  const detail = await get('/resumes/' + owner.id); const privateQuestion = detail.questions[0]; assert(privateQuestion);
  await button('私有知识关系').click();
  const privateScope = 'resume:' + owner.id;
  await expect(page.locator('#knowledge-scope')).toHaveValue(privateScope);
  check('resume entry loads only that owner and separate approved public endpoints', (await candidates(privateScope)).entities.length === 0 && (await candidates(privateScope)).public_entities.some(entity => entity.id === knowledge.id));
  const privateNode = await createEntity('resume_question', privateQuestion.title, privateQuestion.id);
  check('private node captures exact current title and full answer content', privateNode.revision.payload.sources[0].content.title === privateQuestion.title && privateNode.revision.payload.sources[0].content.answer === privateQuestion.answer);
  await reviewItem('entity', privateNode);
  await button('新增关系').click(); await page.locator('#knowledge-from').selectOption(privateNode.id); await page.locator('#knowledge-to').selectOption(knowledge.id);
  await page.locator('#knowledge-relation-reason').fill('私有题到已发布公共知识点的合成 covers 测试。');
  const privateEdge = await submit('保存关系候选', '/relations'); await reviewItem('relation', privateEdge); await publish();
  check('private release binds the explicitly chosen public base release', (await comparePublished('08-private-release', privateScope)).public_base_release_id === firstRelease);
  await screenshot('08-private-release');
  await page.locator('#knowledge-scope').selectOption('public'); await expect(button('刷新')).toBeEnabled();
  await expect(page.locator(`[data-entity-id="${privateNode.id}"]`)).toHaveCount(0);
  check('switching to public scope never exposes the private owner candidates', !(await candidates()).entities.some(entity => entity.id === privateNode.id));
  await page.locator('#knowledge-scope').selectOption(privateScope); await expect(button('刷新')).toBeEnabled();
  await page.setViewportSize({ width: 390, height: 844 });
  await screenshot('09-private-mobile');
  check('knowledge page fits a 390px viewport without document overflow', await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
  await page.setViewportSize({ width: 1440, height: 1100 });

  await nav('简历相关').click(); await page.locator('.resume-question').waitFor();
  const questionDialog = page.waitForEvent('dialog');
  const deleteQuestionClick = page.locator('.resume-question').getByRole('button', { name: '删除题目', exact: true }).click();
  const deleteQuestionDialog = await questionDialog; report.dialogs.push({ action: 'delete-question', message: deleteQuestionDialog.message() });
  check('single question deletion discloses retained private history and exported backup limits', deleteQuestionDialog.message().includes('历史来源摘录保留') && deleteQuestionDialog.message().includes('ZIP'));
  await deleteQuestionDialog.accept(); await deleteQuestionClick;
  await expect(page.locator('.resume-question')).toHaveCount(0);
  await button('私有知识关系').click();
  const afterQuestionDelete = await comparePublished('10-private-question-deleted', privateScope);
  const missingPrivateNode = afterQuestionDelete.entities.find(entity => entity.id === privateNode.id);
  check('deleted private question retains an explicitly unavailable published node with current source reasons', missingPrivateNode && missingPrivateNode.usable === false && missingPrivateNode.reasons.length > 0);
  await expect(page.locator(`[data-published-entity="${privateNode.id}"]`)).toContainText('当前不可用');
  for (const reason of missingPrivateNode.reasons) await expect(page.locator(`[data-published-entity="${privateNode.id}"]`)).toContainText(reason);
  await screenshot('10-private-question-deleted');
  await nav('简历相关').click();
  const resumeDialog = page.waitForEvent('dialog'); const deleteResumeClick = button('删除简历').click();
  const deleteResumeDialog = await resumeDialog; report.dialogs.push({ action: 'delete-resume', message: deleteResumeDialog.message() });
  check('whole resume deletion discloses private knowledge purge and existing snapshot limits', deleteResumeDialog.message().includes('私有知识关系') && deleteResumeDialog.message().includes('SQLite'));
  await deleteResumeDialog.accept(); await deleteResumeClick; await expect(page.getByRole('heading', { name: '暂无简历笔记', exact: true })).toBeVisible();
  const missing = await page.request.get(base + '/api/knowledge?scope=' + encodeURIComponent(privateScope));
  check('whole resume deletion removes its private knowledge scope without touching public graph', missing.status() === 404 && (await graph()).relations.length === 1);
  await nav('数据管理').click();
  await expect(page.getByText(/学习 JSON 不含知识关系/)).toBeVisible(); await screenshot('10-backup-scope');

  const afterLearning = await learningSnapshot('learning-after.json', options.questions);
  assert.deepEqual(afterLearning, beforeLearning);
  check('all learning events, profiles, policy, rating state and due/planned queue digests remain unchanged');
  const afterAudit = await audit('database-after.json');
  for (const table of ['learning_events', 'scheduler_profiles', 'review_commands', 'scheduler_states', 'review_policy_previews', 'mastery_guards']) {
    if (beforeAudit.tables[table]) assert.deepEqual(afterAudit.tables[table], beforeAudit.tables[table], table + ' remains unchanged');
  }
  check('isolated final database retains integrity and foreign-key closure', afterAudit.integrity === 'ok' && afterAudit.foreign_keys.length === 0);
  check('real Chrome reports no uncaught application errors', report.errors.length === 0);
  check('frontend attempts no external network requests', report.externalRequests.length === 0);
  report.status = 'passed';
})().catch(async error => {
  report.status = 'failed'; report.error = String(error.stack || error); console.error(error); process.exitCode = 1;
  if (page) { try { await page.screenshot({ path: inside('failure.png'), fullPage: true }); report.screenshots.push('failure.png'); fs.writeFileSync(inside('failure.html'), await page.content()); } catch {} }
}).finally(async () => {
  await Promise.allSettled(responseTasks);
  if (browser) await browser.close();
  if (server) { server.kill(); await new Promise(resolve => { server.once('exit', resolve); setTimeout(resolve, 5000); }); }
  if (log !== undefined) fs.closeSync(log);
  save('api-traffic.json', traffic); save('report.json', report);
});
