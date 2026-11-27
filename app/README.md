# 面试学习手记（本机版）

> 独立仓库入口见 [根目录 README](../README.md)。默认使用 `examples/` 虚构数据；个人题库配置、数据隔离及上传步骤见 [仓库隔离说明](../docs/repository-privacy.md)。以下保留旧版功能说明，其中本机验收报告和截图不随公开仓库分发。

Vue 3 + TypeScript + Vite / FastAPI + SQLAlchemy 2.x / SQLite + Alembic。旧 demo、原笔记、简历与简历题单保留，不会被新项目覆盖。本版供本机单用户使用，支持可选的模型 API 文档识别、持久草稿审核和版本发布。

“简历相关”现支持上传 Markdown 简历，生成每份简历独立的专属面试笔记：模型识别项目和知识点 → 本地题库混合检索 → 候选相关性重排 → 保存带来源的原题答案副本。可编辑目录、题目与 Markdown 答案；重新分析保留手工修改；未配置模型或失败时原文仍保留并可重试。升级执行 Alembic `upgrade head`（新增 `0005`）并重新构建、重启后端。完整配置、隔离原则、API、测试与 Embedding 扩展见 [简历笔记说明](docs/resume-notebooks.md)。

本次实现、正式数据库迁移、测试实际结果、既有失败证据与手工验收步骤见 [简历笔记验收记录](docs/resume-verification.md)。

原文图片现由应用独立管理：已有题库与简历副本可补录本地图片，Markdown / ZIP 上传沿用识别、预览和确认流程，点击图片可放大。`0007` 迁移会先备份；图片默认保存在 `data/images`。使用方式、完整 ZIP 备份与离线恢复、服务器迁移及后续权限/对象存储扩展见 [图片管理说明](docs/image-management.md)。

## 初始化与正式使用

需要 Python 3.11+、Node.js 22.12+（建议 24 LTS）、Windows PowerShell 5.1 或 PowerShell 7、已安装的浏览器。普通学习与笔记同步离线运行；可选 AI 识别会将所选 Markdown 分块发送到后端配置的模型服务。

在 PowerShell 中执行：

```powershell
Set-Location 'D:\桌面\interview-notes\随机刷题\app'
.\scripts\setup.ps1
.\start.ps1
```

