# 笔记同步

修改原始 Markdown 后，通过“扫描 → 差异预览 → 人工处理 → 确认发布”更新题库。服务只读取原文，扫描阶段不切换正式题库；不生成答案、不改写题干、不调用模型或外网。

## 使用

1. 编辑登记的原始笔记并保存。
2. 页面顶部打开“笔记同步”，点击“检查笔记更新”。无变化时显示“当前题库已是最新版本”。
3. 核对扫描文件、变更明细和覆盖统计。答案使用行级差异展示，HTML 与脚本以文本呈现。
4. 对改题名或多位置匹配选择旧题身份及候选位置，再选择“同一道题”“新题”“原题已删除”或“暂不处理”。来源消失可选择保留旧快照；答案删除和文件拆分/合并需要明确确认。暂不处理仍会阻止发布。
5. 所有阻断项处理后，勾选核对确认，再点击“确认发布新版本”。预览后原文、配置或正式版本发生变化时，会要求重新扫描。

### 分组处理异常

异常按后端稳定的 `reason_code` 分组（`details.reason_code` 优先，否则用异常 `kind`），同一原因只在分组头部显示一次名称、数量和说明，列表行里不再重复。每行只保留复选框、旧题名称、当前决策状态（未处理 / 待应用：保留旧快照 / 已处理）和“查看详情”。

- 每个分组每页固定 10 条，由服务端分页：上一页、下一页、第 x / y 页、分组总数。切换页面不会清空已选数据，后台重算后仍停留在当前页和当前筛选。
- 详情默认不加载：点击题名或“查看详情”才请求该条异常（来源文件与行号、候选匹配、原题摘要、异常说明、已有决定），关闭后缓存到下次重算，不会在列表里预渲染全部详情。
- 选择有三种明确的作用范围：
  - 单条选择；
  - “全选本页”只影响当前显示的 10 条，取消也只取消当前页；
  - “全选当前分组 N 条”选择该原因下符合当前筛选的全部数据，提示“已选择‘当前原文无法定位’分组的全部 137 条数据。”；取消其中一条后提示“已选择当前分组中的 136 / 137 条。”
  - 顶部另有“全选全部待处理异常（N 项）”，与分组选择分开显示作用范围和数量。
- 全选分组不会把几百个 key 下载到浏览器：选择状态记为 `mode: "all_matching"` 加 `excludedKeys`，提交时只发送筛选条件与排除项，由后端展开成具体决定。
- 选择只改变本地状态，底部固定批量栏立即显示“已选择 N 条”“有 N 项决定尚未应用”，可逐项撤销或“撤销全部决定”，然后点击“应用 N 项决定”一次提交。提交期间按钮显示“正在提交…”并禁用，避免重复提交。
- 批量栏按钮按当前分组允许的操作出现（见下表），不支持的操作不会显示；选择“全部待处理”时只保留所有分组都支持的操作。

| 异常类型 | 允许的批量操作 |
|---|---|
| source_missing | keep_snapshot / deleted / defer |
| answer_removed | accept / defer |
| file_split、file_merged | accept / defer |
| title_matching、multiple_locations、identity_conflict、resume_conflict | 需要旧题身份或候选位置，请在详情中逐条处理（批量只允许 defer） |

批量标记“原题已删除”前会先请求影响面估算，显示“本次将处理 N 条决定（N 个来源）”“处理后没有当前有效来源的题目 N 道”“还有其他来源的题目 N 道”，并说明只修改预览草稿，正式题库要到发布时才更新；确认后才提交。批量标记删除只影响暂存题库，题目永久 UID 与学习记录不会被物理删除。

一次批量操作只发出一个请求（显式决定超过 2000 条时安全分批），后台只重新计算一次。提交后提示“N 项决定已保存，正在重新生成预览…”，可以关闭弹窗继续学习；完成后提示“预览已更新：N 项待处理”，并刷新分组数量与当前页。提交失败时本地决定保留，可直接重试。

