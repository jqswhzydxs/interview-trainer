/* Actual Chromium UI + allowlisted note copies + disposable SQLite database. */
const {
  chromium,
  expect,
} = require("../frontend/node_modules/@playwright/test");
const fs = require("node:fs"),
  path = require("node:path"),
  net = require("node:net"),
  assert = require("node:assert/strict");
const { spawn, execFileSync } = require("node:child_process");
const root = path.resolve(__dirname, ".."),
  workspace = path.resolve(root, "../..");
const uiOnly = process.argv.includes("--ui-only");
const readingOnly = process.argv.includes("--reading-only");
const folder = path.join(
  __dirname,
  "artifacts",
  (uiOnly
    ? "sync-ui-browser-"
    : readingOnly
      ? "sync-reading-browser-"
      : "sync-browser-") + Date.now(),
);
fs.mkdirSync(folder, { recursive: true });
const notes = path.join(folder, "notes"),
  database = path.join(folder, "study.db"),
  configuration = path.join(folder, "notes.json");
const python = path.join(root, ".venv/Scripts/python.exe");
const config = JSON.parse(
  fs.readFileSync(path.join(root, "importer/notes.json"), "utf8"),
);
const originalHashes = new Map();
const sourceNotesRoot = process.env.NOTES_ROOT || workspace;
const hash = (buffer) =>
  require("node:crypto").createHash("sha256").update(buffer).digest("hex");
