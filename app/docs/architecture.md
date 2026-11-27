# 模块与扩展边界

这是本机单用户模块化单体。Vue 只经 `/api` 访问 FastAPI；开发时 Vite 将 API 代理到 8765；正式构建由同一 FastAPI 提供静态文件。字体、图标、Markdown 库均打包本地，不需要 CDN。

| 模块 | 实现与责任 |
|---|---|
| catalog | models、schemas、service、api：版本、原题、来源、两种组织目录、项目依据、组合查询、完整答案 |
| learning | models、service、api：已看/掌握、每日查看、位置/筛选偏好、持久随机轮次与显式顺序 |
| review | domain 纯函数、calendar 日期、service 事务内回放、api：成功/忘记事件、复习计划、每日历史 |
| importer | 顶层 importer 复用旧 parser、生成独立章节树、差异/异常报告、版本发布；backend/importer 保存运行与异常实体 |
| backup | 校验、只读预览、摘要确认、幂等合并、导入结果与完整导出 |
| sync | 登记文件扫描、身份匹配、差异预览、人工确认、事务发布、历史回滚与 RAG 事件；详见 note-sync.md |
| ai | OpenAI-compatible Provider、版本化文档识别、持久审核草稿；ports 保留消息/来源引用与模型/向量接口 |
| resume | 独立简历原文、严格分析 Schema、版本化 Prompt、本地混合 RAG、目录与可编辑原题副本；不向全局题库发布 |

数据库迁移在 backend/migrations，初始迁移是完整冻结 schema，不调用动态 `create_all()`。外键和 WAL 开启。所有修改经 `db.writing()` 先获取 SQLite BEGIN IMMEDIATE 预留写锁，再读取、回放和提交，确保并发打卡与撤销一致。复合主键 `(question_id, day)` 是最终每日唯一约束。历史 progress、views、checkins 不设向当前题库的强制外键，以保留孤立历史 ID；查询单独标记并报告。

来源是 questions ↔ question_sources ↔ source_documents 的多对多映射。每条来源含来源文件、完整章节路径、行号范围、Markdown、原片段、SHA256、题库版本、核验状态。当前无法定位的快照来源不能作为已核验当前文件行号使用。旧发布快照保存在 `data/releases/<version>.json`；同步新版本使用数据库的 `catalog_snapshots` 和 `question_versions`。问题表指向当前版本，旧来源与版本记录继续保留。关系排序使用持久 position 字段与稳定 ID，独立目录层级按来源章节生成和规范化；父节点关联显式去重。

## 后续接入顺序

1. **LLM**：在 ai/application 增加用例，注入 ai/ports.TextGenerationPort；在适配器中读取本地 `.env`，实现 OpenAI 兼容或其他供应商。将不可变 Prompt 模板、版本、输入 schema 放在 ai/prompts。前端仅提交用户确认的调用意图；不改变来源原文。
2. **RAG**：ai/rag 从指定题库版本构建段落块，去重键使用来源 content_hash 和版本，引用使用 SourceRef，向量化通过 EmbeddingPort。区分已核验原文与 snapshot_only。检索索引是派生数据，可以重建；题库与学习数据库仍是事实来源。
3. **LangChain / LangGraph**：实现放在 ai/agent，编排依赖 application 用例与注入的 ports；不要将框架类型传入 catalog、learning、review。会话 ID、模型/Prompt 版本、工具调用及执行结果独立建迁移。
4. **记忆**：ai/memory 区分会话消息、用户明确保存的长期记忆和带来源的检索上下文；提供读取/更正/删除用例。学习状态不充当模型自行推断的记忆。
5. **MCP**：ai/mcp 只适配业务服务，不直接读写表。先暴露只读 search_questions → catalog.service.filtered、get_question → catalog.service.detail、get_review_plan → review.service.snapshot；学习计划由 learning.service.navigate 复用。修改类 checkin/mark_mastery 应经用户确认和相同事务用例，不绕过每日唯一约束。Server 与 Client 的协议、授权和传输独立。

本版已经复用 Provider 实现可选模型调用；业务模块通过依赖注入复用，不读取真实 API Key。未安装 LangChain、LangGraph、MCP、独立向量数据库或自动记忆；上列框架/记忆规划仅是后续可选边界。简历模块的迁移、原子发布、隔离与 Embedding 扩展见 [简历笔记说明](resume-notebooks.md)。
