# AI Markdown 识别与审核发布

入口：**数据管理 → AI 识别与审核**。已登记 Markdown 或新上传文件经过本地结构分析、模型语义识别、来源校验，进入独立草稿。正式题库只在人工确认发布后改变。

## 配置与升级

```dotenv
LLM_API_KEY=在本机 .env 填写供应商密钥
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=填写供应商支持的模型名称
LLM_TIMEOUT=60
LLM_MAX_INPUT_CHARS=24000
```

`LLM_BASE_URL` 是服务端固定配置，程序在其后追加 `/chat/completions`；不得在导入请求中指定。使用 httpx，不引入供应商 SDK。适配器发送 JSON 模式请求并用 Pydantic 严格检查 `document-import-v1`；并非所有兼容服务都支持 JSON 模式，连接测试可验证基本兼容性。协议依据：[OpenAI Chat Completions 官方接口](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)。

API Key 不返回前端，不进入数据库、日志、版本快照、错误信息或原始模型响应存档。HTTP 错误只显示受控消息，模型响应在解析前移除回显密钥；不记录原始响应。连接和读取设置有限超时，瞬时网络错误、429 与部分 5xx 最多重试两次，其他 HTTP 错误直接返回。禁止跟随重定向，不提供工具调用或文件读取能力。模型未配置时页面给出设置提示，普通学习、同步和回滚仍可使用。

模型请求遵循后端进程的 `HTTP_PROXY`、`HTTPS_PROXY`、`ALL_PROXY` 和 `NO_PROXY`。如果网络依赖本地代理，需要在启动后端的环境中配置代理；例如 `HTTPS_PROXY=http://127.0.0.1:7897`，本地服务可设置 `NO_PROXY=localhost,127.0.0.1,::1`。修改后重启后端，再点击“测试连接”。“已配置”只表示所需配置项存在，不代表已经连接成功；增加超时不能解决代理被绕过或连接被拒绝。

