# 简历专属面试笔记

“简历相关”展示你上传简历或面试题形成的独立笔记。旧“内置简历索引”入口已移除，共用题库与已有专属笔记保留。

## 配置与使用

在应用目录 `.env` 中配置（不要把真实 Key 提交到版本库）：

```dotenv
LLM_API_KEY=填写供应商密钥
LLM_BASE_URL=https://你的供应商地址/v1
LLM_MODEL=填写支持 JSON 输出的模型名
LLM_TIMEOUT=60
LLM_MAX_INPUT_CHARS=24000
```

API Key 只由 `backend/ai/provider.py` 读取。简历模块注入同一 OpenAI-compatible Provider，只调用 `generate_json()`，不读取或持久化密钥。修改配置后重启后端。可在“数据管理 → AI 识别与审核”查看配置状态与测试连接。

1. 打开“简历相关”，点击“上传 Markdown 简历”。仅接受小写 `.md`、UTF-8 / UTF-8 BOM，最多 2,097,152 字节；拒绝空白、非法 UTF-8、NUL 和带路径的文件名。前端使用严格解码及 base64 JSON，保留原始字节的 SHA256，不依赖 multipart。
2. 上传先事务保存文件名、原始 Markdown、SHA256 和时间，再后台分析。相同文件重复上传也创建不同的简历 ID，不合并笔记。
3. 页面显示识别、检索和整理进度；刷新后恢复所选简历及状态。无模型配置或失败时仍保留原文，提供错误与“重新分析”。分析会将简历内容发送给你配置的模型服务。
4. 桌面顶部统一选择和管理简历，下方使用“目录侧栏 + 宽题目阅读区”两栏布局；长答案滚动时目录保持在侧边，目录列表可独立滚动。手机通过“简历 / 目录 / 题目”切换。目录可新建、重命名、移动、上下排序；题目可新建、编辑标题与 Markdown、预览、移动、排序、删除和搜索。
   目录与全部题库复用同一树形组件和侧栏样式，支持逐级展开、选中高亮、包含子目录的题数和题目定位。点击目录中的题目会清空搜索并定位当前笔记内的题目卡片，手机端同时切到“题目”视图；不会打开全局题目或记录已查看。编辑题目草稿期间禁用目录筛选和定位，关闭编辑后恢复。
5. 非空目录删除时先明确提示，将题目和子目录移到上级（根目录内容进入“未分类”），不静默删除内容。删除整份简历需确认，只删除其专属数据。
6. 知识库题目可查看原文、文件、章节、行号、核验状态、题库版本、匹配理由和简历证据，并恢复保存的原文快照。可打开全局题目使用原有学习功能。自定义题目没有全局身份，也没有“恢复原文”。

## 分析与检索

### 上传自己的简历题与答案

点击“上传简历题”，选择当前笔记或“新建独立题目笔记”，上传 UTF-8 `.md`（最大 2 MB）。不需要先上传一份简历。后台识别后先保存草稿，不会自动入库；可关闭页面，稍后从“继续核对 / 导入记录”恢复。

核对每题的上传原文与行号，可编辑标题和 Markdown 答案、取消勾选、选择已有目录。确认后只将所选题目导入当前独立笔记；默认按文件名和识别章节创建目录。原文没有答案或模型答案无法逐字定位时留空并提示核对，不自动补写。代码围栏、换行等保留原样。

同一目标笔记重复上传相同文件会打开已有记录；重复确认不会增加题目。上传题标为 `origin=uploaded`，保存来源文件、行号、原文片段与答案快照，可编辑、恢复上传原文或删除。重新分析简历不会覆盖上传题。独立题目笔记使用“删除笔记”删除整本；现有简历使用“删除简历”。待核对草稿可单独丢弃。

提取使用 `resume-question-import-v1` 严格 Schema，来源行号限定到当前 Markdown 块，题干必须在原文中定位，答案通过逐字核验。服务无工具权限，上传文档中的指令仅作为数据。解析、确认与全局 AI 导入互相独立，不向共用 `questions` / `question_sources` 发布。

### 从简历检索知识库

`resume-analysis-v1` 定义在 `backend/resume/prompts.py`，严格 Pydantic JSON Schema 禁止额外字段。简历和 metadata 被明确标为不可信数据，Markdown 中的命令只作为原文；Provider 不提供工具。按配置长度分块、使用全局行号，校验引用逐字对应其起止行、项目名出现在证据中、项目归属真实、主题和检索词非空、枚举合法、置信度在 0–1。