### 异常列表与统计

默认只加载未处理异常，按分组统计条数；进入页面只请求分组统计和当前分组第一页。已处理区域折叠，展开后才请求数据，折叠时不创建子组件。列表使用 `anomaly.key` 作为稳定标识，不使用数据库自增 id。选择变化、翻页、展开详情都不会触发 `/version`、完整 anomalies 或完整 changes 请求；切换筛选时会取消过期请求，避免旧响应覆盖新数据。


### 状态轮询

只有 `scanning`、`parsing`、`resolving`、`publishing`、`rolling_back` 这些活动状态才每秒轮询一次轻量状态；`ready`、`blocked`、`failed`、`published`、`no_changes` 停止轮询。打开弹窗不会触发持续轮询，页面隐藏时暂停，重新获得焦点时立即刷新一次；同一时间只允许一个状态请求，组件卸载时清理定时器与未完成请求，旧响应不会覆盖新状态。网络错误按指数退避，最长 30 秒。

扫描期间可收起面板继续阅读。发布后刷新目录、题目与来源，保留当前题目 UID、答案展开状态及窗口位置；当前题目归档或离开原筛选范围时提示原因。同步刷新不会触发查看、打卡或复习操作。

“历史与回滚”列出操作记录与可用版本。选择目标并确认后，恢复该版本的题目、答案、来源、目录、简历知识点与项目关联。学习表不随题库回滚，新版本中才出现的题目也保留历史身份及学习记录，后续再次同步能够恢复。

## 异步重算与版本一致性

`POST /api/sync/runs/{run_id}/resolutions` 现在是短事务 + 后台任务：

1. 写事务内校验异常类型、允许的操作、同步互斥锁，幂等 upsert `SyncResolution`（相同决定直接跳过，不增长版本）。
2. `decision_revision += 1`，状态置 `resolving`，接口立即返回 `202` 与 `queued` / `accepted`。
3. 后台线程在只读事务里取回 staged 的解析结果和已保存决定，然后在写事务之外执行完整 `plan()`。
4. 计算完成后再开短事务：如果 `decision_revision` 已经变化就丢弃旧结果并重新计算一次（多次快速提交因此合并为一次有效计算）；否则写入 `SyncPreview`、更新 `preview_revision`、按稳定 key 增量更新 `SyncChange` / `SyncAnomaly`，状态变为 `ready` 或 `blocked`。
5. 前端轮询到稳定状态后只刷新统计和当前页。

完整 `plan()` 不再持有 SQLite 写事务，所以重算期间学习进度、查看答案、打卡和复习写入不会被阻塞。`SyncService` 复用原有的单线程 executor，不会创建无法管理的线程；同一任务同时只有一个有效计算。

发布要求同时满足：`status == ready`、`summary.canPublish`、`preview_revision == decision_revision`、没有未解决阻断异常、当前正式题库版本等于 `base_version`、原文与配置在预览后未变化、后台重算已完成。任一不满足都会拒绝并提示。

应用重启时，lifespan 启动阶段调用 `recover()`：`resolving` 的任务重新入队并继续计算，其他残留活动状态标记为 `failed`，不会永久停留在处理中；已被其他存活进程持有的任务不受影响。

## 文件范围与配置

默认根目录为 `D:\桌面\interview-notes`，显式文件清单为 `importer/notes.json`，目前登记 28 个文件。根目录和配置位置可通过 `.env` 的 `NOTES_ROOT`、`NOTES_SYNC_CONFIG` 调整；相对配置路径以 app 目录解析。HTTP 请求不能指定扫描路径。

每条登记项包含唯一且长期保留的 `key`、根目录内的 `path`、历史路径 `aliases`、`role`、`module`，以及可选的 `frequency_file`。`role` 为 `questions`、`frequency`、`resume_index` 或 `resume`。