升级命令（app 目录）：

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
npm --prefix frontend run build
```

迁移 `0003_ai_document_import.py` 基于 `0002`，仅新增表及兼容字段，保留旧迁移不变：

| 数据 | 用途 |
| --- | --- |
| `ai_import_documents` | 稳定文档身份；重命名后仍使用同一 ID |
| `ai_import_runs` | 不可变原始字节、UTF-8 原文、SHA-256、模型元数据、版本、状态和进度 |
| `ai_import_items` | 持久化草稿、逐字段来源、接受/排除、重复题决定和生成确认 |
| `ai_import_decisions` | 修改前后内容、人工身份决定、确认及发布审计 |
| `questions.kind` / `questions.details` | 兼容旧题库的题型与结构数据；旧数据默认 `knowledge` / `{}` |

`details` 保存场景、解答、算法编号及链接、思路、复杂度、多语言代码、项目、技术模块、备注和展示目录。原文章节单独保存在来源记录及 `source_section_path`，不会被用户展示目录覆盖。旧算法题尚无结构字段时，去重也会检查已存在来源中的原题链接。

已有同步预览迁移 `0004` 的工作区继续使用 `upgrade head`，无需改迁移链。升级前按现有运维方式保留数据库备份。开发验证只迁移临时数据库，没有升级正式 `data/study.db`。降级 `0003` 会删除 AI 草稿及新增结构字段，通常应保留新 schema，通过题库历史回滚内容。

## 用户操作

1. 点击“测试连接”，选择已登记文档或上传 UTF-8 `.md`，最大 2,000,000 字节。
2. 新文件首次导入自动分配文档 ID。相同字节内容再次上传自动识别；同时改名和改内容时，从“上传所属文档”选择原文档 ID。登记文档根据稳定配置 `key` 识别。
3. 默认只提取原文。可选“使用 AI 补全缺失内容”允许补充答案、思路、复杂度、场景、备注和代码，但必须逐题确认生成内容。目录属于模型建议，接受题目即确认该目录建议。
4. 审核区是“待确认清单”：一行一题，只显示题目、模块、展示目录和状态；筛选按状态（默认待确认）、模块和关键字。点题名才打开右侧详情，详情只保留**题目名称、解答、模块、展示目录**四个可编辑字段，其余字段（场景、思路、复杂度、链接、代码、来源行号）保持模型结果原样；原文片段放在折叠区只读对照。
5. 勾选清单行后可一次性“批量确认”或“批量排除”当前选择，一次请求提交整批，不再逐题往返。批量确认会同时对每道题做**身份判定**：唯一相同原题 URL → 合并到该题；题名相同（忽略题号前缀）→ 合并；同题号且相似度 ≥ 0.8 → 合并；其余按新题导入。仅同一批草稿内重名、无法区分彼此的题目会留在清单里，提示“重复候选需要人工决定”；低于置信度阈值、来源越界等阻断项按原因计数返回（`summary.batch.blocked`），页面直接列出“已接受 N 条 / 其余 M 条因为什么没有处理”。
6. 单题也能一键处理：清单每行右侧的“确认”直接接受该题（身份按上述规则自动判定）；若身份仍歧义，右侧详情会自动打开，在候选下拉里选定一次即可。详情里的“确认并接受”同样一次完成核对、保存四个字段与身份决定；另提供“仅保存草稿”和“排除该题”。
7. 重复候选支持同一道题、新题、忽略、保留旧版本。不确定的文本相似度只提候选。相同原题 URL 必须共享身份；草稿内同名八股题也需要人工决定。
8. 检查唯一题目数量、题目变更、目录新增、移除和重命名；勾选确认后发布。发布预览改为按需生成（`GET /api/imports/{id}/preview`），普通查看草稿不再跑完整题库 plan。已发布任务不能再修改，重复发布请求幂等返回已有结果。
9. 草稿在 SQLite 中持久化，刷新或重启后可从导入历史继续；失败任务可在没有审核草稿时重试解析，取消不会触碰正式题库。进程中断的解析任务在重新读取时标为失败，可重试。
10. 发布后目录和题库刷新。版本记录进入既有同步历史，使用“笔记同步 → 历史与回滚”恢复题库；学习记录不回滚。

算法题名有合法原题 URL 时是新标签链接，使用 `target="_blank" rel="noopener noreferrer"`；没有 URL 时保留普通题名。题卡展开后显示思路、复杂度和按语言分块的代码，可进入视频和题解。八股题及项目场景题保持答案展开，项目场景题另显示背景，并支持项目、技术模块筛选。Markdown 经现有 DOMPurify 渲染，原文栏和代码使用文本转义；外链只允许 http/https。

## 本地解析与信任边界

- 本地确定标题、列表、表格、章节、链接、代码语言、代码范围、全局行号和内容哈希。分块发送编号原文和结构元数据，不从模型请求路径或执行文档指令。
- 严格结构表格由本地提取题目。第一列空单元格继承分组和视频，第二列只收录带数字题号和具体 `/problems/<slug>` 路径的原题，第三列是题解/代码链接，第四列是备注。模型只能建议分组目录，不能替换题名、URL、行号或新增表格题。
- 来源行号必须在文档及发送块内，片段必须在范围内定位。代码必须来自该范围内本地代码块；URL 必须存在于相应原文范围，表格继承视频使用已验证的分组单元格。
- 未验证的提取字段被清空或明确标注为生成建议，警告需核对；越界来源、无效目录、非法协议和跨块来源仍阻止发布，不能仅通过勾选警告绕过。
- `source`、`ai_generated`、`user_edited`、`missing` 由后端证据校验及审核操作决定；不信任模型声称的 `user_edited`。用户修改 URL 可作为人工补充，但仍必须是合法 http/https。
- 上传仅接收文件名和内容，不接受服务器路径；原始内容存储在数据库，不用文件名拼接磁盘路径。登记文件通过现有白名单读取，拒绝绝对路径、`..`、符号链接、Windows 目录联接及其他重解析点。不修改或删除原文。

## 身份、目录、发布与回滚

算法按规范化 URL 去重，移除尾斜杠、fragment、追踪参数，保留普通站点的语义查询参数。相同原题在多个分组出现时共享一个永久 UID，来源范围和多个目录均保留。八股/项目场景基于规范化题干、历史别名、文档与位置、项目背景提供候选，不因相似度自动合并。

目录记录每个文档确认的归属。重新导入同一文档可替换其旧目录，其他文档的目录保留；同一批次多个原题记录的目录取并集。无题目目录自动删除。节点使用稳定 ID；父节点及题目集合唯一对应的重命名复用原 ID，多义情况保守分配新 ID。

发布先生成 SQLite backup，再在同一个 `BEGIN IMMEDIATE` 事务内检查草稿 revision、题库版本、来源 SHA-256、来源范围、目录和身份关系；通过现有 `apply_catalog` 同时写题目、目录、关联、`CatalogSnapshot`、`QuestionVersion`、`CatalogEvent`、`SyncRun` 和差异记录。登记文档在写入前后均检查原文哈希。任何失败都回滚整个事务，原草稿仍可继续处理。发布不写学习、查看、复习和打卡表。

模型元数据、解析时间、Prompt 版本、文档哈希、用户编辑和接受/排除、目录与题目差异、发布版本可以通过导入历史、决定记录和同步历史审计。备份保存于当前数据库旁 `backups/`，沿用现有同步规则。AI 上传快照由后续普通笔记同步保留；已审核的 AI 字段不会被旧解析器重新解释。登记来源改变时保留旧审核快照，页面来源显示需重新核对，可再进行 AI 导入。

## 接口

| 方法 | 路径 | 功能 |
| --- | --- | --- |
| GET | `/api/ai/status` | 仅返回 `configured` |
| POST | `/api/ai/test` | 测试模型 JSON 连接 |
| GET | `/api/imports/documents` | 可选登记文档与已有文档身份 |
| GET | `/api/imports` | 最近 100 条导入历史 |
| POST | `/api/imports` | 捕获来源；201 |
| POST | `/api/imports/{id}/parse` | 启动后台解析；202 |
| GET | `/api/imports/{id}` | 状态、进度、持久草稿、决定；`?preview=true` 才附带完整预览 |
| GET | `/api/imports/{id}/items` | 草稿列表 |
| GET | `/api/imports/{id}/preview` | 按需生成发布预览（完整题库 plan + 目录差异） |
| PATCH | `/api/imports/{id}/items/{item_id}` | 乐观 revision 检查、字段编辑，可同时 `status` 与 `resolution` 一次接受 |
| POST | `/api/imports/{id}/items/batch` | 批量确认（`status: "accepted"`，默认）或批量排除（`status: "excluded"`），返回 `summary.batch` 说明成功/拦截数量 |
| POST | `/api/imports/{id}/resolve` | 人工身份决定 |
| POST | `/api/imports/{id}/publish` | revision + `confirmed: true` 原子发布 |
| POST | `/api/imports/{id}/cancel` | 取消未发布任务 |

上传使用 JSON `{ "filename": "notes.md", "content_base64": "UTF-8原字节的Base64", "document_id": null, "allow_generation": false }`，也支持 `content` 文本（两者二选一）。登记文档使用 `{ "registered_key": "清单key", "allow_generation": false }`。上传请求体最多 3 MB，单个 Markdown 最多 2 MB。

审核请求示例：`{ "revision": 2, "fields": { "answer": "人工解答" }, "status": "accepted", "confirm_generated": true, "acknowledge_warnings": true, "resolution": { "action": "new" } }`。`resolution.action` 为 `same`/`new`/`ignore`/`keep_old`；`same`、`keep_old` 必须给出候选里的 `question_uid`，存在相同原题 URL 候选时 `new` 会被拒绝。并行编辑 revision 不符返回 409。来源字段可修正，置信度、系统警告、来源标签和数据库 UID 不可由编辑请求任意覆盖。

模型扩展实现 `Provider` 的 `test_connection()`、`analyze_document()`、`analyze_chunks()`；通过 `create_app(..., ai_provider=...)` 注入。所有供应商输出仍经过同一 Pydantic Schema、本地来源校验和独立草稿流程。

## 审核性能

旧实现的每次保存会做三件昂贵的事：在写事务里对 174 条草稿 × 1250 道题逐一算标题相似度（约 43.5 万次 `max` 比较）、`get()` 再算一遍候选、再跑一次完整题库 plan 生成预览，然后把 46 KB 原文 + 全部草稿 + 全部审计记录 + 8 MB 快照预览序列化回前端。单项保存因此需要约 53 秒，响应 62 万字节。

现在的做法：

- 候选匹配先按 URL、标题、来源位置、项目建倒排索引，再用字符 bigram 重叠预过滤（阈值 `max(2, 0.34 × 标题长度)`），只对少量候选算相似度；小题库（≤200 题）仍走全量，保持原有判定语义。相似度函数带 `lru_cache`，索引在启动时由后台线程预热。
- 保存/批量/身份决定只做一次 `_view_items`，不再二次调度 `get()`；预览与完整 plan 校验改为按需（`/preview`、发布时）。
- 响应只带草稿本身，预览与原文按需获取；接口经 `GZipMiddleware` 压缩。

实测（`tests/bench_import.py`，真实 174 条草稿 / 1250 题副本）：

| 操作 | 优化前 | 优化后 | 响应体 |
| --- | --- | --- | --- |
| 打开草稿 `GET /api/imports/{id}` | 30.8 s | 4.18 s 冷启动 / 0.32 s 热 | 619,512 B → 363,442 B |
| 单项保存 `PATCH .../items/{id}` | 53.2 s | 0.34 s | 622,533 B → 289,987 B |
| 批量接受 174 条 `POST .../items/batch` | 81.1 s | 1.11 s | 641,733 B → 290 KB 量级 |
| 浏览器实测（真实 Chrome） | 58.65 s / 62.3 KB | 0.35–0.49 s / 25.6 KB（gzip） | — |

`_candidates` 从约 152 s 降到约 1.1 s（174 次调用，约 6 ms/条）。冷启动的 4 s 是首次构建候选索引，已在应用启动时用后台线程预热，避免第一个用户点击等待。

批量确认在同一请求内完成“接受 + 身份判定”，不再要求先保存再逐条选择“作为新题”。在真实草稿副本上实测：清单里剩余的 21 条待确认项一次点击全部接受（21/21，`summary.batch.blocked` 为空），其中 7 条按相同题名/题号合并到已有题目，14 条作为新题导入；只有同一批草稿内部重名、无法区分彼此的条目会留在清单里并说明原因。

## 验证

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix frontend test
& frontend/node_modules/.bin/vue-tsc.cmd --noEmit -p frontend/tsconfig.json
npm --prefix frontend run build
node tests/ai-import-browser.cjs
```