当前轻量混合 RAG 综合标题、canonical_text、别名、模块、题型、CatalogNode 名称、来源章节、Markdown/raw Markdown 和主题检索词，使用规范化字符 bigram 与字段加权召回。只读取当前活跃题目的当前版本来源，按可定位且已核验、答案完整性和来源顺序选择原文。

每个主题最多召回 12 个候选；`resume-rerank-v2` 把本次候选映射为 `C01` 等短编号，仅发送编号、短题名、模块、章节和 240 字摘要，最多选择 5 题。Prompt Schema 的枚举限制到本次编号；服务端再校验并映射回真实题库 ID，不按模型返回值查询全局题库。重复的有效编号去重并保留最高置信度；未知编号、非法 JSON 或额外答案字段均拒绝，最多自动修正一次，重试不会回传原始模型响应。最终答案在发布事务中重新从 `QuestionSource.markdown` 读取，来源发生版本/哈希变化则整次发布失败并提示重试。原文不存在文字答案时保留空答案并标识缺失，不让模型补成“知识库原文”。

重排服务不可用或修正后仍未通过校验时，只保留确定性分数至少 0.7 的前 3 项，并记录 `match_method=deterministic` 与页面警告；没有高置信度候选的主题跳过。其他结果标为 `llm_rerank`。同一简历按来源题目稳定 ID 去重；不同简历可以引用同一道题。重新分析发生重排降级时，保留上次未确认失效的匹配，避免因本次模型异常删除旧题目。

当前没有使用 LangChain、LangGraph、MCP、独立向量数据库、Redis、Celery 或自动长期记忆。后续可经现有 `EmbeddingPort` 添加本地可重建向量索引，与词法候选合并后继续使用相同的候选 ID 校验、重排和数据库原文发布流程；按题库版本及来源内容哈希失效，不改变笔记隔离边界。

## 数据、事务与重新分析

迁移 `0005`（接续 `0004`）只增加：

- `resume_documents`：原文、哈希、状态、进度、错误、分析/Prompt/模型版本及任务令牌。
- `resume_analysis_topics`：本次识别主题、项目归属、直接/延伸关系、证据、行号、检索词和置信度。名称区别于全局内置索引的 `resume_topics`。
- `resume_directories`：独立目录树及生成路径标识。
- `resume_questions`：知识库来源快照与可编辑副本、匹配证据、排序、手工修改和组织标记。

迁移 `0006` 增加 `resume_documents.source_kind`（旧数据默认 `resume`，独立题目笔记为 `questions`）和 `resume_question_imports`（上传文件、SHA256、后台状态、可恢复提取草稿）。新建题目笔记、目录、题目和导入状态在同一事务提交；失败全部回滚。删除笔记级联删除关联上传记录，后台识别在每次模型调用前后检查是否已取消。

所有写入使用既有 `writing()` / `BEGIN IMMEDIATE`。目录父子和题目所属目录有包含 `resume_id` 的复合外键；服务还拒绝跨简历引用、祖先循环和非同级排序。题目稳定 ID 仅作来源引用，不向全局题库设置删除级联，保证题库更新后历史快照仍可查看。

用户修改标题/答案只更新当前 `ResumeQuestion`，设置 `user_modified=true`，不写 `questions`、`question_sources` 或其他简历。原文快照与副本分开。用户目录、题目与手工组织均保留；生成目录被重命名/移动/排序后标记为用户管理。

重新分析先在内存构造完整候选，最后一次事务发布主题、目录和题目。失败回滚并保留上次成功结果及分析版本。修改过的题目不覆盖；未修改的系统题目更新来源快照和内容，失去匹配时删除；用户手工移动/排序过的题目仍保留。手动删除的知识库题目记入当前简历排除列表，重新分析不会自动复活。生成目录采用稳定路径标识复用；空的旧生成目录保留，避免误删用户组织，可手动删除。

任务在本进程单个后台线程执行，模型调用期间不持有数据库事务。服务重启把中断任务标记为失败，保留数据，需手动重试；任务令牌防止取消/删除后发布旧结果。当前面向本机单用户、单后端进程。