- 重命名：保留 key，更新 path，加入旧路径别名。
- 拆分：为新增片段登记独立 key；可让一个片段保留原 key。
- 合并：登记目标文件，保存原路径别名；旧文档和题目历史保留。
- 删除：删除原文件或从清单移除，预览中确认来源变化，选择保留快照或归档题目。

已知旧 Java 名称继续支持。题目匹配独立于历史文件名和行号，能够在两个当前 Java 文件中寻找实际原题。

只读取登记的 Markdown，拒绝绝对路径、`..`、根目录逃逸、符号链接和 Windows 目录联接。排除 `.git`、依赖、app 产物、备份、测试、临时文件与截图目录。简历索引引用也只能访问捕获的登记内容，不能让旧解析器打开其他文件。

文件 SHA-256 决定内容是否变化；只改变修改时间不会产生新版本。已验证且哈希未变的来源复用，避免一次局部修改引入其他文件中的无关链接。频率依据与简历索引独立参与扫描。

频率按各处来源的当前依据汇总。重点梳理从 P0 调为 P2、算法星级减少或移除分级时，旧的聚合频率不会掩盖下调；其他未变来源的答案保持原样。

## 身份与来源

现有 `questions.id` 原样保留，首次迁移令 `question_uid = legacy_question_id = id`。学习、每日查看、打卡与复习记录继续使用这个永久身份。当前题干、规范化文字、文字指纹与历史别名单独保存。

匹配先检查旧 ID、规范化文字与历史别名。文档、章节、上下文指纹和相似度提供人工候选，不会强制合并不确定题目。回滚后仍使用全局保留的题目别名和文档身份。

每处来源保存稳定文档身份、文件与章节、行号、原始 Markdown、简要/完整答案、来源及切片哈希、链接/缺答案/无法定位标记、解析器与题库版本、最后成功定位版本。答案按已识别问题与章节边界截取，代码块中的标题不作为问题边界；答案内部的相关题链接不会自动变成新答案来源。

题目状态包括 `active`、`source_missing`、`answer_missing`、`link_only`、`retired`、`pending_resolution`。未确定的状态留在暂存区。来源消失保留旧快照，恢复后可重新激活；历史题目不会物理删除。

`long和int可以相互转换吗` 与 `为什么String是不可变的？` 继续保留旧快照。String 的答案正文虽能在当前 final 章节对照，但不会仅凭正文相同自动绑定到另一个问题。来源面板显示异常、旧行号、最后定位信息与快照版本。

## 模块与数据库

```text
backend/sync/
  config.py       登记文件、路径检查、只读捕获、内容哈希
  identity.py     永久身份、文字指纹、状态和来源标记
  parser.py       隔离的旧解析器、Markdown 提取、索引和频率
  payload.py      目录、统计、来源与答案边界校验
  planner.py      匹配候选、人工决定、差异与风险
  repository.py   不可变快照、SQLite 备份、事务发布、索引事件
  service.py      后台任务、互斥、预览重算、发布、回滚
  staging.py      zlib 压缩的预览载荷、按稳定 key 增量 upsert
  api.py          FastAPI 路由、异常分页与批量决定校验
frontend/src/
  stores/sync.ts                同步状态、批量选择、轮询、发布后刷新
  sync/types.ts                 同步类型、允许的操作与状态文字
  components/sync/              入口、对话框、汇总、差异、人工处理和历史
importer/notes.json             可维护的文件清单
```

迁移 `0002` 在原表上补充身份和来源字段，并建立 11 张表；迁移 `0004` 增加异步预览所需的两处结构：