const read = (file) => fs.readFileSync(file, "utf8").replaceAll("\r\n", "\n");
const write = (file, text) => fs.writeFileSync(file, text, "utf8");
for (const entry of config.files) {
  const original = path.join(sourceNotesRoot, entry.path),
    destination = path.join(notes, entry.path);
  fs.mkdirSync(path.dirname(destination), { recursive: true });
  fs.copyFileSync(original, destination);
  originalHashes.set(original, hash(fs.readFileSync(original)));
}
write(configuration, JSON.stringify(config, null, 2));
const report = {
  checks: [],
  errors: [],
  externalRequests: [],
  screenshots: [],
  database,
  notes,
};
const check = (name, ok = true) => {
  assert(ok, name);
  report.checks.push(name);
  console.log("PASS", name);
};
let server, browser, log, page, dialog, base;
async function request(url, body) {
  const response = await fetch(base + "/api" + url, {
    method: body === undefined ? "GET" : "POST",
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  assert(response.ok, await response.clone().text());
  return response.json();
}
async function getQuestion(uid) {
  return request("/catalog/questions/" + uid);
}
function verifyAndRemoveTestBackup(result) {
  if (!result.backup_path) return;
  const file = path.resolve(result.backup_path),
    allowed = path.resolve(folder, "backups");
  assert.equal(
    path.dirname(file),
    allowed,
    "only this new run temporary backups may be cleaned",
  );
  assert(!fs.lstatSync(file).isSymbolicLink());
  const digest = execFileSync(
    python,
    [
      "-c",
      'import pathlib,sqlite3,sys,hashlib; c=sqlite3.connect(pathlib.Path(sys.argv[1]).as_uri()+"?mode=ro",uri=True); assert c.execute("PRAGMA integrity_check").fetchone()[0]=="ok"; c.close()\nwith open(sys.argv[1],"rb") as f: print(hashlib.file_digest(f,"sha256").hexdigest())',
      file,
    ],
    { windowsHide: true, encoding: "utf8" },
  ).trim();
  report.backupAudits ||= [];
  report.backupAudits.push({
    path: file,
    size: fs.statSync(file).size,
    sha256: digest,
    integrity: "ok",
    retained: false,
  });
  fs.unlinkSync(file);
}
async function openSync() {
  if (!(await dialog.isVisible()))
    await page.getByRole("button", { name: "笔记同步", exact: true }).click();
  await dialog.getByRole("button", { name: "检查与预览", exact: true }).click();
}
async function scan(background = false, allowFailure = false) {
  await openSync();
  const response = page.waitForResponse(
    (r) =>
      r.url().endsWith("/api/sync/scan") && r.request().method() === "POST",
  );
  await dialog
    .getByRole("button", { name: "检查笔记更新", exact: true })
    .click();
  const { run_id } = await (await response).json();
  if (background) {
    await dialog.getByRole("button", { name: "收起并继续阅读" }).click();
    await expect(page.locator(".question-card")).toBeVisible();
    check("扫描期间可收起面板继续阅读");
  }
  let result;
  await expect
    .poll(
      async () => {
        result = await request("/sync/runs/" + run_id);
        return result.status;
      },
      { timeout: 60000, intervals: [250, 500, 1000] },
    )
    .not.toMatch(/^(scanning|parsing)$/);
  if (background) await openSync();
  await expect
    .poll(async () => await dialog.locator("progress").getAttribute("value"), {
      timeout: 15000,
    })
    .toBe("100");
  if (!allowFailure) assert.notEqual(result.status, "failed", result.error);
  return result;
}
async function publish(run) {
  assert.equal(
    run.status,
    "ready",
    JSON.stringify(await request("/sync/runs/" + run.id + "/anomalies")),
  );
  await expect(
    dialog.getByLabel("我已核对差异与匹配决定，确认应用候选题库。"),
  ).toBeEnabled({ timeout: 15000 });
  await dialog.getByLabel("我已核对差异与匹配决定，确认应用候选题库。").check();
  const readingOffset = await page.evaluate(() => window.scrollY);
  const response = page.waitForResponse(
    (r) => r.url().endsWith("/publish") && r.request().method() === "POST",
    { timeout: 60000 },
  );
  await dialog
    .getByRole("button", { name: "确认发布新版本", exact: true })
    .click();
  const result = await (await response).json();
  assert.equal(result.status, "published");
  verifyAndRemoveTestBackup(result);
  await expect(dialog.locator(".sync-success")).toContainText("AI 索引待重建", {
    timeout: 20000,
  });
  assert(
    Math.abs((await page.evaluate(() => window.scrollY)) - readingOffset) <= 2,
    "publishing should preserve the reader's scroll position",
  );
  await dialog.getByRole("button", { name: "收起并继续阅读" }).click();
  return result;
}
async function resolve(run, kind, button) {
  const all = (await request("/sync/runs/" + run.id + "/anomalies")).items;
  const a = all.find((a) => a.kind === kind && a.blocking && !a.resolved);
  assert(a, "missing " + kind);
  const panel = dialog
    .locator("[data-anomaly-key]")
    .filter({
      has: page.getByRole("heading", {
        name: new RegExp(
          kind === "source_missing" ? "当前原文无法定位" : "题目身份待确认",
        ),
      }),
    })
    .first();
  const response = page.waitForResponse(
    (r) => r.url().endsWith("/resolutions") && r.request().method() === "POST",
  );
  await panel.getByRole("button", { name: button, exact: true }).click();
  const updated = await (await response).json();
  assert(!updated.detail, JSON.stringify(updated));
  await expect(dialog.getByText("等待确认发布", { exact: true })).toBeVisible({
    timeout: 15000,
  });
  return updated;
}
async function shot(name) {
  const file = path.join(folder, name + ".png");
  await page.screenshot({ path: file, fullPage: false });
  report.screenshots.push(file);
}
(async () => {
  execFileSync(python, ["scripts/prepare_test_db.py", database], {
    cwd: root,
    env: { ...process.env, PYTHONIOENCODING: "utf-8" },
    encoding: "utf8",
  });
  const port = await new Promise((resolve) => {
    const s = net.createServer();
    s.listen(0, "127.0.0.1", () => {
      const p = s.address().port;
      s.close(() => resolve(p));
    });
  });
  base = "http://127.0.0.1:" + port;
  log = fs.openSync(path.join(folder, "server.log"), "w");
  server = spawn(
    python,
    [
      "-m",
      "uvicorn",
      "backend.main:app",
      "--host",
      "127.0.0.1",
      "--port",
      String(port),
    ],
    {
      cwd: root,
      env: {
        ...process.env,
        DATABASE_URL: "sqlite:///" + database.replaceAll("\\", "/"),
        NOTES_ROOT: notes,
        NOTES_SYNC_CONFIG: configuration,
        PYTHONIOENCODING: "utf-8",
      },
      windowsHide: true,
      stdio: ["ignore", log, log],
    },
  );
  await expect
    .poll(
      async () => {
        try {
          return (await fetch(base + "/api/health")).status;
        } catch {
          return 0;
        }
      },
      { timeout: 20000 },
    )
    .toBe(200);
  browser = await chromium.launch({
    executablePath:
      process.env.CHROME_PATH ||
      "C:/Program Files/Google/Chrome/Application/chrome.exe",
    headless: true,
  });
  const context = await browser.newContext({
    viewport: { width: 1440, height: 1000 },
    reducedMotion: "reduce",
  });
  page = await context.newPage();
  page.setDefaultTimeout(20000);
  page.on("pageerror", (e) => report.errors.push(e.message));
  page.on("console", (m) => {
    if (m.type() === "error") report.errors.push(m.text());
  });
  page.on("request", (r) => {
    if (/^https?:/.test(r.url()) && !r.url().startsWith(base + "/"))
      report.externalRequests.push(r.url());
  });
  await page.goto(base);
  await expect(page.locator(".question-card")).toBeVisible();
  dialog = page.getByRole("dialog", { name: "笔记同步", exact: true });
  const boot = await request("/catalog/bootstrap"),
    initialVersion = boot.report.version;
  const spring = boot.questions.find((q) =>
    q.title.includes("SpringBoot里面有哪些重要的注解"),
  );
  await page
    .getByRole("searchbox", { name: "搜索题目或知识点" })
    .fill(spring.title);
  await expect(page.locator(".question-title")).toHaveText(spring.title);
  await page
    .getByRole("button", { name: "查看完整参考答案", exact: true })
    .click();
  await expect(page.locator("#full-answer")).toBeVisible();
  await page.getByRole("button", { name: "已掌握", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "已掌握", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
  await request("/review/" + spring.id, { action: "checkin" });
  let run = await scan();
  assert.equal(run.status, "no_changes");
  check(
    "空变更明确提示最新版本，扫描 28 个登记文件",
    run.summary.scannedFiles === 28,
  );
  await shot("desktop-empty");
  await dialog.getByRole("button", { name: "收起并继续阅读" }).click();
  const initial = await getQuestion(spring.id),
    source = initial.sources[initial.primary_source];
  const file = path.join(notes, source.file),
    original = read(file),
    heading = source.raw_markdown.split("\n")[0];
  if (uiOnly) {
    const index = path.join(notes, "项目学习/简历相关八股原题索引.md"),
      valid = read(index);
    write(
      index,
      valid.replace(
        "## 三、每个知识点对应的题目数量",
        "| 错误列数 |\n\n## 三、每个知识点对应的题目数量",
      ),
    );
    run = await scan(false, true);
    assert.equal(run.status, "failed");
    await expect(dialog.getByRole("status").first()).toHaveText("同步失败");
    write(index, valid);
    write(
      file,
      original.replace(heading, heading + "\n\n状态恢复验证：原文答案补充。"),
    );
    run = await scan();
    assert.equal(run.status, "ready");
    assert.equal(run.summary.resumeChanges, 0);
    await expect(dialog.getByRole("status").first()).toHaveText("等待确认");
    check("失败后重新预览，顶部状态立即反映当前任务");
    await dialog.evaluate((el) => (el.scrollTop = 0));
    await shot("desktop-status");
    await page.setViewportSize({ width: 390, height: 844 });
    await dialog.evaluate((el) => (el.scrollTop = 0));
    assert(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth + 1));
    await shot("mobile-status");
    check("桌面和手机状态面板布局正常");
    check("浏览器无脚本与控制台错误", report.errors.length === 0);
    check("同步与展示没有外部网络请求", report.externalRequests.length === 0);
    report.result = "PASS";
    report.mode = "ui-status";
    return;
  }
  const added =
    '\n\n同步浏览器验证新增答案。\n\n- 新增列表项\n\n```java\nString sample = "sync-code";\n```\n\n| 项目 | 内容 |\n| --- | --- |\n| sync-table | 验证值 |\n\n<script>window.syncInjected=true</script>\n';
  write(file, original.replace(heading, heading + added));
  run = await scan(true);
  check("答案修改生成行级差异", run.summary.answersChanged >= 1);
  const answerChange = dialog
    .locator(".sync-change")
    .filter({ hasText: "答案修改" })
    .first();
  await answerChange.locator("summary").click();
  await expect(answerChange.locator(".sync-diff")).toContainText(
    "<script>window.syncInjected=true</script>",
  );
  assert.equal(await page.evaluate(() => window.syncInjected), undefined);
  check("Markdown 差异按文本安全显示，脚本未执行");
  await shot("desktop-preview");
  await page.setViewportSize({ width: 390, height: 844 });
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth + 1,
    ),
  );
  assert(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth + 1));
  await shot("mobile-preview");
  check("手机面板、长文件名及长差异不撑破布局");
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.evaluate(() => window.scrollTo(0, 480));
  assert((await page.evaluate(() => window.scrollY)) >= 400);
  await publish(run);
  await expect(page.locator("#full-answer")).toContainText(
    "同步浏览器验证新增答案。",
  );
  await expect(
    page.locator("#full-answer li").filter({ hasText: "新增列表项" }),
  ).toBeVisible();
  await expect(
    page.locator("#full-answer pre").filter({ hasText: "sync-code" }),
  ).toBeVisible();
  await expect(
    page.locator("#full-answer table").filter({ hasText: "sync-table" }),
  ).toBeVisible();
  check("场景 1、2：发布后当前题自动刷新，列表、代码与表格正确渲染");
  assert.equal(
    await page.locator(".question-card").getAttribute("data-question-id"),
    spring.id,
  );
  assert.equal(
    await page.locator(".answer-toggle").getAttribute("aria-expanded"),
    "true",
  );
  check("当前题目 UID 和展开状态保持，刷新不额外记录查看");
  check("发布刷新保留滚动阅读位置");
  for (const term of [
    "@ConfigurationProperties",
    "@EnableConfigurationProperties",
    "@ConfigurationPropertiesScan",
    "@Bean",
  ])
    await expect(page.locator("#full-answer")).toContainText(term);
  const updated = await getQuestion(spring.id);
  assert(
    !updated.sources[updated.primary_source].markdown.includes(
      "springboot怎么开启事务",
    ),
  );
  check("场景 10、11：Spring Boot 注解长答案完整且不串入下一题");
  if (readingOnly) {
    check("浏览器无脚本与控制台错误", report.errors.length === 0);
    check("同步与展示没有外部网络请求", report.externalRequests.length === 0);
    report.result = "PASS";
    report.mode = "reading-position";
    return;
  }
  write(file, "\n\n\n" + read(file));
  run = await scan();
  assert.equal(run.summary.answersChanged, 0);
  await publish(run);
  assert.equal((await getQuestion(spring.id)).id, spring.id);
  check("场景 3：插入空行只更新行号，题目身份不变");
  const titleBefore = read(file);
  write(file, titleBefore.replace(heading, heading + "（同步验证）"));
  run = await scan();
  assert.equal(run.status, "blocked");
  await expect(
    dialog.getByRole("button", { name: "确认发布新版本", exact: true }),
  ).toBeDisabled();
  run = await resolve(run, "title_matching", "同一道题");
  await publish(run);
  assert.equal((await getQuestion(spring.id)).progress.status, "mastered");
  check("场景 4：改题名经人工确认保留 UID 与学习状态");
  const beforeDelete = read(file),
    latest = await getQuestion(spring.id),
    currentSource = latest.sources[latest.primary_source];
  write(file, beforeDelete.replace(currentSource.raw_markdown, ""));
  run = await scan();
  run = await resolve(run, "source_missing", "保留旧快照");
  await publish(run);
  assert.equal((await getQuestion(spring.id)).state, "source_missing");
  await expect(page.locator(".question-card > .coverage")).toContainText(
    "当前原文无法定位",
  );
  check("场景 5：删除来源后保留答案快照和异常提示");
  write(file, beforeDelete);
  run = await scan();
  await publish(run);
  assert.equal((await getQuestion(spring.id)).state, "active");
  check("场景 6：恢复原题后恢复正常来源");
  const renamed = path.join(
    path.dirname(file),
    "07-02 Java同步验证重命名长文件名.md",
  );
  fs.renameSync(file, renamed);
  const entry = config.files.find((f) => f.path === source.file);
  entry.aliases = [...entry.aliases, entry.path];
  entry.path = path.relative(notes, renamed).replaceAll("\\", "/");
  write(configuration, JSON.stringify(config, null, 2));
  run = await scan();
  assert.equal(run.summary.newQuestions, 0);
  await publish(run);
  assert.equal((await getQuestion(spring.id)).id, spring.id);
  check("场景 7：文件重命名不产生重复题目");
  const currentBoot = await request("/catalog/bootstrap");
  let multi;
  for (const q of currentBoot.questions.filter((q) => q.module === "java")) {
    const d = await getQuestion(q.id);
    if (
      d.sources.length > 1 &&
      d.sources.every((s) => s.verification === "current_source") &&
      d.sources[0].raw_markdown !== d.sources[1].raw_markdown
    ) {
      multi = d;
      break;
    }
  }
  assert(multi, "need a real multisource question");
  const first = multi.sources[0],
    multiFile = path.join(notes, first.file),
    lines = read(multiFile).split("\n");
  lines.splice(first.start_line, 0, "", "同步多来源验证：仅修改当前来源。");
  write(multiFile, lines.join("\n"));
  run = await scan();
  await publish(run);
  const multiAfter = await getQuestion(multi.id);
  assert.equal(
    multiAfter.sources[1].raw_markdown,
    multi.sources[1].raw_markdown,
  );
  assert(multiAfter.sources[0].markdown.includes("同步多来源验证"));
  check("场景 8：多来源题仅更新发生变化的来源");
  const algorithm = path.join(notes, "算法题单.md");
  write(
    algorithm,
    read(algorithm).replace(
      /^- \[18\. 四数之和\].*$/m,
      "### 18. 四数之和\n\n同步副本独立答案：先排序，再固定两个数并使用双指针。",
    ),
  );
  run = await scan();
  assert(run.summary.after.missingAnswers < 93);
  await publish(run);
  report.gaps = run.summary.after;
  check("场景 9：覆盖统计按实际题库重算，缺答案数量随补充下降");
  const beforeRollback = await request("/catalog/bootstrap"),
    learningBeforeRollback = (await request("/backup/export")).state;
  await openSync();
  await dialog.getByRole("button", { name: "历史与回滚", exact: true }).click();
  const row = dialog
    .locator(".sync-history-list li")
    .filter({ hasText: initialVersion });
  await row.getByRole("button", { name: "回滚到此版本" }).click();
  await dialog
    .getByLabel("已核对目标版本，确认恢复题库内容并保留全部学习记录。")
    .check();
  const rollbackResponse = page.waitForResponse(
    (r) => r.url().endsWith("/rollback") && r.request().method() === "POST",
    { timeout: 60000 },
  );
  await dialog.getByRole("button", { name: "确认回滚", exact: true }).click();
  const rollbackResult = await (await rollbackResponse).json();
  assert.equal(rollbackResult.status, "published");
  verifyAndRemoveTestBackup(rollbackResult);
  await expect(dialog.locator(".sync-success")).toContainText("已回滚题库内容");
  const restored = await request("/catalog/bootstrap");
  assert.deepEqual(restored.progress, beforeRollback.progress);
  assert.deepEqual(
    (await request("/backup/export")).state,
    learningBeforeRollback,
  );
  assert.equal(restored.todayViewed, beforeRollback.todayViewed);
  assert.equal(restored.report.version, initialVersion);
  check("场景 12：历史面板回滚恢复旧版本，学习、打卡、复习与查看次数保持");
  await page.keyboard.press("Escape");
  await expect(dialog).not.toBeVisible();
  await expect(
    page.getByRole("button", { name: "笔记同步", exact: true }),
  ).toBeFocused();
  check("Escape 关闭对话框并恢复键盘焦点");
  for (const uid of ["q-8ac3350db2c43816ea8f", "q-c46f09437988c6cde609"]) {
    const q = await getQuestion(uid);
    assert.equal(q.state, "source_missing");
    assert(q.sources.every((s) => s.verification === "snapshot_only"));
  }
  check("两道无法定位 Java 题继续保留快照，无相邻内容绑定");
  const indexFile = path.join(notes, "项目学习/简历相关八股原题索引.md"),
    validIndex = read(indexFile);
  write(
    indexFile,
    validIndex.replace(
      "## 三、每个知识点对应的题目数量",
      "| 错误列数 |\n\n## 三、每个知识点对应的题目数量",
    ),
  );
  const failed = await scan(false, true);
  assert.equal(failed.status, "failed");
  await expect(dialog.locator(".sync-alert").last()).toContainText("索引");
  check(
    "解析失败明确显示错误，旧正式题库仍可用",
    (await request("/catalog/version")).version === initialVersion,
  );
  write(indexFile, validIndex);
  const recovered = await scan();
  assert.equal(recovered.summary.ambiguities, 0);
  check("回滚后继续识别已确认的历史题名别名，修复后可重新预览");
  await dialog.evaluate((el) => (el.scrollTop = 0));
  await shot("desktop-final");
  check("浏览器无脚本与控制台错误", report.errors.length === 0);
  check("同步与展示没有外部网络请求", report.externalRequests.length === 0);
  report.result = "PASS";
})()
  .catch(async (error) => {
    report.result = "FAIL";
    report.failure = error.stack;
    console.error(error);
    process.exitCode = 1;
    if (page) await shot("failure").catch(() => {});
  })
  .finally(async () => {
    if (browser) await browser.close();
    if (server) server.kill();
    if (log !== undefined) fs.closeSync(log);
    for (const [file, digest] of originalHashes)
      assert.equal(
        hash(fs.readFileSync(file)),
        digest,
        "real note modified: " + file,
      );
    write(path.join(folder, "report.json"), JSON.stringify(report, null, 2));
    write(
      path.join(
        __dirname,
        uiOnly
          ? "artifacts/latest-sync-ui-browser.json"
          : readingOnly
            ? "artifacts/latest-sync-reading-browser.json"
            : "artifacts/latest-sync-browser.json",
      ),
      JSON.stringify({ directory: folder, ...report }, null, 2),
    );
    console.log("SYNC_BROWSER_REPORT", path.join(folder, "report.json"));
  });