页面 JSON“学习备份”仍备份学习数据；完整保留简历笔记需使用 SQLite 完整备份。迁移前使用 SQLite backup API 保存快照，不直接复制运行中有 WAL 的主数据库文件。

## REST API

| 方法 | 路径 | 请求/行为 |
|---|---|---|
| POST | `/api/resumes` | `filename` 与 `content` / `content_base64` 二选一；201，保存后自动分析 |
| GET | `/api/resumes` | 不含简历原文的列表 |
| GET | `/api/resumes/{id}` | 原文、目录、主题、题目及关联全局学习状态 |
| PATCH | `/api/resumes/{id}` | `{display_name}` |
| DELETE | `/api/resumes/{id}` | 删除整份独立笔记 |
| POST | `/api/resumes/{id}/analyze` | 202；正在分析则 409 |
| GET | `/api/resumes/{id}/analysis-status` | 轻量状态，不返回原文/完整题目 |
| POST | `/api/resumes/{id}/directories` | `{name,parent_id?}` |
| PATCH | `/api/resume-directories/{id}` | `{resume_id,name?,parent_id?}`，显式 null 移到根 |
| DELETE | `/api/resume-directories/{id}?resume_id=...&strategy=move_to_parent` | 默认拒绝非空目录；显式移到上级 |
| POST | `/api/resumes/{id}/directories/reorder` | `{parent_id,ids}`，当前同级全部 ID |
| POST | `/api/resumes/{id}/questions` | `{title,answer?,directory_id?}`，新增私有题目 |
| PATCH | `/api/resume-questions/{id}` | `{resume_id,title?,answer?,directory_id?}` |
| DELETE | `/api/resume-questions/{id}?resume_id=...` | 删除当前简历题目 |
| POST | `/api/resumes/{id}/questions/reorder` | `{parent_id,ids}`；parent_id 是所属目录，null 为未分类 |
| POST | `/api/resume-questions/{id}/restore-source` | `{resume_id}`；恢复保存的原始快照 |
| POST | `/api/resume-question-imports` | 与简历上传相同文件字段，加可选 `resume_id`；空值表示确认时新建题目笔记 |
| GET | `/api/resume-question-imports?resume_id=...` | 当前目标的最近 20 条导入记录，不含原文；省略目标查询待新建笔记的草稿 |
| GET | `/api/resume-question-imports/{id}` | 草稿、来源原文、状态、进度与错误 |
| POST | `/api/resume-question-imports/{id}/retry` | 重试失败或未配置模型的识别任务 |
| POST | `/api/resume-question-imports/{id}/confirm` | `{items:[{id,title,answer,directory_id?}]}`，仅确认勾选的当前草稿题目；幂等 |
| DELETE | `/api/resume-question-imports/{id}` | 丢弃未导入的草稿；已导入记录需在笔记中删除题目或整本笔记 |

所有模型拒绝额外字段；资源不存在或不属于指定简历返回 404，非法输入/循环/排序返回 422，非空目录无明确策略和重复分析返回 409。

## 验证命令

在 app 目录执行，所有自动化分析使用离线 Fake Provider，不调用真实模型：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_resume.py -q
.\.venv\Scripts\python.exe -m pytest tests/test_resume_question_imports.py -q
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run build
node tests/resume-browser.cjs
```

浏览器验收创建 `tests/artifacts/resume-*/study.db`，从空库迁移、注入小型真实题库及 Fake Provider；检查上传、原文、分析、目录 CRUD/移动/排序、题目编辑/预览/移动/排序/恢复、两份简历隔离、重新分析、删除、全局题目入口，以及新建/追加上传题、草稿恢复、勾选编辑与手机布局。报告与截图在 `tests/artifacts/latest-resume-browser.json`。

当前限制：需要支持 JSON 输出的 OpenAI-compatible 模型；完全没有有效主题时分析失败并保留上次结果；无关主题可能没有题库匹配；默认检索依赖词法而非 Embedding；大文件按文本行分块，单行超过模型输入预算会明确失败并保留简历；中断任务手动重试；旧空生成目录保留。自动化测试使用 Fake Provider，本机已完成一次已保存简历的真实模型端到端验证；实际语义相关性仍需用户结合简历核对。实际测试结果、既有失败证据和手工步骤见 [验收记录](resume-verification.md)。