| 表 / 列 | 用途 |
|---|---|
| note_documents | 稳定文档 ID、路径别名、大小、mtime、哈希、内容版本与上次解析内容 |
| question_aliases / question_versions | 永久身份的历史题干、指纹与题目版本 |
| catalog_snapshots | 完整题库及文件清单快照，供回滚使用 |
| sync_runs / sync_changes / sync_anomalies / sync_resolutions | 暂存、差异、异常与人工决定 |
| sync_runs.decision_revision / preview_revision | 决定版本与已生成预览版本，发布前必须相等 |
| sync_previews | 按 revision 保存的 zlib 压缩预览载荷与报告，避免重写 `sync_runs.staged` 的大 JSON |
| sync_mutex | 同一时间只运行一个扫描、发布或回滚 |
| catalog_events / rag_chunks | CatalogPublished 事件与未来增量索引元数据 |

`sync_changes` 增加 `(run_id, key)` 唯一索引，重算时按稳定 key upsert 并删除消失项，不再先清空整表再重建。不可变扫描结果（manifest、parsed candidates）留在 `sync_runs.staged`，可变部分（decisions、payload、report、changes、anomalies）分开保存，保存决定时不再重复写入未变化的原文。

发布前使用 SQLite backup API 保存一致性备份，位置在当前数据库同级的 `backups/`。事务内写入题目版本、来源、目录、简历及项目关联、统计、事件和当前版本指针，失败则整体回滚。学习相关表不在发布写入范围。历史版本回滚使用题库快照，不恢复整份旧数据库，避免覆盖之后的学习记录。批量“原题已删除”仍只影响暂存题库，不物理删除学习记录和题目永久身份。

已发布历史保留差异、异常、决定及不可变快照，重复的解析暂存内容释放。首次扫描同时登记旧版本的可用本地发布快照；缺少完整旧快照的版本不会显示可执行的回滚按钮。

## 接口

| 方法与路径 | 用途 |
|---|---|
| POST /api/sync/scan | 后台扫描；重复请求复用正在运行的任务 |
| GET /api/sync/runs/{run_id} | 阶段、进度、文件、统计与结果 |
| GET /api/sync/runs/{run_id}/changes | offset/limit 分页，可按 risk/kind 筛选 |
| GET /api/sync/runs/{run_id}/anomalies | `page`/`page_size`（默认 10，上限 200；兼容 `offset`/`limit`）、`reason_code`（或旧参数 `kind`）、`status=unresolved/resolved/all`、`blocking`、`resolved`、`include_details`；返回紧凑 `items` 与 `page`、`page_size`、`total`、`total_pages`、`reason_code`、`overall_total`、`unresolved`、`resolved`、`warnings`、`by_kind` |
| GET /api/sync/runs/{run_id}/anomalies/groups | 只返回按 `reason_code` 分组的分组统计 `items[{reason_code,total,blocking,resolved}]` 与总体计数，首屏不必加载任何明细 |
| GET /api/sync/runs/{run_id}/anomalies/detail?key= | 单条异常的完整 details 与已保存决定，仅在展开详情时请求 |
| GET /api/sync/runs/{run_id}/anomalies/keys | 兼容保留：只返回符合筛选条件的 key（新的分组全选不需要调用） |
| POST /api/sync/runs/{run_id}/resolutions/impact | 估算批量删除/保留的影响面，不执行 `plan()`；支持 `decisions` 与 `batches`（条件选择） |
| POST /api/sync/runs/{run_id}/resolutions | 保存一批人工决定并立即返回 `202`，后台重算预览；`decisions` 与 `batches` 可同时出现，条件选择在服务端展开 |
| POST /api/sync/runs/{run_id}/publish | 校验预览未过期并发布 |
| POST /api/sync/versions/{version_id}/rollback | 恢复历史题库内容 |
| GET /api/sync/history | 操作分页、历史版本和回滚可用性 |
| GET /api/catalog/version | 轻量状态：版本、状态、run_id、上次同步、索引状态、revision、busy；不含 report |
| GET /api/catalog/versions/{version_id}/report | 按需读取完整发布报告 |