`setup.ps1` 创建项目内 `.venv`，按 lock 文件安装依赖，构建前端，运行 Alembic，并在空库中导入题库。`start.ps1` 检查现有服务，必要时初始化，后台启动 FastAPI 并打开浏览器；已有题库版本保持不变。默认地址 [http://127.0.0.1:8765](http://127.0.0.1:8765)。重复运行复用现有实例。端口占用时会提示；可用 `-Port 8790` 指定其他端口。`-NoBrowser` 仅启动服务。

若执行策略阻止本地脚本，可只对当前进程运行 `Set-ExecutionPolicy -Scope Process Bypass`，再执行脚本；不需要修改系统级策略。

停止由脚本启动的服务：

```powershell
.\scripts\stop.ps1
# 自定义端口时使用相同参数：
.\scripts\stop.ps1 -Port 8790
```

停止脚本检查记录的进程路径与启动时间，再终止该应用进程树。启动日志在 `data/server-<port>.out.log` 与 `.err.log`。若手动用 uvicorn 启动，则在原终端 Ctrl+C 停止。

## 开发与单独命令

以下命令在 app 目录运行；不必激活虚拟环境：

```powershell
# 初始化或升级数据库，不删除已有数据
.\.venv\Scripts\python.exe -m alembic upgrade head
# 查看当前迁移
.\.venv\Scripts\python.exe -m alembic current
# 仅空库首次导入；已有题库不会从旧 HTML 再次发布
.\.venv\Scripts\python.exe -m importer
# 开发后端
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8765 --reload
```

另开一个终端：

```powershell
Set-Location 'D:\桌面\interview-notes\随机刷题\app\frontend'
npm ci --cache .npm-cache --registry https://registry.npmjs.org
npm run dev
# 打开 http://127.0.0.1:5173，API 由 Vite 转发到后端
npm run build
```

正式使用时，后端必须在构建完成后启动，才会挂载 `frontend/dist`。开发前后端各自运行；正式访问只需一个端口。REST 模型可在 `http://127.0.0.1:8765/openapi.json` 查看，未使用在线 Swagger UI。

## 迁移旧进度

1. 在**原来使用的浏览器**中打开旧 `随机刷题/面试随机刷题.html`。
2. 点击旧页面“导出学习记录”，保存 JSON 备份。
3. 新应用进入“数据管理”，选择该 JSON；先检查可匹配题目、重复记录、未匹配历史、新增学习与打卡记录。
4. 点击“确认导入并合并”；完成后可以下载结果报告，并去“打卡历史”“复习计划”核对。
5. 再导出一份新应用备份，保留旧文件直到确认迁移成功。

兼容旧 `interview-notebook-backup` 版本 1，以及本应用 `interview-study-backup` 版本 1。file:// 的 localStorage 与 localhost 不能直接共用；本应用不会尝试读取其他源的浏览器数据。重复导入同一份备份不会重复计数；不同备份中的同题同日记录也合并去重。当前题库不存在的稳定 ID 会保留在数据库和导出中，历史与复习清单标明缺失。

**目前没有自动迁移你的真实 localStorage**：需由你在原浏览器导出后导入。浏览器验收使用独立测试数据库与测试备份，不写正式学习记录。

## 题库与数据位置

数量由解析计算，界面不硬编码。首次验收结果：1250 道去重题目；简历 15 类、111 个知识点、907 道题、992 条来源；343 道题无简历关联；独立完整目录 245 个节点；18 个知识点无专属原题，4 个部分覆盖；93 道题缺少独立文字答案。

`long和int可以相互转换吗`、`为什么String是不可变的？` 当前原文无法定位，保留旧快照内容与标记，不绑定到附近行。其他重定位、原文变化、差异和缺口详见数据管理页及 `data/import-report.json`。

- `data/study.db`：正式 SQLite 数据库，忽略提交；运行时可能有 WAL/SHM 文件。
- `data/releases/<version>.json`：旧导入器生成的不可变发布快照；新同步版本保存在数据库的 `catalog_snapshots` 与 `question_versions`。
- `data/import-report.json`：最新题库导入报告。
- `data/server-*`：本机进程记录与日志，忽略提交。
- `.env`：可选本地配置（忽略提交）；从 `.env.example` 复制。默认时区 Asia/Singapore。

推荐用页面 JSON 备份迁移学习记录；如要复制整个数据库，请先停止服务，连同所需题库版本一起保存。不要在运行中只复制主 db 文件而漏掉 WAL。

## 测试与浏览器验收

```powershell
Set-Location 'D:\桌面\interview-notes\随机刷题\app'
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix frontend test
npm --prefix frontend run build
node tests/browser.cjs
node tests/sync-browser.cjs
# 或一次运行全部检查
.\scripts\verify.ps1
```

浏览器验收默认使用 `C:/Program Files/Google/Chrome/Application/chrome.exe`。可先设置 `$env:CHROME_PATH='其他 Chrome/Chromium 路径'`；`$env:HEADED='1'` 可显示验收窗口。验收会新建 tests/artifacts 下的独立数据库，从空库运行迁移、两次题库发布，然后测试桌面与手机，并保存 JSON 报告与截图。不会清空或写入正式数据库。后端测试也使用临时数据库。

测试包括：稳定 ID/来源连续切片/简历关系、完整目录覆盖、纯复习算法与旧 JS 对照、并发与唯一约束、事务回滚、备份幂等与孤立历史、Markdown 安全/复制/表格嵌套列表，以及真实浏览器的完整学习和迁移流程。验证细节见 `docs/verification.md`。

## 项目结构与后续扩展

```text
app/
  frontend/src/
    api/          # HTTP client
    stores/       # catalog / learning / review / UI / sync
    components/   # 目录、筛选、题卡、Markdown、来源、学习操作等
    pages/        # 全部题库、简历、复习、历史、数据管理
  backend/
    catalog/ learning/ review/ backup/ importer/ sync/
    ai/           # 模型适配、本地结构解析、来源校验、持久草稿与审核发布
    migrations/   # Alembic 冻结迁移
    main.py       # 应用装配与静态资源
  importer/       # 复用旧解析器，题库、目录与版本发布
  scripts/        # 安装、停止、验证、空库验收
  tests/          # pytest 与 Playwright
  data/           # 本机数据库、题库发布、报告
  docs/           # 行为、架构、设计、验收与文件清单
  start.ps1
```

AI 文档识别通过 `backend/ai/provider.py` 的统一接口接入模型，已有 `ai/ports.py` 保留给文本生成与向量扩展。RAG 使用现有版本化 question_sources；REST 和未来工具共同调用业务服务。具体接口见 [AI 导入说明](docs/ai-import.md) 和 [架构说明](docs/architecture.md)。

验收结果与截图见 [验收说明](docs/verification.md)。测试副本、日志和报告按需生成在 `tests/artifacts/`，不提交到仓库。

## 修改笔记后的同步

页面顶部点击“笔记同步”→“检查笔记更新”，核对文件、答案行级差异与覆盖统计。改题名、多个匹配位置、来源消失、答案删除和文件拆分/合并需要先处理；勾选核对确认后再点击“确认发布新版本”。扫描期间可收起面板继续阅读。

“历史与回滚”提供同步操作记录和版本选择。回滚只恢复题库内容、目录与关联，保留学习、打卡、复习记录；每次发布和回滚前都会自动生成 SQLite 备份。笔记本身保持原样。

同步只读取 `importer/notes.json` 登记的 Markdown。重命名请保留 `key`、更新 `path`，并把旧路径加入 `aliases`；新增、拆分或合并文件时同步维护该清单。补充知识点原题后，也要更新简历索引的原题表、关联、覆盖数量与缺口说明；单纯出现关键词不会增加专属原题覆盖。

当前简历登记为 `简历/示例简历.md`，保留 `简历/示例简历.md` 作为旧路径别名。空库初始化和后续同步共用此配置。

配置、状态、接口、身份规则与模块结构见 [笔记同步说明](docs/note-sync.md)。

本机扫描基线、迁移和同步验收见 [验收说明](docs/verification.md)。待人工核对的原题、答案和来源见 [数据缺口核对清单](docs/数据缺口核对清单.md)。

## AI 识别 Markdown、审核并发布

升级已有应用时，先停止服务并执行 `.\.venv\Scripts\python.exe -m alembic upgrade head`，再运行 `npm --prefix frontend run build`、重启后端。新迁移 `0003` 增加独立草稿表及兼容题目字段，不修改旧迁移或学习记录；工作区另有同步预览迁移时同样使用 `upgrade head`。

从 `.env.example` 复制所需设置到 `.env`，填写 `LLM_API_KEY`、`LLM_BASE_URL`（含供应商的 API 版本路径，例如 `/v1`）和 `LLM_MODEL`；可调整 `LLM_TIMEOUT=60`、`LLM_MAX_INPUT_CHARS=24000`。重启后端后，“数据管理 → AI 识别与审核”只显示配置状态，可点击“测试连接”。API Key 仅留在后端环境变量。

1. 选择已经登记的 Markdown，或上传 UTF-8 `.md`（最多 2 MB）。重新上传有内容变化或改名的文档时，在“上传所属文档”选择原文档，保持稳定 ID；相同内容会自动识别。
2. 默认仅提取原文，缺失答案留空。需要补充时，勾选“使用 AI 补全缺失内容”；生成内容会单独标注并要求审核。
3. 在左侧核对高亮原文，右侧修改题型、题干、答案、场景、思路、复杂度、代码和展示目录；逐题接受或排除。高置信度、无警告且无歧义的题目可批量接受。
4. 对重复候选选择同一道题、新题、忽略或保留旧版本。相同算法原题 URL 共用一个 UID、多目录共享学习进度。
5. 检查发布预览，处理所有阻断项，勾选确认再发布。草稿和修改决定持久保存在 SQLite，可随时关闭页面后继续。
6. 发布后题库和目录立即刷新；顶部“笔记同步 → 历史与回滚”可恢复旧题库内容，学习、掌握、复习、查看和打卡记录继续保留。

详细配置、接口、来源校验、迁移与扩展方法见 [AI 导入说明](docs/ai-import.md)。常规测试使用 FakeProvider，不调用真实模型。