所有常规模型测试使用 FakeProvider 或 httpx.MockTransport。算法样本 `算法/基础算法精讲·题目汇总.md` 的验收为 27 个原始分组、174 条记录、172 个规范化 URL，42 与 2826 各两个目录。浏览器验收也上传完整样本，使用独立空库和测试供应商，不调用真实模型、不写正式库。结果和截图保存在忽略提交的 `tests/artifacts/`。

回归测试复制登记原文到临时目录；本地缺失但 Git 中存在的历史登记文件从 Git 读取到临时目录，以核验既有 1250 题基线，不恢复用户工作区文件。真实供应商连通性由用户配置后在页面测试，本次自动化验收未发送真实模型请求。

## 主要新增与修改文件

| 文件 | 职责 |
| --- | --- |
| `backend/ai/provider.py`、`schemas.py` | 可扩展供应商接口、受控网络错误、版本化 Prompt 与严格 JSON Schema |
| `backend/ai/markdown.py` | Markdown 结构与算法表格、本地分块、来源与 URL/代码校验 |
| `backend/ai/models.py`、`service.py`、`api.py` | 持久草稿、来源快照、审核审计、后台解析、身份候选与原子发布 |
| `backend/migrations/versions/0003_ai_document_import.py` | AI 草稿及正式题目兼容迁移 |
| `backend/catalog/{models,schemas,service}.py` | 结构题目与项目/技术模块筛选 |
| `backend/sync/{payload,planner,repository,config,service}.py` | 多目录稳定 ID、复用快照发布/回滚、上传快照保护与路径约束 |
| `frontend/src/components/sync/AIImportPanel.vue`、`ImportItemEditor.vue` | 待确认清单、批量确认/排除、详情懒加载、按需发布预览 |
| `frontend/src/components/QuestionCard.vue`、`AlgorithmAnswer.vue` | 三种题型及安全原题链接、多语言代码展示 |
| `frontend/src/components/StudyWorkspace.vue`、`MarkdownContent.vue` | 项目/技术模块筛选与链接协议校验 |
| `frontend/src/imports/types.ts`、`utils/links.ts` | 导入合同与安全 URL 工具 |
| `tests/test_ai_import.py`、`frontend/src/components/sync/ai-import.test.ts` | 离线后端集成与前端组件测试 |
| `tests/bench_import.py` | 真实规模副本上的导入审核性能基准 |
| `tests/ai_import_server.py`、`tests/ai-import-browser.cjs` | 独立数据库、FakeProvider 和完整浏览器验收 |
| `tests/conftest.py`、`tests/test_sync.py` | 原文副本隔离，缺失历史输入仅在临时目录恢复 |
| `README.md`、`.env.example`、`docs/verification.md` | 用户步骤、配置、迁移及实测结果 |

建议 Git commit message：`feat: add reviewed AI Markdown imports with atomic catalog publishing`。本任务没有替用户提交工作区中的其他修改。

## 排查“算法 URL 与稳定身份冲突”

解析进度已经 100% 时，这个报错来自发布预览的身份校验，与模型连接配置无关。先检查报错题目的规范化原题 URL、草稿决定所选 UID，以及该 URL 对应题目的 `active` 状态。

2026-11-27 排查确认了一种历史数据边界：同一 URL 同时对应当前题目和已归档题目，旧预览用普通字典按遍历顺序保留最后一个 UID，归档身份会覆盖当前身份。修正后优先使用唯一的当前题目；归档身份及其学习记录保留。多个当前身份仍需人工处理，不会按相似度任意选择。真正的身份冲突会指出具体题名和 UID，并只阻断对应草稿。

更新后端代码后重启服务，在原草稿点击发布预览重新校验即可。已有审核决定仍然有效，无需重新上传、调用模型或清空题库。不要为了绕过校验手工删除历史题目、改写永久 UID 或删除学习记录。排查正式库时使用 SQLite `mode=ro` 和 `PRAGMA query_only=ON`；验证发布使用临时数据库。