`/api/catalog/version` 不读取题库 payload、不重新哈希全部 Markdown：先 stat 登记文件，只有 mtime/size 变化才计算该文件的哈希，并按（文件状态、已发布清单）缓存结果。稳定状态下每秒轮询返回约 245 字节、耗时约 10 毫秒。检查笔记内容变化仍由“检查笔记更新”触发。

服务和启动脚本绑定 `127.0.0.1`，限制 Host 与跨站写请求。暂存差异使用转义文本，不执行笔记中的脚本。大于 1 KB 的响应启用 gzip。

## 覆盖统计与未来 RAG

无专属原题与部分覆盖由简历索引的实际关联和标记计算。补充原题后，应一并维护索引原题表、覆盖关联、声明数量与缺口文字。关键词、代码中的出现或说明性标题不自动算作专属原题。

缺独立答案、仅链接、无法定位和题目总量按每个版本的实际来源与永久 ID 计算，各分类可能重叠，不能直接求和作为题目总数。

RAG 元数据保存文档 ID、question_uid、来源/切片哈希、catalog_version、last_indexed_version、rag_index_status。发布事务创建 CatalogPublished 事件，区分新增、替换、停用和未变切片；目前没有模型、嵌入或索引服务调用。题库发布成功后显示“题库已更新，AI 索引待重建。”未来索引失败不会撤销正常的题库发布。

## 验证

运行 `scripts/verify.ps1`，依次执行 pytest、Vue 组件测试、生产构建、原学习流程浏览器回归和同步专项浏览器验收。

`tests/test_sync.py` 覆盖迁移、哈希无变化、任务复用、行号与文件移动、题名人工匹配、歧义阻断、答案差异/删除/边界、来源丢失恢复、失败回滚、发布幂等、学习数据保留、文件拆分/合并、多来源局部更新、真实 28 文件副本和动态覆盖统计，以及新题回滚后恢复同一身份。Windows 使用真实目录联接测试越界拒绝。

`tests/test_sync_async.py` 覆盖异步预览：126 条决定只执行一次 `plan()`、接口先返回 202、后台计算期间学习进度仍可写入、`decision_revision` 变化时丢弃旧结果并合并、重复提交幂等、失败后重试、重启后 `resolving` 恢复、发布拒绝版本不一致、异常分页/筛选/统计/keys、影响面估算不触发 `plan()`、轻量 version 不返回 report 且不读取 Markdown、批量删除后题目身份与学习记录保留。

`tests/test_sync_selection.py` 覆盖分组统计、服务端分页（默认 10 条、`total_pages`、兼容 offset/limit）、紧凑列表不含 details、按 key 懒加载详情与未知 key 422、condition-only 批量（`all_matching` 排除单条后数量正确）、显式 key 与条件选择同一请求合并、按 `reason_code` 拒绝无效批量操作且不触发 `plan()`、空筛选 422、批量影响面估算，以及 137 行整组展开排除 2 条后得到 135 条且保留旧题身份。

`frontend/src/components/sync/sync-batch.test.ts` 覆盖分组只显示一次原因、每页 10 行、全选本页 10 条、跨页保留选择、整组 `all_matching` 137 条且不请求 keys、整组排除一条显示 136/137、整组批量只发一个请求且 `batches` 内容正确、不支持的操作不显示、待应用与撤销、详情懒加载并缓存、选择变化零请求、失败保留选择可重试、resolving 进度与稳定状态停止轮询。

`tests/sync-browser.cjs` 对笔记副本和独立数据库执行要求的 12 个场景，并检查桌面/手机布局、差异安全、错误/空变更/阻断/成功状态、键盘焦点、控制台与外网请求。报告在 `tests/artifacts/latest-sync-browser.json`。测试备份经完整性与哈希核验后清理，保留审计记录、最终数据库、修改副本及截图；正式数据库的备份不受该测试清理影响。

`tests/bench_sync.py` 在正式数据库的副本上复现真实规模并输出请求大小与耗时，供性能验收使用。

正式扫描基线、迁移和测试结果见 [verification.md](verification.md)。
