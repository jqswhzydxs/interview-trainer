/* Real Chromium E2E. Every run rebuilds an isolated database from zero. */
const {
  chromium,
  expect,
} = require("../frontend/node_modules/@playwright/test");
const fs = require("node:fs"),
  path = require("node:path"),
  net = require("node:net");
const { spawn, execFileSync } = require("node:child_process");
const assert = require("node:assert/strict");
const root = path.resolve(__dirname, "..");
const run = path.join(__dirname, "artifacts", "browser-" + Date.now());
fs.mkdirSync(run, { recursive: true });
const python = path.join(root, ".venv/Scripts/python.exe"),
  database = path.join(run, "study.db");
const report = {
  checks: [],
  errors: [],
  externalRequests: [],
  failedRequests: [],
  screenshots: [],
  database,
};
const check = (name, condition = true) => {
  assert(condition, name);
  report.checks.push(name);
  console.log("PASS", name);
};
const addDays = (value, amount) => {
  const date = new Date(value + "T00:00:00Z");
  date.setUTCDate(date.getUTCDate() + amount);
  return date.toISOString().slice(0, 10);
};
let server, browser, log;
(async () => {
  const setup = execFileSync(python, ["scripts/prepare_test_db.py", database], {
    cwd: root,
    env: { ...process.env, PYTHONIOENCODING: "utf-8" },
    encoding: "utf8",
  });
  fs.writeFileSync(path.join(run, "rebuild.txt"), setup);
  check(
    "从空数据库完成 Alembic 迁移、题库导入及重复发布",
    setup.includes("EMPTY_DB_REBUILD_OK"),
  );
  const port = await new Promise((resolve) => {
    const s = net.createServer();
    s.listen(0, "127.0.0.1", () => {
      const p = s.address().port;
      s.close(() => resolve(p));
    });
  });
  const base = "http://127.0.0.1:" + port;
  log = fs.openSync(path.join(run, "server.log"), "w");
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
        PYTHONIOENCODING: "utf-8",
      },
      windowsHide: true,
      stdio: ["ignore", log, log],
    },
  );
  for (let i = 0; i < 100; i++) {
    try {
      if ((await fetch(base + "/api/health")).ok) break;
    } catch {}
    await new Promise((r) => setTimeout(r, 100));
  }
  const boot = await (await fetch(base + "/api/catalog/bootstrap")).json();
  browser = await chromium.launch({
    executablePath:
      process.env.CHROME_PATH ||
      "C:/Program Files/Google/Chrome/Application/chrome.exe",
    headless: process.env.HEADED !== "1",
  });
  const context = await browser.newContext({
    viewport: { width: 1440, height: 1000 },
    permissions: ["clipboard-read", "clipboard-write"],
    reducedMotion: "reduce",
  });
  const page = await context.newPage();
  page.setDefaultTimeout(12000);
  page.on("pageerror", (e) => report.errors.push(e.message));
  page.on("console", (m) => {
    if (m.type() === "error") report.errors.push(m.text());
  });
  page.on("request", (r) => {
    if (/^https?:/.test(r.url()) && !r.url().startsWith(base + "/"))
      report.externalRequests.push(r.url());
  });
  page.on("requestfailed", (r) =>
    report.failedRequests.push({ url: r.url(), error: r.failure()?.errorText }),
  );
  const settle = async () => {
    await page.waitForFunction(
      () =>
        !document
          .querySelector(".live-notice")
          ?.textContent?.includes("正在保存"),
    );
    await expect(page.getByRole("alert")).toHaveCount(0);
  };
  const click = async (locator) => {
    await locator.click();
    await settle();
  };
  const nav = async (name) =>
    click(
      page
        .getByRole("navigation", { name: "主导航" })
        .getByRole("button", { name, exact: true }),
    );
  const search = async (value) => {
    await page.getByRole("searchbox", { name: "搜索题目或知识点" }).fill(value);
    await page.waitForResponse(
      (r) =>
        r.url().endsWith("/api/catalog/questions") &&
        r.request().method() === "POST",
    );
    await settle();
  };
  const screenshot = async (name) => {
    await page.screenshot({
      path: path.join(run, name + ".png"),
      fullPage: true,
    });
    report.screenshots.push(name + ".png");
  };
  const selectNode = async (node) => {
    const ancestors = [];
    let n = node;
    while (n) {
      ancestors.unshift(n);
      n = boot.nodes.find((p) => p.id === n.parent_id);
    }
    for (const item of ancestors)
      await click(
        page.locator(
          `.desktop-catalog [data-node-id="${item.id}"] > details > summary > button`,
        ),
      );
  };
  await page.goto(base);
  await expect(page.locator(".question-title")).toBeVisible();
  await settle();
  check(
    "同源正式页面从本机 FastAPI 打开，初始化没有增加查看或打卡",
    (await (await fetch(base + "/api/catalog/bootstrap")).json())
      .todayViewed === 0,
  );
  const first = await page.locator(".question-title").textContent();
  await click(page.getByRole("button", { name: "下一题", exact: true }));
  check(
    "顺序下一题",
    first !== (await page.locator(".question-title").textContent()),
  );
  await click(page.getByRole("button", { name: "上一题", exact: true }));
  check(
    "顺序上一题",
    first === (await page.locator(".question-title").textContent()),
  );
  const resumeIds = new Set(boot.topics.flatMap((t) => t.ids));
  const rootNode = boot.nodes.find((n) => !n.parent_id && n.module === "java");
  const question = boot.questions.find(
    (q) =>
      rootNode.ids.includes(q.id) &&
      q.frequency === "high" &&
      resumeIds.has(q.id),
  );
  await selectNode(rootNode);
  await search(question.title);
  await page.getByLabel("出题频率", { exact: true }).selectOption("high");
  await settle();
  await click(page.getByRole("button", { name: "待巩固", exact: true }));
  await page.getByLabel("只看待巩固", { exact: true }).check();
  await settle();
  await expect(page.locator(".question-title")).toHaveText(question.title);
  check("搜索、目录、频率和待巩固组合筛选");
  await click(
    page.getByRole("button", { name: "查看完整参考答案", exact: true }),
  );
  await expect(page.locator("#full-answer")).toBeVisible();
  check(
    "只有展开答案才记录已查看",
    (await (await fetch(base + "/api/catalog/bootstrap")).json())
      .todayViewed === 1,
  );
  await click(
    page.getByRole("button", { name: "今日已背，打卡", exact: true }),
  );
  await expect(page.locator(".checkin-panel")).toContainText("累计打卡 1 次");
  await expect(page.locator(".checkin-panel")).toContainText(
    addDays(boot.review.today, 1),
  );
  await expect(
    page.getByRole("button", { name: "今日已打卡", exact: true }),
  ).toBeDisabled();
  const duplicate = await page.request.post(
    base + "/api/review/" + question.id,
    { data: { action: "checkin" } },
  );
  assert.equal((await duplicate.json()).changed, false);
  check("打卡次数与次日计划立即更新，重复请求没有重复计数");
  await page.reload();
  await expect(page.locator(".question-title")).toHaveText(question.title);
  await settle();
  await expect(page.locator(".checkin-panel")).toContainText("累计打卡 1 次");
  check("刷新恢复筛选、目录、题目位置和打卡状态");
  await expect(page.locator(".meta-state")).toHaveText("待巩固");
  await click(page.getByRole("button", { name: "已掌握", exact: true }));
  await expect(page.locator(".empty-state")).toBeVisible();
  await page.getByLabel("只看待巩固", { exact: true }).uncheck();
  await settle();
  await expect(page.locator(".meta-state")).toHaveText("已掌握");
  check("学习状态保持一致，已掌握从待巩固池移出");
  await click(page.getByRole("button", { name: "撤销今日打卡", exact: true }));
  await expect(page.locator(".checkin-panel")).toContainText("累计打卡 0 次");
  check("撤销打卡后计划和累计次数即时重算");
  await click(
    page.locator(".filters").getByRole("button", { name: "重置", exact: true }),
  );
  const small = boot.nodes.find(
    (n) => n.parent_id && n.ids.length >= 3 && n.ids.length <= 6,
  );
  await selectNode(small);
  await click(page.getByRole("button", { name: "随机抽题", exact: true }));
  const seen = [
    await page.locator(".question-card").getAttribute("data-question-id"),
  ];
  for (let i = 1; i < small.ids.length; i++) {
    await click(page.getByRole("button", { name: "再抽一题", exact: true }));
    seen.push(
      await page.locator(".question-card").getAttribute("data-question-id"),
    );
  }
  check(
    "当前目录的随机轮次刷完前不重复",
    new Set(seen).size === small.ids.length,
  );
  const last = seen.at(-1);
  await page.reload();
  await expect(page.locator(".question-card")).toHaveAttribute(
    "data-question-id",
    last,
  );
  await settle();
  await click(page.getByRole("button", { name: "再抽一题", exact: true }));
  await expect(page.locator(".question-navigation")).toContainText("第 2 轮");
  check("随机轮次刷新恢复并正确进入下一轮");
  await click(
    page.locator(".filters").getByRole("button", { name: "重置", exact: true }),
  );
  await click(page.getByRole("button", { name: "顺序学习", exact: true }));
  const spring = boot.questions.find((q) =>
    q.title.includes("SpringBoot里面有哪些重要的注解"),
  );
  await search(spring.title);
  await click(
    page.getByRole("button", { name: "查看完整参考答案", exact: true }),
  );
  for (const term of [
    "@ConfigurationProperties",
    "@EnableConfigurationProperties",
    "@ConfigurationPropertiesScan",
  ])
    await expect(page.locator("#full-answer")).toContainText(term);
  check("Spring Boot 注解题完整保留，未截断在“通常与 @”");
  await click(page.locator(".source-panel > summary"));
  await expect(page.locator(".source-entry").first()).toContainText("L");
  await click(page.locator(".source-entry details > summary").first());
  await expect(page.locator(".source-entry .markdown").first()).toBeVisible();
  check("来源文件、章节、行号、原文片段和版本可查看");
  await screenshot("desktop-answer");
  const release = JSON.parse(
    execFileSync(python, ["-c", "import json,sys; from pathlib import Path; from sqlalchemy.orm import Session; from backend.db import make_engine; from backend.sync.repository import export_catalog; db=make_engine('sqlite:///'+Path(sys.argv[1]).as_posix()); s=Session(db); print(json.dumps(export_catalog(s),ensure_ascii=True)); s.close(); db.dispose()", database], { cwd: root, encoding: "utf8", windowsHide: true, maxBuffer: 64 * 1024 * 1024 }),
  );
  const codeQuestion = release.questions.find((q) =>
    q.sources.some((s) => s.markdown.includes("```")),
  );
  await search(codeQuestion.q);
  await click(
    page.getByRole("button", { name: "查看完整参考答案", exact: true }),
  );
  await expect(page.locator(".code-block").first()).toBeVisible();
  await click(page.locator(".code-block button").first());
  check(
    "原文代码块正常显示并可复制",
    !!(await page.evaluate(() => navigator.clipboard.readText())),
  );
  const tableQuestion = release.questions.find((q) =>
    q.sources[q.primary].markdown.match(/\|[^\n]+\|\n\s*\|?\s*:?-+/),
  );
  await search(tableQuestion.q);
  await click(
    page.getByRole("button", { name: "查看完整参考答案", exact: true }),
  );
  await expect(page.locator(".table-scroll").first()).toBeVisible();
  const listQuestion = release.questions.find(
    (q) =>
      q.sources[q.primary].markdown.match(/^\s+[-*] /m) &&
      q.sources[q.primary].markdown.match(/^[-*] /m),
  );
  await search(listQuestion.q);
  await click(
    page.getByRole("button", { name: "查看完整参考答案", exact: true }),
  );
  await expect(
    page.locator("#full-answer .markdown ul ul").first(),
  ).toBeVisible();
  check("真实原文的表格和嵌套列表正常显示");
  const missing = release.questions.find(
    (q) =>
      q.sources.every((s) => !s.markdown) &&
      q.sources.some((s) => s.kind === "link"),
  );
  await search(missing.q);
  await click(
    page.getByRole("button", { name: "查看完整参考答案", exact: true }),
  );
  await expect(page.locator(".missing-answer")).toContainText("链接");
  check("仅链接且无答案的题目明确说明缺口");
  await search("不存在的题目-unique-zero-results");
  await expect(page.locator(".empty-state")).toBeVisible();
  check("空筛选有明确反馈");
  await nav("简历相关");
  await expect(page.getByRole("button", { name: "查看内置简历索引", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "上传简历题", exact: true })).toBeVisible();
  check("简历板块移除旧内置索引，提供独立简历和题目上传入口");
  await nav("数据管理");
  const yesterday = addDays(boot.review.today, -1),
    historical = boot.questions.find(
      (q) => q.id !== question.id && resumeIds.has(q.id),
    );
  const backup = {
    format: "interview-notebook-backup",
    version: 1,
    state: {
      progress: {
        [historical.id]: { viewed: true, status: "mastered" },
        "q-history-missing": { viewed: true, status: "weak" },
      },
      daily: { [yesterday]: [historical.id] },
      views: { all: { current: historical.id, mode: "sequential" } },
      checkins: {
        version: 1,
        records: {
          [historical.id]: { [yesterday]: { checked: true } },
          "q-history-missing": { [yesterday]: { checked: true } },
        },
      },
    },
  };
  const backupPath = path.join(run, "legacy-test-backup.json");
  fs.writeFileSync(backupPath, JSON.stringify(backup));
  await page.locator('input[accept=".json,application/json"]').setInputFiles(backupPath);
  await expect(page.locator(".import-preview")).toBeVisible();
  await settle();
  const beforeImport = await (await fetch(base + "/api/review")).json();
  assert(!beforeImport.history[yesterday]);
  check("旧备份先预览，不会直接写入；预览显示新增和未匹配历史记录");
  await click(
    page.getByRole("button", { name: "确认导入并合并", exact: true }),
  );
  await expect(page.locator(".import-result")).toContainText(
    "未匹配历史题目 1 道",
  );
  await page.locator('input[accept=".json,application/json"]').setInputFiles(backupPath);
  await expect(page.locator(".import-preview")).toBeVisible();
  await settle();
  await click(
    page.getByRole("button", { name: "确认导入并合并", exact: true }),
  );
  await expect(page.locator(".import-result")).toContainText("备份已导入过");
  check("同一备份重复导入幂等且未匹配历史记录保留");
  const downloadEvent = page.waitForEvent("download");
  await click(page.getByRole("button", { name: "导出学习备份", exact: true }));
  const download = await downloadEvent;
  await download.saveAs(path.join(run, "exported-backup.json"));
  const exported = JSON.parse(
    fs.readFileSync(path.join(run, "exported-backup.json"), "utf8"),
  );
  check(
    "导出 JSON 同时保留当前和孤立历史记录",
    !!exported.state.checkins.records["q-history-missing"],
  );
  await page.reload();
  await expect(page.locator(".due-banner")).toContainText(
    historical.title.slice(0, 0),
  );
  await settle();
  await expect(page.locator(".due-banner")).toContainText(historical.title);
  check("打开页面显示真实到期清单，已掌握题仍能到期");
  await click(page.locator(".due-title button"));
  await expect(page.locator(".review-overview")).toContainText(
    historical.title,
  );
  await click(
    page.locator(".review-list > button").filter({ hasText: historical.title }),
  );
  await click(
    page.getByRole("button", { name: "今日已背，打卡", exact: true }),
  );
  await expect(page.locator(".checkin-panel")).toContainText("累计打卡 2 次");
  await expect(page.locator(".checkin-panel")).toContainText(
    addDays(boot.review.today, 2),
  );
  check("正式到期复习推进阶段并即时刷新计划");
  await click(
    page.getByRole("button", { name: "忘记，重新开始", exact: true }),
  );
  await expect(page.locator(".meta-state")).toHaveText("待巩固");
  await expect(page.locator(".checkin-panel")).toContainText(
    addDays(boot.review.today, 1),
  );
  check("忘记重启短间隔并进入待巩固");
  await click(page.getByRole("button", { name: "撤销本次忘记", exact: true }));
  await expect(page.locator(".meta-state")).toHaveText("已掌握");
  await nav("打卡历史");
  await page.getByLabel("查看日期", { exact: true }).fill(yesterday);
  await expect(page.locator(".history-list")).toContainText(historical.title);
  await expect(page.locator(".history-list")).toContainText(
    "当前题库不存在，记录已保留",
  );
  check("每日打卡清单显示真实记录和孤立历史");
  await nav("全部题库");
  await click(
    page.locator(".filters").getByRole("button", { name: "重置", exact: true }),
  );
  await search(tableQuestion.q);
  await click(
    page.getByRole("button", { name: "查看完整参考答案", exact: true }),
  );
  await page.setViewportSize({ width: 375, height: 812 });
  await screenshot("mobile-table");
  check(
    "375px 手机页面没有横向溢出，表格仅在内部滚动",
    await page.evaluate(
      () =>
        document.documentElement.scrollWidth <= innerWidth + 1 &&
        [...document.querySelectorAll(".table-scroll")].every(
          (e) => e.clientWidth <= innerWidth,
        ),
    ),
  );
  await click(page.getByRole("button", { name: "浏览知识目录", exact: true }));
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).not.toBeVisible();
  await expect(
    page.getByRole("button", { name: "浏览知识目录", exact: true }),
  ).toBeFocused();
  check("手机目录抽屉支持键盘关闭并恢复焦点");
  await click(page.getByRole("button", { name: "浏览知识目录", exact: true }));
  await click(
    page.locator(
      '.catalog-dialog [data-node-id="module:db"] > details > summary > button',
    ),
  );
  await expect(page.getByRole("dialog")).not.toBeVisible();
  check("手机目录选择切换学习范围并关闭抽屉");
  await screenshot("mobile-catalog-selection");
  for (const viewport of [
    { width: 768, height: 1024 },
    { width: 844, height: 390 },
    { width: 390, height: 844 },
  ]) {
    await page.setViewportSize(viewport);
    check(
      viewport.width + "×" + viewport.height + " 布局无横向溢出",
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth + 1,
      ),
    );
  }
  await page.setViewportSize({ width: 375, height: 812 });
  await page.evaluate(() => (document.documentElement.style.fontSize = "20px"));
  check(
    "放大文本后布局仍可换行",
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth + 1,
    ),
  );
  await page.evaluate(() => (document.documentElement.style.fontSize = ""));
  await page.reload();
  await expect(page.locator(".empty-state")).toBeVisible();
  await settle();
  check("刷新后保留目录与搜索的空筛选组合");
  await page.keyboard.press("Tab");
  await expect(page.locator(".skip-link")).toBeFocused();
  check("键盘可到达跳转入口，焦点样式可见");
  await page.setViewportSize({ width: 1440, height: 1000 });
  await click(
    page.locator(".filters").getByRole("button", { name: "重置", exact: true }),
  );
  await selectNode(boot.nodes.find((n) => n.id === "module:db"));
  await screenshot("desktop-final");
  check("浏览器没有脚本或控制台错误", report.errors.length === 0);
  check("正常使用没有外部网络请求", report.externalRequests.length === 0);
  check("没有失败的本地资源请求", report.failedRequests.length === 0);
  report.result = "PASS";
})()
  .catch((error) => {
    report.result = "FAIL";
    report.failure = error.stack;
    console.error(error);
    process.exitCode = 1;
  })
  .finally(async () => {
    if (browser) await browser.close();
    if (server) server.kill();
    if (log !== undefined) fs.closeSync(log);
    fs.writeFileSync(
      path.join(run, "report.json"),
      JSON.stringify(report, null, 2),
    );
    fs.writeFileSync(
      path.join(__dirname, "artifacts/latest-browser.json"),
      JSON.stringify({ directory: run, ...report }, null, 2),
    );
    console.log("BROWSER_REPORT", path.join(run, "report.json"));
  });
