# 1C 接入、备份兼容和切换方案

> 实施提交追加（2026-11-29）：完整 1C-A～D 已实施，待统筹验收；第11节审核项“已响应，待统筹复验”。实际接口、兼容限制、测试与原始证据见 [实施记录](1c-work-log.md) 和 [结构化证据](1c-evidence.json)。原始提案阶段的“未运行/未授权/候选”文字作为历史保留，不改写 D-010；不代表本次交付缺少实现。正式库未操作，C4不变，未进入第二阶段。

> 2026-11-29 用户授权追加：D-010 后用户一次确认 P1C-01～07，并授权完整实施 A～D，仅在隔离测试环境验证启用。下文“未实施/待选择”保留为首次提案历史；当前契约以第 11 节修订为准，实施记录见 [1c-work-log.md](1c-work-log.md)。审核项状态：**已响应，待统筹复验**，不代表统筹验收通过。

日期：2026-11-29，Asia/Singapore。状态：**提交统筹审核，未实施**。

本轮仅只读核对仓库并编写本文；未修改应用代码、测试、迁移、依赖、既有验收或归档，未安装软件、运行测试/实验/迁移或连接正式数据库。以下接口、表、协议和命令均为建议，尚不存在的实现不写成已完成。实施须另获明确授权。

依据：[AGENTS.md](../../AGENTS.md)、[PLANS.md](../../PLANS.md) 第 3.4 节/1C/C1–C5/D-009、[架构](architecture.md)、[行为](behavior.md)、[学习事件](learning-events.md)、[冻结配置提案](1b-fsrs-proposal.md)、[D-009 复验](1b-reacceptance.md)。D-009 已关闭 ACC-1B-001/002、通过 1B；此前文档的“待复验”措辞是历史，本文不改写 D-008 或旧证据，也不重新征询 C1–C5。

## 1. 集中推荐与范围

| 项目 | 推荐 | 依据与限制 |
| --- | --- | --- |
| 调度 | 复用已验收的业务 DTO、FSRS 日级适配和回放校验 | 库类型只存在于适配器；固定仍为默认，用户预览确认后启用 |
| 冻结配置 | 原样注册完整 C4，禁止更换配置标签复用记忆 | 配置 SHA256 为 `2d73a6e1f5c61109c5b44c6ac43d0bb770682240498fdbfa29b7e626fac8a8e0` |
| 事实与状态 | 追加 rating/retract；按 UID、完整配置哈希、事实快照隔离状态 | 状态可删除重建；不可修改/删除原事件、配置或请求事实 |
| 业务 JSON | 新默认导出 **interview-study-backup/version=3**，新读取器保留 v1/v2 | 新协议成套覆盖配置、类型、请求、C3 投影、原子合并；不能只放宽 v2 |
| 完整 ZIP | 推荐外层升为 **interview-study-full/version=2**，声明 schema/能力 | DB/图片仍是完整快照；新恢复器兼容合法旧 ZIP v1；恢复仅新目录 |
| 活动策略 | 复用 AppSetting，增加专用版本化值与 CAS；不用它承载事件 | 沿用 PLANS 优先复用设置的方向；JSON 合并不应用源活动策略 |
| 迁移 | 当前静态 head 为 0008；候选 0009 仅新增辅助表/索引和默认设置 | 不改 0001–0008；不迁移旧历史为评分，不自动转换题库 |
| 首版产品细则 | 当日真实反馈、同日改分/撤销、固定模式只接收旧动作 | 是本文推荐的新增选择，见第 10 节，尚未获批 |

保持 C4：`fsrs==6.3.3`、原完整默认 21 维参数、保持率 0.9、空学习/重学步骤、`enable_fuzzing=false`、Asia/Singapore 本地零点转 UTC。完整正文以 [fsrs_profile_v1.json](../backend/review/fsrs_profile_v1.json) 为准，JSON 规范化后算哈希，不重新编码成“业务配置”而改变该哈希。业务 profile ID 沿用 `fsrs6-py633-sg-day-r090-v1-2d73a6e1f5c6`；旧 `legacy-fixed-v1` 正文及哈希不变。0.95 仅可继续存在于独立隔离测试，不能进入在线注册白名单。

旧历史不推断评分、不预热；无有效明确评分仍按旧到期日，首次有效明确反馈从空记忆冷启动。每天每题一个有效评分；改分为撤销加追加。H/G/E 投影成功；Again 仅在旧规则已有成功时投影忘记，并与独立旧事实取并集。撤销评分保留独立旧事实；手动 weak/mastered、已查看和评分相互独立。只调度全局稳定 UID，私有副本只提供来源跳转，不增加耗时、自信度、提示次数或私有 FSRS 身份。

非目标：知识图谱、检索/LLM 治理、自动评分、个人参数拟合、分钟级步骤、同日多有效评分、通用评测平台，以及本轮任何实现。目标是可信接入和可逆切换，不能用配置保持率或合成回放推断真实记忆收益。

## 2. 当前实现限制与代码依据

以下为 2026-11-29 对当前工作区的静态核对，不是运行验证；路径和符号便于后续逐项审查。

只读检查时 Git HEAD 为 `f65b8bf32b1822f904cc766fb3ce808a2bebd411`，工作区已有修改，故 HEAD 单独不能代表当前实现。编写前在会话内保存了 271 个既有 Git 跟踪/未忽略文件的内容摘要用于范围对照；它不是运行数据基线，也不把个人数据清单写入本文。正式实施前须按第 9 节另存完整版本/数据清单。

| 当前代码 | 实际行为 | 1C 必须补齐 |
| --- | --- | --- |
| [models.py](../backend/review/models.py) / [0008](../backend/migrations/versions/0008_learning_events.py)：LearningEvent、upgrade | DB 已允许 rating=1–4；事件/profile/request 禁改删；撤销目标必须同题同目标日且非 retract；request_key 与目标撤销各自唯一 | 预留 DB 类型不等于业务链路可用；改分两事实不能共用唯一 event.request_key |
| [events.py](../backend/review/events.py)：append、require_ready | 固定写 legacy profile、rating=None；真实事件取 UTC now 与环境时区，历史 day 精度；回填未完成停写 | 独立 typed 写入和 C4 时区门禁；不可借现有 append 伪造四级事实 |
| [api.py](../backend/review/api.py)：ReviewAction/action；[service.py](../backend/review/service.py)：act | 仅 checkin/forget/两种 undo；幂等只比较题目和动作；旧忘记会影响旧掌握状态 | 新评分端口和载荷幂等；活动策略门禁；保留旧响应/无操作语义 |
| [replay.py](../backend/review/replay.py)：records_from_events/rebuild | 遇 rating 直接拒绝；重建 checkins/review_schedules，不重置掌握 | 统一 C3 投影及按配置重建，不能把 rating 当 legacy_forget |
| [event_backup.py](../backend/review/event_backup.py)：EventData/validate/export | extra=forbid；profile 仅 legacy；rating 必须 None；profiles 必须恰好一份旧配置；请求仅四旧动作；export 却导出所有 profile | 只向 profile 表加 FSRS 就会使导出不可回读；registry、Schema、导出、导入必须同次就绪 |
| 同上：same_fact/check_conflicts | ACC-1A-001 只允许特定 day 精度旧事实的 recorded_at 不同，其他事实全字段冲突拒绝 | 继承窄例外，绝不推广到评分、真实撤销或请求 |
| [backup/service.py](../backend/backup/service.py)：normalize/preview/merge/export；[backup/api.py](../backend/backup/api.py) | 只认业务 v1/v2；v2 校验旧投影与事件一致，按身份合并；确认摘要针对上传 payload，合并时重新预览；JSON 导入和图片登记同事务 | 扩展完整 v3 和目标快照确认，合并后重建两策略；保留图片待落盘恢复机制 |
| [full_backup.py](../backend/images/full_backup.py)：export_full/restore_full | SQLite backup API+integrity_check；ZIP v1，DB/图片摘要、大小与清单；新目录原子 rename；尚无 FSRS 最低读取器/schema 门禁 | 保留安全边界，增加可理解新事实的恢复和启用检查；外层版本不能宣称旧恢复器安全 |
| [scheduler.py](../backend/review/scheduler.py)、[fsrs_adapter.py](../backend/review/fsrs_adapter.py) | 项目 DTO；适配器验证配置/UID/阶段/有限记忆值/日期，显式时钟 | 复用，不让 FSRS Card/Rating/State 进入 ORM、核心或 API |
| [offline_profiles.py](../backend/review/offline_profiles.py)、[offline_replay.py](../backend/review/offline_replay.py) | 纯文件；统一验证 adapter/previous/内层状态和有效前缀，零新增也验证；不匹配拒绝，撤销/迟到重放 | 不直接导入离线状态文件作为业务记忆；用严格转换后的事实调用同一规则 |
| [service.py](../backend/review/service.py)：snapshot；[domain.py](../backend/review/domain.py)：summarize | 固定 1/2/4/7/15/30；计划只含有成功数的题，due≤today；排序到期日/ID；孤立项保留；mastered 不过滤 | 首次 Again 在 FSRS 队列中必须可出现，固定侧表达损失单列 |
| [stores/review.ts](../frontend/src/stores/review.ts)、[ReviewPlanPage.vue](../frontend/src/pages/ReviewPlanPage.vue) | 仅旧动作；页面每页 12 项可翻页，旧累计次数与孤立项禁用 | 新计数和原因；分页不是总量上限；保留用户现有布局/筛选修改 |
| [StudyWorkspace.vue](../frontend/src/components/StudyWorkspace.vue)、[QuestionCard.vue](../frontend/src/components/QuestionCard.vue)、[StudyModeSwitcher.vue](../frontend/src/components/StudyModeSwitcher.vue) | 四级入口不存在；QuestionCard 组合 CheckinPanel；ModeSwitcher 是顺序/随机，与调度策略无关 | 新评分面板和独立策略设置，不把抽题模式按钮改成策略开关 |
| [db.py](../backend/db.py)：writing；[migrations/env.py](../backend/migrations/env.py)、[migration_backup.py](../backend/migration_backup.py) | BEGIN IMMEDIATE；迁移前唯一 SQLite 备份，DDL 显式事务，之后应用回填 | 单题事实与投影继续同事务；全库长回放先在事务外计算再 CAS 发布 |

静态扫描 `migrations/versions` 的 revision/down_revision 为单链 0001→…→0008，无 0009；这是文件链 head，**没有查询正式库 alembic_version**。1B 没有业务 FSRS registry、状态表或活动策略，不存在可直接切换的在线状态。架构/提案旧段落保留，不据旧的“预计复用 1B 入库状态”实施。

## 3. 配置、事实、状态与事务

### 3.1 不可变配置与版本隔离

业务 registry 仅接受代码白名单中的 legacy 原配置和冻结 C4。逐一验证 profile schema、完整正文、规范化 SHA256、完整 ID/哈希关联、算法/适配器/状态版本、依赖及运行时；拒绝未知字段、非有限值、混合时区和未批准配置。哈希一致是必要条件，不是任意配置的授权。保留 `profile_schema=fsrs-offline-profile-v1` 原字符串，业务注册包装另带 `registry_schema=1`，包装不进入冻结哈希。

注册在新读取器/导出器就绪后进行：同 ID 同正文幂等，异正文拒绝；禁止更新旧行。新服务启动发现 profile、运行时或 schema 不匹配，保持固定/只读恢复门禁并报告，不悄悄改参数。业务库注册并不等于激活，迁移后 AppSetting 默认仍为 fixed。未来配置升级必须另行获批新完整哈希，旧事件的 profile_id 永不改写。

持久化使用项目 ScheduleState，不存库对象。派生行归属至少包含 UID、profile_id/full_hash、state_schema_version、adapter_version、effective_facts_hash、全量事实摘要、来源本地序号边界及最后有效评分前缀摘要。键为 `(question_uid, profile_hash, facts_hash)`；facts_hash 覆盖该题选定事实集合和解释规则，包含撤销、legacy 精度及 C3 版本。事件时间截止点和知识序号边界作为快照元数据一并保存；相同事实集合的时钟推进不重复伪造学习，due 判断在查询日计算。

不设 UID→当前题库强制外键，保留孤立历史。缓存命中先验证内外 UID/hash/schema、阶段、step、有限稳定性/难度、日期锚点和有效前缀；无新增评分也检查，不能只换外层标签。合法同配置追加可增量；迟到、撤销、有效前缀变化或缓存缺失按受影响题从事实全量重建。未知/损坏状态可以丢弃后重建，未知配置或事实冲突不能靠丢弃状态放行。未转换行 state=null、来源 legacy；所有有效评分撤销后重新成为未转换，保留原旧到期日。当前纯文件 replay 可复用验证规则，但业务快照转换不通过有副作用的导入接口。

### 3.2 时间、有效集合与 C3 投影

| 字段/概念 | 契约 |
| --- | --- |
| occurred_at | 真实动作 UTC 时刻；在线由服务端时钟产生；导入保留原时刻，不改成零点 |
| recorded_at | 此事实流记录时刻，真实评分/撤销完整保留；导入不重新盖时间 |
| rating.local_day/timezone | 真实反馈时刻在冻结 Asia/Singapore 的日期，必须一致；客户端不自行提交任意历史日 |
| retract.local_day | 目标事件的评分日，用于同题同目标日引用；撤销发生日由 occurred_at 表达，不要求相等 |
| 调度锚点 | rating.local_day 的 Singapore 00:00 转 UTC，仅适配器计算用，不回写 occurred_at |
| 到期日 | 按冻结库 round/clamp 与日级锚点输出；UTC due 转 Singapore 必须恰为零点；due≤本地今日为到期，差的自然日数为逾期天数 |
| 历史 cutoff | 同时固定已知事实序号边界与 UTC 事件截止；day 精度旧事实只按目标日筛选，不能伪造时刻。晚收到的事实会产生新的知识快照，不倒改旧归档 |

在线初版推荐只接受当日真实反馈，同日可改分/撤销，跨日纠错留到另行明确授权；导入合法历史事实及历史撤销仍完整重放。恢复/回放可表达跨日撤销，撤销时刻不得早于目标。跨午夜请求由服务端捕获一次 now，返回实际 local_day；客户端携带观察到的日用于防误提交，不一致返回 `409 DAY_CHANGED`，刷新后重新确认，不把昨天的点击写成今天评分。

先按 cutoff 选择事实、验证引用与因果，再去除被撤销目标；禁止撤销 retract、跨题/跨目标日、重复撤销及缺失目标。对剩余评分按 `(local_day,event_id)` 排序，逐题逐日最多一条，否则整批拒绝，不按 recorded_at/导入顺序/评分大小胜出。独立旧事实按日合并；按日遍历有效评分，H/G/E 加成功；Again 仅在该日及之前已经存在有效成功时加忘记（包括同日独立旧成功），最后与独立旧忘记取并集。未来日期成功不能支持过去 Again。之后调用原固定 summarize，不另写一套间隔规则。

rating 不写 mastery/prior_status；评分撤销不触碰独立旧成功/忘记和手动标记。旧 API forget/undo-forget 的掌握标记行为继续按原规则，只有旧事件持有 prior_status。C3 版本 `fixed-rating-shadow-v1` 的正文/哈希单独记录，不混入被冻结的 FSRS 配置。计数为有效评分日期数、成功日期数、追加评分事实总数三项，界面主要显示前两项，审计才显示第三项；改分不增加有效评分数。

### 3.3 单题命令与并发

新命令强制 request_key，规范化业务载荷包含 UID、动作、评分、目标事件 ID、expected_question_facts_hash、expected_policy_revision、观察日期；排除传输时间/重试计数，保存正文和 SHA256。旧 request 命名空间与新命令全局查重，禁止同键跨表复用。新命令结果及有序 event_ids 不可变，重试返回首次结果并标记 replayed；当前状态需要另读，避免把第一次响应当最新状态。

一次 `db.writing()` 内依序：查幂等→验证活动策略/全局题身份/日期/预期事实版本→加载事实并验证→追加撤销及/或评分→重新求有效集合→重建 C3 checkins、固定 review_schedules 和当前配置状态→插入不可变命令结果→提交。改分两行仅首行使用 event.request_key，另一行为空，命令的 event_ids 显式关联两行，避免违反 0008 唯一键。必须成套验证，不能伪造第二个独立用户请求。首次评分也不可直接更新记忆再补事件。

| 情形 | 处理与证明目标 |
| --- | --- |
| 同键同载荷重试 | 返回首次结果，无事件/计数/计划增量；即使已跨日或后来切换策略也不重新执行。首次已提交结果可重取，不等于允许新的旧接口写入 |
| 同键不同载荷 | 409 IDEMPOTENCY_CONFLICT；包括不同评分、目标、UID、预期版本；不覆盖旧结果 |
| 同日已有有效评分 | 新增返回 409 RATING_EXISTS；明确 replace+目标 ID 才允许改分 |
| 两个并发改分/撤销 | BEGIN IMMEDIATE 串行，预期事实哈希/当前目标再核对；一方成功，另一方 409 FACTS_CHANGED；不能误撤销新评分 |
| 中途状态计算/写入失败 | 事件、请求、投影、状态全部回滚；未成功的请求键不留成功响应，重试可正常执行；外部日志记录失败 |
| 迟到 JSON、同日独立评分冲突 | 完整快照先验证；合法迟到触发重建，冲突整批拒绝，不能隐式覆盖一方评分 |
| 撤销最近/早期/全部评分 | 重新求有效评分并重放；未来有效评分仍保留；全部撤销回到 legacy fallback；独立旧事实/mastery 不变 |

固定模式新 rating/replace/retract API 推荐返回 409 POLICY_FIXED，不积累后台“影子评分”；固定模式仍可导入合法评分并保全、重建 C3。FSRS 模式新旧四种 legacy 写动作均返回 409 POLICY_FSRS，提示显式回退，不能把 checkin 映射 Good。纯重取既有幂等结果不新增写入，可优先于策略门禁返回。

**固定回退后的旧 undo 边界须显式设计：** 原实现只查 legacy targets，遇评分产生的每日成功会报投影不一致。推荐维持“撤销今天的相应每日标记”的旧语义：撤销该标记的所有当前原因，含 H/G/E 或可投影 Again 的评分目标；仍用追加 retract、完整保留原评分，并重建。成功 undo 不撤销独立忘记，忘记 undo 不撤销独立成功；只有独立旧 forget 的 prior_status 参与原掌握恢复，评分不改变 mastery。新 UI 在固定模式显示哪些四级评分将一并撤销，旧 API 返回形状不变。该混合事实细则列入第 10 节审核，不能直接沿用现有只筛 legacy 的实现。

## 4. 业务备份协议与恢复

### 4.1 协议选择

推荐业务 JSON v3。备选是 v2 外形加 required_capabilities/reader_version；它仍会被现有 profiles 精确列表、EventData 字面类型和旧请求验证拒绝，且同一 version 表示不同语义，更难排查。v3 明确版本拒绝，代价是升级读取器；按 D-009 该协议选择须统筹另审，不改写 C5 原 v2 历史决策。保留完整旧读取器作为分支，不用“兼容模式”略过未知评分。

建议 v3 顶层保留 format/version/exportedAt/state/images/imageBackup，新增严格的 `learning` schema：

```text
format = interview-study-backup, version = 3
learning.schema_version = 1
learning.required_capabilities = [typed-learning-v1, rating-command-v1, c3-shadow-v1]
learning.profiles = [{id, config, config_hash}]                 # 包含所有事实引用的完整配置
learning.events = [0008 的全部事实字段，仍不传本地 sequence]
learning.requests = [原 review_requests 的完整四字段]
learning.commands = [{request_key, payload, payload_hash, event_ids, result}]
learning.projection = {interpreter_id, interpreter_hash}        # 固定 C3 解释版本
scheduling_context = {active_profile_id, active_profile_hash}  # 仅来源说明，不作为导入命令
state = 原 progress/checkins/daily/UI 偏好；checkins 为完整事实的 C3 投影
```

schema 拒绝未识别字段/能力，数组重复与 NaN；必要字段不得缺省成空数组。legacy 四字段 requests 保留原样，新 commands 单独承载严格规范化载荷和多事件关系；在线 no-op 旧请求仍保留。注册配置须既能识别正文，又获业务白名单许可，不接受仅“哈希自洽”的任意算法。真实评分必须 instant/UTC/SG 日、1–4、无 retract target/prior_status；撤销 rating=None 且同题同目标日。旧 day 精度与 prior_status 规则不变。event.profile_id 表示当时事实来源配置；回放的目标配置是另一维，不改历史 profile。撤销新评分使用目标 profile；固定旧命令撤销评分也引用目标 profile，不贴 legacy 标签冒充新 legacy 事实。

对 requests/commands 校验：全局 key 唯一，payload_hash、UID/动作/目标/评分、event_ids 因果顺序、首事件 request_key 以及 changed/no-op/result 互相一致；不得把一条改分拆成缺一半的“合法备份”。v3 原旧 requests 的目标解释扩展到第 3.3 节明确的每日标记原因；v2 分支仍执行原严格旧规则。result 是当时结果，不要求等于合并后当前状态；不得以“结果陈旧”为由改写它。

先完整验证归档自身，再验证与目标集合的事实/请求冲突、配置白名单、有效评分唯一性、撤销闭包和 C3 投影；归档须包含其全部引用目标与配置，不接受悬空补丁。合并后再次验证联合集合；相同 ID 的真实语义/记录时间差异仍拒绝整批。ACC-1A-001 的 `legacy-local-recorded-at-v1` 仅两侧均为特定 legacy-import/backfill day 事实且其他字段完全一致时忽略 recorded_at，保留目标原行，不拓宽到真实评分或撤销。

JSON 不传入可信调度状态：正常 v3 不导出记忆缓存，导入一律从事实重建目标当前活动配置和固定投影。来源 scheduling_context 只用于说明；新空库保持 fixed，已有库保持其活动策略和版本，不自动启用源 FSRS。源原始归档另存，保留观察时间差异和导出时上下文。JSON 是学习合并，不是完整题库/简历迁移，未知全局历史 UID 保留为孤立项。

v1 的旧并集必须以**独立 legacy 事实的投影**判断缺失标记，不能以已经包含评分影子的 Checkin 判断。否则同日 H/G/E 已使 checked=true 时，导入的真实旧成功会被省略，后来撤销评分将错误丢掉这份旧历史。纯旧库仍保持原 v1 语义；同文件摘要去重、撤销后换摘要重新导入追加新旧事实的边界不变。v2 独立事件按原 ID 保留，不因目标当前 C3 已有相同布尔标记而省略。此项必须加入双库/评分撤销后的兼容回归。

### 4.2 兼容矩阵

| 输入/操作 | 当前 1A/1B 业务读取器 | 建议 1C 读取器（含 fixed 回退模式） |
| --- | --- | --- |
| 既有 notebook/study JSON v1 | 支持旧并集 | 同样支持，不推断评分；只追加缺失 legacy 标记，保留既有状态优先规则 |
| 既有纯 legacy 业务 JSON v2 | 严格支持 | 完整保留 ID、撤销、请求和 ACC-1A 比较规则；不按 v3 猜测字段 |
| 新业务 JSON v3，含评分/配置/命令 | 明确不支持 | 严格完整验证、预览、原子合并/重建，不启用源策略 |
| 新服务固定模式导出 | 旧服务只支持合法旧 v2 | 新默认仍为无损 v3；即使 fixed 也不能丢评分。首版不提供有损降版导出 |
| 旧完整 ZIP v1、DB head≤0008 | 当前支持 | 先完整安全校验和 schema/事实检查；在新目录恢复，停写按批准流程升级，不自动启用 FSRS |
| 新完整 ZIP v2、DB head=候选0009 | 不支持 | 验证最低读取器/能力、head、完整 DB/图片及配置；重建检查后允许明确恢复使用 |
| 离线 learning-offline-baseline v2 | 不属于业务备份 | 只交给离线 compare，绝不导入业务库；旧离线 v1 仍按 D-009 拒绝 |
| 离线评分输入/learning-offline-states v1 | 不属于业务备份 | 测试/回放输入，不能作为在线事实或记忆直接灌库 |

旧客户端能读旧快照字段不代表理解新队列；固定模式旧动作保留，FSRS 下收到结构化 409 并停止重试。新前端先读取 capabilities，旧服务没有该能力时仅展示旧流程，不能向它发送评分。旧二进制也不能对 0009 库持续写入：它既无状态失效协议又可能产生不可回读 v2。部署要求停旧进程、禁止混跑；在新服务启动校验和新 ZIP reader 下设最低版本门禁，不能声称能阻止任意绕过门禁的旧程序手动打开 SQLite。

### 4.3 合并、ZIP 与失败原子性

JSON preview 返回 payload 摘要、目标事实/策略/题库摘要、解析器版本、新增/重复/冲突/孤立项、重建和 C3 表达损失。确认附 preview_token 与原 payload digest；事务内重新核对目标摘要，过期则 409，不能仅凭源文件没变继续。大归档先在只读一致快照上算联合结果，再按第 6 节 CAS 发布；事件、配置、新旧请求、ImportRun、C3、状态和图片登记全部同事务。原文件留存；图片继续用已有 pending_bytes/flush 可重试方案，不宣称数据库事务覆盖文件系统。

失败不发布成功 ImportRun/计划；未知配置、同日评分冲突、同 ID 语义冲突、非法引用、摘要不符或状态重建失败，整批拒绝，记录脱敏失败原因和上传摘要。重复完整归档无新增；合法迟到事实会重建相关 UID，但不更换活动策略。不得静默截掉不认识的配置、事件、命令或评分。

完整 ZIP v2 在原 DB/图片 SHA256/大小/文件清单上增加 `schema_head`、`minimum_reader`、`required_capabilities`、配置摘要和快照活动策略说明；DB 内容仍是唯一完整事实源，清单字段须与 DB 一致。新恢复器先拒绝未知版本/能力及路径、符号链接、重复文件、超限压缩包，校验外键/完整性、事件/profile/请求和图片；只在全检查后 rename 到尚不存在的新目录。旧 ZIP v1 也检查实际 DB head/事实；发现不符合旧能力而非≤0008 的内容，明确拒绝，不能借旧外壳绕门禁。

JSON 合并不恢复活动设置；**ZIP 是完整时间点恢复**，保存全部 profile、状态缓存、AppSetting 和请求，不把它伪装为合并。恢复预览展示源活动策略与全部首次 Again 损失；若源为 FSRS，需明确确认“恢复并继续该策略”。确认前处于恢复只读门禁，不静默改 DB 活动策略或开放新评分；确认后校验/重建缓存与事实一致才开放写入。缓存损坏可丢弃重建，配置/事实损坏拒绝。恢复目录从不覆盖现用库，后来的事实须另用新协议合并，不能靠恢复旧快照删除。

## 5. 每日队列、API 与前端

### 5.1 API 契约建议

保留 GET `/api/review` 及旧 POST `/api/review/{identity}` 的固定响应；新 schema 使用独立路由和项目 DTO。静态 `/queue`、`/policy` 等路由必须在动态 identity 路由前注册。新请求均 extra=forbid、严格整型评分（拒绝 bool）、全局稳定 UID、长度/日期/UTC 校验。

| 接口 | 请求核心 | 响应与限制 |
| --- | --- | --- |
| GET `/api/review/capabilities` | 无 | typed_rating、queue_schema、business_backup_versions、活动 policy/revision、当前日/时区、可写门禁；不产生事件 |
| GET `/api/review/queue` | scope=due/planned，显式筛选，必要时 cursor | schema_version、generated_at、local_day、policy/profile/hash、catalog_hash、facts_cursor/hash、queue_hash、total/actionable_total、items、orphan_history；默认无隐藏总量截断 |
| POST `/api/review/{uid}/ratings` | request_key、rating、observed_local_day、expected_question_facts_hash、expected_policy_revision | changed、event_ids、active_rating、有效评分数/成功日数、due_day、reason、当前版本；只在 FSRS；同日已有评分须改用 replace |
| POST `/api/review/{uid}/ratings/{event_id}/replace` | 同上，外加新 rating | 原子 retract+rating，目标必须是当前有效同日评分；返回两 ID |
| POST `/api/review/{uid}/ratings/{event_id}/retract` | request_key、observed day、expected hashes | 只撤销指定评分，不是撤销所有每日旧事实；返回重建后 due/transition 与计数 |
| POST `/api/review/policy/preview` | target_profile_id/hash、expected_policy_revision | 第 6 节完整预览、token、截止/输入摘要、过期时间、表达损失；不切换 |
| POST `/api/review/policy/confirm` | request_key、preview_token、preview_digest、ack_loss_digest | 校验确认与损失清单完全对应，原子发布；返回政策版本与队列摘要 |
| GET `/api/review/policy` | 无 | 活动策略、版本、配置、重建状态；顺序/随机偏好另管 |

评分成功示例仅表达 schema：`{changed:true,event_ids:["…"],active_rating:{event_id:"…",rating:3,local_day:"2026-11-29"},counts:{success_days:2,effective_rating_days:1},schedule:{due_day:"…",reason_codes:["…"],profile_hash:"2d73…"},question_facts_hash:"…",policy_revision:1}`。日期和数量是示意，不是本轮计算结果；实际实现返回完整哈希，不截断参与验证。

错误统一为 `{code,message,details,retryable}`：422 非法评分/时间/schema；404 非全局/不可打开 UID；409 策略不符、同日冲突、旧目标/版本/日期/预览过期、同键异载荷、合并事实冲突；503 回填/恢复未就绪、配置运行时不可用或数据库繁忙（有界重试，同键）；500 事务失败。不得对冲突无限重试或把异常当 no-op 成功。无新增的成功幂等重取返回原结果，已失效的新撤销目标返回冲突，二者区分。

### 5.2 队列与解释

单项至少含 UID/title、openable/orphan、due_day、overdue_days、schedule_source（fsrs/legacy-transition）、profile_id/hash、state_schema_version、reason_codes/params、last_effective_rating_day/rating、question_facts_hash、题库/题目版本（未知为空）。快照顶层包含事件本地 cursor 和可跨库核验的事实摘要；本地 sequence 仅作并发游标，不是事件身份或唯一内容哈希。

due 范围只取 due_day≤Singapore 今日；planned 包含未来计划，不把从未有计划的空白题伪造为逾期。无评分题沿用 legacy 到期日并标记 `LEGACY_TRANSITION`；有评分题采用 FSRS，含首次 Again，不依赖旧成功 count>0。无历史/计划的新题由学习页主动练习，不暗中给所有新题造到期日。

原因可组合：`DUE_TODAY`（今日到期）、`OVERDUE`（逾期 N 日）、`AFTER_AGAIN`（上次反馈忘记后的日级复习）、`LEGACY_TRANSITION`（尚无有效明确评分，沿用旧计划）。空步骤配置下 phase 为 review，不把 AFTER_AGAIN 解释成库里存在分钟级 relearning phase。显示“基于你上次明确反馈和配置计算”，不显示“你有 90% 概率记住”这种未经校准的保证。

可执行项固定按 `(due_day, UID)` 升序，不按随机/掌握度隐式重排；筛选和排序版本进入 queue_hash。分页若保留每页 12 条，total、筛选口径、页数/游标明确且所有项目可达；翻页快照变更提示刷新，不能静默漏题或重复。孤立项保留在单独 history/计划说明及总量拆分，openable=false，不占可执行导航池；题目改名不换 UID。mastered 仍进入到期计划，weak/mastered 与记忆值并列显示。

### 5.3 最小完整交互

1. 现有顺序/随机、题库/简历筛选、来源和答案面板保留。进入复习或显示答案只产生原有查看行为，绝不评分。来源私有题只能明确跳到其全局原题后评分。
2. 策略设置显示当前 fixed；“预览 FSRS”展示来源、未转换数、逐题到期差异、到期分布与首次 Again 固定表达损失，用户确认后才启用。策略控件独立于 StudyModeSwitcher。
3. 启用后 QuestionCard 使用新 RatingPanel（忘记/困难/一般/简单，值 1/2/3/4）；手动掌握按钮独立。点击后等待事务结果再显示到期日/原因/评分记录，重复点击复用同一 request_key；网络重试不能新建 key。
4. 今日已有评分显示当前值、“改分”和“撤销”；改分显式确认目标，过期目标/日期/策略刷新后由用户重做选择，不自动重放旧意图。跨日初版提示不支持在线改分；历史仍可查看。
5. 成功日期数和有效评分次数分别显示，Again 不显示为成功。ReviewPlanPage、DueReviewBanner 与 CheckinHistoryPage 保持筛选口径，显示过渡/孤立项说明。
6. 回退先预览确认；UI 隐藏四级新增入口，保留评分历史/新协议备份，恢复旧固定动作；不能让切换失败时 UI 先变成目标模式。

预计修改 `types.ts`、`stores/review.ts`、API 调用、QuestionCard/CheckinPanel/StudyWorkspace、ReviewPlanPage/CheckinHistoryPage/DueReviewBanner；新增 RatingPanel 和策略预览面板。CatalogTree、CatalogBranch、SegmentedControl、简历编辑及用户现有组件/样式修改保留，只做必要 props/事件接线，不顺带重构。

## 6. 显式切换、升级和固定回退

采用“只读快照计算 → 完整预览 → 短事务核对发布”。保持活动策略于 `AppSetting['review:policy-v1']`，值至少含 schema_version、profile_id/hash、policy_revision、projection_version、minimum_reader；无设置解释为 legacy fixed，初始化不触发评分或全库 FSRS 冷启动。

预览读取一个 SQLite 一致快照，冻结全局事件集合/请求摘要、回填完成边界、源活动策略及 revision、完整配置/registry 版本、题库 active/版本/来源摘要、手动状态摘要、UTC as_of 与 local_day、目标解释器和代码版本。先关闭读取事务，再对快照做全量回放；不在 BEGIN IMMEDIATE 中长算全库。每题仍从首个真实有效评分冷启动，无评分题保留旧日期；配置升级重新解释真实评分历史，保留事件当时 profile，不使用旧记忆冒充新配置。

保存不可变预览记录，含 input_hash、target_hash、candidate_states_hash、逐题差异/分布/全部表达损失、token、created_at、expires_at；`preview_digest` 对完整元数据、目标、候选摘要、result 正文及有效期规范化后计算，不将自身纳入 hash。候选状态作为不可见缓存，尚不改变活动设置。token 不充当用户授权，只有明确 confirm 才发布。推荐有效期 10 分钟且不得跨本地日期；这是可调整的技术默认值，审核后写入预览 schema，不能在同一预览中变更。

确认时 BEGIN IMMEDIATE：先查请求幂等，再核对 token/digest、未消费、未过期/未跨日、输入事实和题库/掌握摘要、源 policy revision、目标完整配置及候选摘要。任何新增/撤销/迟到导入、题库发布/移除、mastery 变化或配置变化均 409 PREVIEW_STALE。无变化才在同一事务发布候选状态引用（或确定性缓存键）、切换 AppSetting 并增加 revision、登记不可变切换命令与确认损失摘要。失败回滚，旧策略继续；候选缓存不成为活跃状态，可由后续受控缓存清理回收。

确认不再全库回放；输入摘要扫描可在锁内做最小必要核对，初期规模不足以引入服务/任务队列。以后确需优化才基准证明并增加单调 revision，不能以过早引入全站计数器扩大 sync 写链路。并发确认/评分按策略 revision 与事实哈希拒绝过期方。切换后每次评分在同一事务更新该题缓存；queue 缓存必须匹配现事实，否则同步重建或报未就绪，不能继续返回旧记忆。

三类流程用同一机制：

| 流程 | 特别检查 |
| --- | --- |
| fixed→冻结 FSRS | 备份可用/最近恢复演练版本、完整 registry/运行时就绪；展示未转换题仍走旧到期日，不一次性“预热”全库 |
| FSRS→fixed | 从全部有效事实重建 C3；逐 UID 列首次 Again 无成功而无法形成固定计划、其他到期差异；用户确认相同 loss digest |
| 未来配置升级 | 当前仅允许已冻结 C4；将来获批新 ID/完整 hash 后另建状态并全量重放，旧 profile/缓存不覆盖；失败保留原活动配置 |

“备份可用”不能只检查函数存在：实施交付前必须有新协议 JSON/ZIP 往返与恢复证据；实际切换前生成/验证当前一致快照备份（不覆盖旧文件），备份失败阻止确认。对大库的备份与回放同样在写事务外；确认核对其事实摘要仍对应当前输入，变更则重新预览/备份。

功能回退始终运行理解 v3/ZIP v2、rating/retract/commands/C3 的 **1C 兼容 fixed 服务**。不卸载读写协议能力、不删除事件、配置或评分状态，不用旧 DB 覆盖现在的事实。代码回退只能退到具备这些能力的兼容构建；若没有，停新写并保全 ZIP/JSON，等待修复，不能启动旧 1A 继续写。固定侧有损表达不等于数据丢失，原四级事实继续可读可备份；未来再次启用从同一事实重建。

## 7. 候选冻结 DDL 与迁移/恢复计划

候选文件 `0009_review_policy_states.py`，revision=0009/down_revision=0008，仅供审核，**未创建或执行**。编号在获准实施时复核实际 head，不能覆盖其他人的新迁移。保持 0008 现有事件表和全部不可变触发器，原表无需改 rating 枚举或撤销引用；active rating 每日唯一是去撤销后的语义，不能给所有历史 rating 加 `(UID,day)` 唯一索引。

建议最小新增三表，使用字面冻结 SQL，不导入可变 ORM/create_all；下表及 SQL 为待审核的冻结 DDL 候选，获批后逐字实现，不能在历史迁移中调用后来变化的模型：

| 表 | 列、键与约束 |
| --- | --- |
| review_commands | request_key TEXT PK NOT NULL；payload JSON NOT NULL、payload_hash TEXT NOT NULL；event_ids JSON NOT NULL；result JSON NOT NULL。payload 内必须有 schema/action/UID 或 switch target；应用逐字段严格校验。UPDATE/DELETE 触发器拒绝，跨旧 review_requests 同键在写锁内检查；切换命令无评分 event_ids |
| scheduler_states | question_uid、profile_hash、facts_hash TEXT NOT NULL 组成 PK；profile_id FK→scheduler_profiles；state_schema_version INTEGER CHECK=1；adapter_version、projection_version、snapshot_metadata JSON、effective_prefix JSON、state JSON nullable；state=null 必须表示未转换；内外 hash/UID/phase/date 校验由统一入口完成。缓存可更新/删除，但同键异结果视为错误，不静默覆盖 |
| review_policy_previews | preview_id TEXT PK；schema_version INTEGER CHECK=1；input_metadata JSON、input_hash、target_profile_id/hash、candidate_hash、result JSON、created_at/expires_at TEXT、preview_digest 均 NOT NULL。发布时校验完整正文/摘要、类型/时区/候选清单及 source policy revision；不保存凭据/个人原文。预览不是新学习事实 |

增加必要的 UID/profile 查询索引；复用现有 AppSetting 主键，不建第二套活动真源。review_commands 的新旧全局 key 语义须在 v3 读取器和事务入口同次实现；SQLite 单写锁保证检查与插入无并发空隙。事件.profile_id 已有 FK 且新评分仍可用现列；真实命令采用 UUID4，不改变旧确定性历史 ID。暂不为队列建事实表、不引入后台服务。

```sql
-- 仅设计正文，不执行。已有 scheduler_profiles/learning_events/旧请求触发器原样保留。
CREATE TABLE review_commands (
  request_key TEXT PRIMARY KEY NOT NULL,
  payload JSON NOT NULL,
  payload_hash TEXT NOT NULL CHECK (length(payload_hash)=64),
  event_ids JSON NOT NULL,
  result JSON NOT NULL
);
CREATE TRIGGER review_commands_immutable_update BEFORE UPDATE ON review_commands
BEGIN SELECT RAISE(ABORT, 'immutable review_commands'); END;
CREATE TRIGGER review_commands_immutable_delete BEFORE DELETE ON review_commands
BEGIN SELECT RAISE(ABORT, 'immutable review_commands'); END;

CREATE TABLE scheduler_states (
  question_uid TEXT NOT NULL,
  profile_hash TEXT NOT NULL CHECK (length(profile_hash)=64),
  facts_hash TEXT NOT NULL CHECK (length(facts_hash)=64),
  profile_id TEXT NOT NULL REFERENCES scheduler_profiles(id),
  state_schema_version INTEGER NOT NULL CHECK (state_schema_version=1),
  adapter_version TEXT NOT NULL,
  projection_version TEXT NOT NULL,
  snapshot_metadata JSON NOT NULL,
  effective_prefix JSON NOT NULL,
  state JSON,
  PRIMARY KEY (question_uid, profile_hash, facts_hash)
);
CREATE INDEX ix_scheduler_states_profile ON scheduler_states(profile_id, question_uid);

CREATE TABLE review_policy_previews (
  preview_id TEXT PRIMARY KEY NOT NULL,
  schema_version INTEGER NOT NULL CHECK (schema_version=1),
  input_metadata JSON NOT NULL,
  input_hash TEXT NOT NULL CHECK (length(input_hash)=64),
  target_profile_id TEXT NOT NULL REFERENCES scheduler_profiles(id),
  target_profile_hash TEXT NOT NULL CHECK (length(target_profile_hash)=64),
  candidate_hash TEXT NOT NULL CHECK (length(candidate_hash)=64),
  result JSON NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  preview_digest TEXT NOT NULL CHECK (length(preview_digest)=64)
);
CREATE INDEX ix_review_policy_previews_expiry ON review_policy_previews(expires_at);
```

JSON 列并不承担类型/语义校验；统一入口仍严格验证全部正文和 hash。profile_id 与 profile_hash 的对应在 registry 检查，不能因 FK 存在就省略。AppSetting 默认值在 schema 提交后由门禁内的初始化事务插入，仅当 key 不存在时写 legacy fixed/revision=0；不覆盖已有设置。预览正文发布后不原地修改，过期重算形成新 ID；使用记录由不可变 switch command 与递增 policy revision 防重，不另建一套可变消费事实。

迁移流程（后续授权后，仅临时库先演练）：

1. 确认绝对路径和迁移 head，停所有新旧写进程；采集代码/配置/环境与旧事实表清单、行数/规范化逻辑摘要，区分派生表和事实表。0008 回填必须完成。
2. 沿用 migration_backup→sqlite_backup，唯一 UTC+UUID 文件名，SQLite backup API 纳入已提交 WAL；先完整性/外键/摘要检查，备份失败立即阻止 DDL。不复制主 db 文件冒充完整备份。
3. BEGIN IMMEDIATE 冻结 DDL 一次提交；不改旧事实，不自动注册未知配置或启用策略。应用在 schema 完成后严格验证/幂等注册冻结 C4，初始化 fixed 设置；此期间复习/导入/导出门禁，不留下新 profile 被旧 v2 exporter 导出的窗口。
4. 旧库不生成任何 rating；原 checkins/review_schedules 无评分时逐字段不变。空库与 0008 历史库分别验旧表行数/哈希、稳定 UID/来源、integrity_check/foreign_key_check、配置/触发器；scheduler_profiles/AppSetting 只允许申报的 C4/默认设置新增，旧行逐字段不变，不谎报整表哈希相等。重复初始化不追加事实或重复配置。
5. 注入备份失败、DDL 中途失败、注册失败/进程中断，保留失败日志；DDL 回滚或恢复至 schema 已完成但停写状态后幂等重试，不能用修改历史迁移消除失败。开放写入前必须新协议全链路自检就绪。
6. 受控 schema 降级只在没有新命令/评分、没有活动 FSRS、没有新协议专属事实/预览依赖且已完整归档时讨论；默认禁止删除 profile/请求事实。即使仅注册了不可变新 profile，也优先保留 schema 做功能 fixed 回退。0008→0007 原有新事实门禁保持。
7. 若需技术恢复迁移前时间点，在新目录恢复唯一备份并校验；该目录不能替代现库继续写而丢后来事实。原库/新事实归档完整保留，利用兼容服务受控合并，无法安全合并则停写提交统筹，不声称“降级无损”。

保留既有 0007 可变 ORM 非阻塞维护项，除非本次必要代码确实触碰其风险，否则另行处理，不能顺带重构。

## 8. 可独立审核的小步与发布门槛

下列步骤为实施授权的建议边界，均须分别提交统筹；本提案不授予其中任何一步权限。

| 步骤 | 目标与非目标 | 依赖、模块与迁移 | 兼容/测试/验收 | 回滚 |
| --- | --- | --- | --- | --- |
| 1C-A 协议与 schema | registry、typed v3、新 ZIP reader/writer、C3 纯投影、命令/状态/预览 schema；不开放评分或切换 | 批准本文协议/产品细则；review models/scheduler_profiles/event_backup/replay、backup、full_backup；候选0009，复用 setting | 旧 v1/v2/ZIP 原样回读，公开 typed 事实在临时库 JSON/ZIP 无损往返，ACC-1A 窄例外及真冲突拒绝；无新评分时固定计划不变；迁移失败重试证明 | 所有写入口默认 fixed/评分禁用；保留新 schema/协议读取能力和旧证据 |
| 1C-B 原子领域/API | 评分/改分/撤销/幂等/C3/状态同事务；不公开在线启用与 UI | A 验收；review events/service/api/queue、scheduler/adapter 对接；不再加独立业务迁移 | 临时库显式策略测试四级、并发、失败、增量/全量、全部撤销；评分后立即导出/恢复可重建；兼容 fixed API 验证 | 保持用户默认 fixed、评分 feature gate 关闭；兼容服务可继续读存量事实 |
| 1C-C 预览与切换 | 长回放事务外、CAS 确认、队列解释、固定回退；不个人拟合或自动迁移 | B 验收；policy/queue 应用模块、AppSetting、preview/cache 复用 | 三方向预览、变更/过期拒绝、备份失败阻止启用、发布失败不半切换、首次 Again 损失确认；队列逐题可重建 | 用同版兼容服务原子回 fixed；保留全部评分/配置/协议 |
| 1C-D 前端与闭环 | RatingPanel/历史/原因/预览确认及新协议备份提示；不动用户无关组件 | C 验收；第5.3节组件/类型/store；无额外迁移 | 公共组件及临时库浏览器全生命周期；读取/答案/导航不评分、孤立禁用、mastered 到期、分页完整、409 刷新、请求重试；统筹后才开放实际用户切换 | 关闭新交互并用 C 回 fixed；旧固定 UI 保留，新历史和备份仍可用 |

**同次发布的硬门槛：** 第一个可能产生/导入真实 rating 的构建必须同时具备 registry、完整 typed Schema/请求关系、C3、原子事务、v3 导出和导入、ZIP v2 恢复、版本门禁及 fixed 兼容回退。不发布“先记录评分，下个版本补备份”的中间版本。A 可独立交付纯读取能力并关闭评分；B/C 在测试中启用不等于向用户开放。每步冻结当前用户修改清单，不将脏工作区整体重置或提交为本次改动。

## 9. 测试、测量与证据归档计划

### 9.1 固定样本与基线

本轮 **1C 测试未运行；passed/failed/skipped 均为“未运行”，不是 0；所有新指标未测量**。仅做静态检查，未产生测试输入库/实验日志。历史 D-009 的 217 passed/0 failed/0 skipped、提交方全量 397 passed/6 skipped 和公开 200 题重建属于 1B 历史证据，来源见 [复验](1b-reacceptance.md)，不充当本次 1C 测试或接口性能结果。历史无负担/性能改善结论保留；真实记忆效果仍未测量。

实施前建议冻结 1–3 个主要工程指标：①公开断言通过/失败/跳过（项）；②逐题状态/到期日/队列/C3 与全量参考不一致数（题/共同 UID 数）；③事实与备份往返差异数（事实字段/逻辑表行与摘要）。事务故障和过期预览拒绝作为明确案例逐项报告，不用通过率掩盖失败。

样本沿用 [public-1a-v2.json](../tests/fixtures/public-1a-v2.json) 与 [fsrs-public-paired-v1.json](../tests/fixtures/fsrs-public-paired-v1.json) **成对输入**，不是单独评分文件就有 200 题。静态生成器 [build_fsrs_fixture.py](../scripts/build_fsrs_fixture.py) 定义 100 个 legacy UID/200 旧事实和 100 个评分 UID/800 合成评分/40 撤销；未来冻结相同 200 UID、输入顺序及原 1B 截止/窗口（引用归档 manifest 的实际值），保存全量文件哈希、有效事实哈希和共同 UID 分母。为业务协议测试生成**另命名的公开合成 v3 测试集**，包含合法请求/撤销/配置/全局题库；不把离线评分输入冒充可导入业务备份。增加首题四级、同日旧成功+Again、提前/逾期、日界、孤立/改名/mastered、晚导入和故障样本，形成新 dataset_id，不覆盖原 1B 文件或直接计算不同样本间的提升率。保留生成器故意晚记录的旧 day 事实时，按“原发生日已知、记录精度未知”解释，不能拿 recorded_at 当真实动作 cutoff。

实施前在已有版本保存：旧固定 API/300 组原 JS 对照结果、纯 legacy v1/v2/ZIP 往返、200 题离线逐题状态/due 与 C3、旧事实表行数/逻辑哈希、用户脏文件摘要、运行环境和完整配置。1C 新评分接口原来不存在，功能前值写“不适用”；如果无法复现旧代码/输入就写“缺少可复现基线”，不能补造 0。后测使用相同环境、样本、时钟和断言，并新增业务边界案例独立报告。

### 9.2 后续公开测试矩阵

| 范围 | 正常/边界/失败与回放必须覆盖 |
| --- | --- |
| 核心/适配 | 四级首次/提前/到期/逾期；legacy 不预热；零新增也校验 previous/adapter/内层 UID/hash/阶段/记忆/日期/前缀；合法增量=全量；冻结配置 200 题逐题状态和 due 与 1B 参考相同 |
| 时间/撤销 | SG 午夜前后、UTC 日期不同、观察日过期；同日改分一次有效；撤销近期/早期/全部；截止后撤销不改过去快照；跨日在线拒绝但合法归档跨日撤销能重放；迟到前缀变化从事实重建 |
| 事务/API | 同键同/异载荷、同日重复、多目标/缺失目标、并发首次/改分/撤销/切换；事件后/投影后/状态后/请求前/提交前故障全部回滚；旧重试结果不重复执行，FSRS 旧新写边界 |
| C3/固定兼容 | H/G/E 成功、Again 仅已有成功、同日独立成功并集、独立旧忘记保留、评分不改手动标记；固定回退旧 undo 的混合原因及 mastery 恢复；首次 Again loss；旧 API 响应/计数与 1A 对照 |
| 队列/组件 | today/overdue/transition/after-again 原因、相同快照相同排序/hash、无隐藏上限、分页全可达、孤立项禁用、mastered 到期、无计划新题；读/导航/答案不评分；键盘/重复点击/断网重试/409/UI失败恢复 |
| JSON | 既有 v1/v2、新 v3 重复/双库汇合、ACC-1A recorded_at 窄例外、真评分/retract 冲突拒绝；已有评分影子后导入独立 v1 标记再撤销评分，旧事实仍在；同日分叉冲突、未知配置/字段、篡改哈希/请求/投影/引用；导入原子、JSON 不启用源策略、固定及 FSRS 目标合法迟到重建 |
| ZIP/迁移 | 空库/历史库→候选head、43旧事实表或届时实际表清单保全、唯一备份含 WAL、integrity/FK、备份/DDL/注册失败及重试；ZIP v1/v2恢复新目录、最低读取器、坏摘要/文件/路径/超限拒绝；缓存坏可重建，事实坏拒绝 |
| 预览/回退 | 输入事件/题库/mastery/配置/日期/有效期/源策略改变拒绝；token/result/candidate 单独篡改拒绝；发布前再核对；长回放不占写锁，确认失败不半切换；fixed↔FSRS、未来独立配置隔离；禁止旧二进制持续写回退 |
| 临时库 E2E | 公共全局题库→明确启用→四级→due/原因→改分→撤销→重建→v3双库合并/ZIP新目录恢复→fixed回退→再次启用；全过程比对事件/请求、C3、state与队列及计数 |

测试必须显式将绝对 DATABASE_URL 指向新建临时目录，assert 不等于正式路径；所有 fixtures/浏览器服务/image storage 同样隔离。沿用现有虚拟环境，不安装新依赖；私有 baseline 不为通过数量而启用，分别报告 skipped 及原因。受影响 1A 公开回归、1B 全部边界/封存回归、备份/sync/迁移回归及全量后端在获准实施时执行；前端采用现有测试工具，不只 mock 正常响应。同步改题/回滚题库后稳定 UID 与评分事实继续关联。

将来获批后的命令模板（**本轮未执行**，`<run-dir>`/新测试文件先在实施时确定，不冒充现成脚本）：

```powershell
# 工作目录 D:/桌面/interview-trainer/app；每次新 run_id，目录须尚不存在
$env:DATABASE_URL = 'sqlite:///<run-dir>/isolated-tests.db'
./.venv/Scripts/python.exe -m pytest tests/test_review.py tests/test_learning_events.py tests/test_learning_event_identity.py tests/test_learning_event_migrations.py tests/test_learning_backup.py tests/test_sync.py -q --junitxml='<run-dir>/public-compat.xml'
./.venv/Scripts/python.exe -m pytest tests/test_fsrs_scheduler.py tests/test_learning_replay.py tests/test_learning_reuse_boundaries.py tests/test_learning_baseline_seal.py tests/test_learning_offline_cli.py -q --junitxml='<run-dir>/offline-compat.xml'
# 拟新增 test_review_ratings/policy/queue/backup_v3：名称及 fixture 在实施时冻结
./.venv/Scripts/python.exe -m pytest tests -q --junitxml='<run-dir>/backend-all.xml'
# 原 1A 演练理解旧head；先在1C-A适配新版协议/候选head再运行，保留原证据
./.venv/Scripts/python.exe scripts/verify_learning_events.py --output '<run-dir>/migration-restore.json'
```

前端未来按 [package.json](../frontend/package.json) 的现有 `test`/构建命令执行，独立浏览器 E2E 的 fixture、服务端口、临时 DB/image 路径及确切命令在实施前冻结并保存；不照搬可能使用旧默认库的启动脚本。pytest 启动/迁移耗时不当作接口延迟。

### 9.3 负担、性能及真实反馈边界

本轮不以性能优化为目标，不增加性能实验。若获准沿用 1B 同样口径对照：每日到期量为截止点快照里 `due_day == d` 的下一到期日直方图（题/日），峰值为同窗口最大值；不是 `due_day <= d` 的积压队列，也不模拟每天完成后反复排期。逾期为 cutoff 的本地今日减 due_day 且差值>0，按 1–7/8–30/31+ 天分桶，分母为两侧都有非空计划的同一共同 UID，未转换/无计划/首次 Again 无法表达和窗外到期单列。历史有评分事实总数固定，不能把计划量下降描述成实际完成量下降；假定“每天按计划执行”的未来路径另标合成模拟，不混入历史回放。

如后续明确测回放耗时，沿用先冻结输入再 compare，每侧预热 2 次、计时 10 次，使用 perf_counter、同机/同 Python/依赖/时钟、fuzz=false、无随机评分（若生成样本则固定并记录 seed），保留全部原始值/失败和中位数，单次业务计算不含 DB准备/脚本启动。若改变重复次数/窗口/样本即生成新 baseline/run，不改既有 manifest；1B 封存 v2 的 manifest 正文摘要仍由独立 checksums 覆盖，比较前/发布前均验证。少样本不夸大 P95，不只报告最佳值。

1C 上线并获用户明确使用后可积累真实自报 Again/Hard/Good/Easy、实际 UTC/SG日期、目标配置、UID/可用题库版本、改分/撤销及推荐版本；这些是自报反馈，不是客观面试评分或记忆实验。后续若要评估记忆效果，需要预先定义随访窗口、实际间隔、未反馈/失访、样本规模和对照口径，另行审核。retention=0.9 是目标参数，不能写实际 90%记忆率；无随访不能称减少遗忘或提高面试通过率。

### 9.4 数据清单、原始结果与前后对照

每轮新目录 `app/artifacts/1c/<UTC-UUID-run_id>/`，建议包含：

```text
inventory-before.json / inventory-after-each-round-N.json / inventory-final.json
source/       # 代码HEAD+dirty状态+逐文件SHA、C4完整正文、协议/迁移版本
environment/  # Python/OS/依赖完整清单、时区、线程/缓存/随机设置
inputs/       # 公共题库、旧v1/v2、新v3样本、事件顺序、截止点/窗口与全部哈希
baseline/ candidate/ rebuilt/ restored/ rollback/ failures/
commands.jsonl, logs/*.stdout.txt, logs/*.stderr.txt, junit/*.xml
measurements/*.json-or-csv, comparison.json, summary.md
manifest.json, checksums.sha256
```

实施前、每轮测试后、交付前核对输入、基线、候选、日志、报告和失败样例是否齐全，缺项不能标“通过”。记录 run_id、代码提交与工作区内容哈希、数据集/题库/算法/配置/解释器/状态/业务协议版本、环境、确切命令、起止UTC/耗时、输入/输出规模及 passed/failed/skipped/errors。模型/Prompt/Token/成本此阶段“不适用”，不是 0 或 Mock 用量。命令有退出码、原始 stdout/stderr，JUnit 各类分别统计，不将 skipped 当 passed。

manifest 写完后用独立 checksums 覆盖正文和必要文件，避免循环哈希；封存清单自身摘要另记交付说明。复用 1B 封存的入口/发布前复核原则，单改窗口、截止点、run ID 或输入文件失败留证不发布。SHA256 是对照清单的内容一致性，不冒充签名/身份认证。临时输出先归档核验后才清理；旧 run、原提交和统筹证据绝不覆盖。公开摘要只含合成/脱敏数据、版本和指标，个人简历/题库原文/凭据不进入公开报告；私有输入如获准使用，仅在受控本地独立目录，公开表只报合法聚合及不能复现的限制。

当前前后对照（提案阶段）：

| 指标 | 单位/样本与分母 | 实施前基线 | 候选 | 差值 | 证据与适用范围 |
| --- | --- | --- | --- | --- | --- |
| 1C 正常/边界/失败测试 passed/failed/skipped | 项；未来矩阵冻结后定数 | 未运行；新接口原不存在 | 未运行 | 未测量 | 本文仅方案，不借用1B测试数 |
| 状态/due/C3/队列不一致数 | 题/同200公共UID；扩展案例另列 | 1B旧结果为历史参考，1C基线待冻结 | 未测量 | 未测量 | [D-009](1b-reacceptance.md)，非本轮实测 |
| 迁移/备份往返差异 | 事实字段/表行数/逻辑摘要 | 1A历史证据可引用，1C迁移基线未采集 | 未测量 | 未测量 | 未来临时库 migration/restored/rollback |
| 每日到期量/峰值/逾期分布 | 题/日、题、日分桶；同窗口共同UID | 1C 未测量 | 未测量 | 未测量 | 历史1B无改善不改写；模拟不代表实际负担 |
| 回放耗时 | ms；若获准预热2/计时10，全部值 | 1C 未测量 | 未测量 | 未测量 | 非本次目标，无运行日志 |
| 真实记忆/求职收益 | 需另定义随访/真实样本 | 未测量 | 未测量 | 未测量 | 不以0.9、合成测试或测试数推算 |

当前证据支持的简历表述：**“完成固定间隔与 FSRS 业务接入的方案设计，明确不可变评分、版本隔离、备份兼容及可逆切换的验证与回滚边界。”** 本轮不能写已经上线四级评分/每日 FSRS 队列、完成 1C 迁移/恢复验证、降低负担/耗时或提高保持率；既有 1B 已验收工程成果可另据其原始证据准确表述。

## 10. 集中待审核选择、冲突与建议验收标准

本轮未发现必须改动 C1–C5 或冻结 C4 才能写成方案的冲突。以下均为本提案新增建议，等待集中审核；不把作者推荐写成用户已批准，也不在完成提案前逐项打断征询。

| 新选择 | 推荐及理由 | 其他路径与边界 |
| --- | --- | --- |
| 业务 JSON/ZIP 外层版本 | JSON v3 + ZIP v2，明确能力及最低读取器；新读旧、旧拒新 | 维持 v2+能力仍不能令旧 reader 可读，版本歧义更大；若统筹选择备选需修订整套矩阵后再实施 |
| 历史在线补录 | 首版不开放，只接受当日真实评分；合法旧归档仍读入 | 以后若需补录，必须区分真实反馈时刻/录入时刻和可信来源，不能伪造历史评分 |
| 跨日在线改分/撤销 | 首版仅同日；晚收到的合法撤销仍按事实回放 | 开放跨日纠错需单独 UI/权限/预览规则，保持 target_day 与真实撤销时刻区分；不影响当前历史回放能力 |
| fixed 模式新四级写入 | 拒绝，避免用户未启用却积累不参与当前调度的评分；JSON合并仍无损保留 | 若要支持需明确产品含义和旧写操作冲突，不默认开“影子评分” |
| fixed 回退旧 undo 作用于混合原因 | 继续撤销今日对应每日标记的全部原因，含对应评分的追加撤销，显式显示影响；保留独立另一类旧事实和手动 mastery | 单纯只撤 legacy 会出现旧 API“撤销成功”后投影仍在；直接报错又削弱 fixed 旧语义，不能静默任选 |
| ZIP 恢复活动 FSRS | 完整保存源设置，但显式确认恢复并继续后才开放写入；此前只读恢复门禁 | 自动启用违反显式原则；静默改回fixed又不等于完整恢复，均不推荐 |

AppSetting CAS、三张辅助表、10分钟且不跨日的 token、按到期/UID 排序、无损默认 v3 是本文技术推荐，统筹可在不变更已确认行为的前提下集中审查。若审核要求改变冷启动、C3 计数/投影或 C4 数值，须先停受影响实施并提交决策变更，不以常规实现选择绕过。

建议 1C 验收以这些事实为门槛：完整公开生命周期通过且分别列 passed/failed/skipped；旧固定/1A兼容无回归；固定C4与200题参考逐题一致；所有活动状态可从不可变事实重建；配置/状态/幂等边界包含零新增；真冲突原子拒绝；新事实可即时无损JSON/ZIP往返；首次Again表达损失真实展示；过期预览/事务失败不半切换；固定回退保留全部事实/新协议；用户修改与旧归档摘要保全；迁移前后/恢复/失败原始证据齐全。私有baseline跳过如实记录，不能替代公开关键断言。

通过这些工程标准也不等于学习效果改善。统筹审核本文、明确实施范围后才能开始 1C-A；本次提交到此停止，等待统筹审核。

## 11. D-010 后获准修订与执行契约

用户已确认 P1C-01～07，授权连续 A～D；原审核与决策原文保留。正式库不连接，正式使用继续 fixed；冻结配置、无推断冷启动和 C3 不变。以下是 PLAN-1C-001/002/003 及 CONFLICT-1C-001 的逐项响应，状态均为“已响应，待统筹复验”。

### PLAN-1C-001：单题一致只读状态

新增 GET `/api/review/{uid}/state`，全局 UID 无历史也可读取。响应包含 `question_uid, local_day, timezone, policy{profile_id,profile_hash,policy_revision}, question_facts_hash, active_rating{event_id,rating,local_day}|null, last_rating|null, counts{success_days,effective_rating_days}, schedule{due_day,converted,reason_codes,overdue_days}, undo_effects`。active_rating 仅当前日，last_rating 为历史最后有效评分。空白题/全部撤销返回 active_rating=null、无独立旧历史时 due_day=null；未来计划仍返回 due_day。幂等旧响应只当收据，重读此接口获取当前状态。GET 不写事件、设置、投影或缓存。

所有复合读取在第一条 SELECT 前显式 `BEGIN`，读取 policy、事实、题库及掌握状态并复制 DTO，结束读事务后再计算。queue 和 preview 同样遵守。在线日捕获一次 UTC now，Singapore 日期用于 observed_local_day；服务端提供 facts hash，不由客户端计算。评分严格请求为 request_key、rating（retract 无此字段）、observed_local_day、expected_question_facts_hash、expected_policy_revision。replace/retract 的路径含当前有效 event_id。

GET 缓存缺失从快照内存重建返回；不在读请求中发布缓存。单题命令在 BEGIN IMMEDIATE 内从事实计算并同事务写入；preview 在显式读事务关闭后长算，confirm 先核对完整输入摘要（事件、配置、题库、掌握、policy、日期/有效期），再发布候选，过期计算不能覆盖新状态。

### PLAN-1C-002：严格命令与切换收据闭包

commands 分为 rating/replace/retract 与 switch 两类，严格字段、类型和关联。评分命令 payload 采用上述请求并含 action、question_uid、target_event_id（rating 为 null）；result 保存首次单题状态及 changed/event_ids，必须与事实 UID/评分/撤销一致。改分首事件挂 request_key，其余 event_ids 通过命令显式关联。

switch payload 字段为 `action=switch, request_key, preview_token, preview_digest, ack_loss_digest`；另保存自足 `receipt{schema_version:1,source_profile_id,source_profile_hash,target_profile_id,target_profile_hash,source_policy_revision,result_policy_revision,confirmed_loss_digest,input_hash}`，result 保存首次 `{policy,changed:true}`；`event_ids=[]`。规范化 payload_hash 绑定 payload 与 receipt，revision 必须严格递增 1。source/target 完整配置正文都纳入 learning.profiles 闭包。preview_token/digest 是已确认历史的来源标识，不是可执行引用；JSON 不导出 preview 缓存，导入不解引用、不消费、不执行源切换，只保存不可变收据及首次结果。缺配置、同键异载荷、篡改收据或评分关系拒绝整批；目标活动策略保持原值。v3 commands 采用上述统一外层，非 switch receipt=null。

### PLAN-1C-003：恢复持久门禁

每次完整 ZIP 恢复在 staged DB 中写专用 AppSetting `review:restore-v1`，含 `restore_id(UUID4), archive_sha256, status=pending, schema_version=1, source_policy, confirmed_request_key=null`；即使源库曾确认或 archive 相同，也创建本次新 ID/待确认状态，不能继承源恢复授权。校验成功才原子 rename 到新目录。保留源 policy，不静默切 fixed。

应用请求中间件每次以明确连接检查此持久状态，启动/重启仍 pending 时禁止所有业务写入（包括偏好、导航、旧动作、导入、sync），经核对无写副作用的 GET/健康与本次恢复确认入口可用；旧图片解析、导入草稿刷新 GET 也阻止，不能仅按 HTTP 动词判断只读。后台恢复/预热写入也受启动门禁约束。GET `/api/review/restore` 返回本次上下文；POST `/api/review/restore/confirm` 接收 request_key、restore_id、archive_sha256，显式一致读/事务内核对、全事实/profile 校验并重建后，在同事务改 confirmed，保存本次确认键。失败回滚仍 pending，重启继续只读；同键同上下文重复确认只重取，同键异载荷/新 ID 拒绝。每次另目录恢复均重新确认。未知/畸形门禁 fail closed，不能删字段恢复可写。

### CONFLICT-1C-001：最小掌握状态归属保护

候选 0009 增加旁表 `review_mastery_owners(question_id PK,status_revision,status_owner)`，缺行解释为 revision=0/owner空，避免新ORM列破坏旧schema演练。手动 clear/weak/mastered 每次都递增 revision 并清 owner，即使值未变，view 不递增。旧 forget 写 weak 时递增 revision 并以相应 forget event_id 作为 owner；undo-forget 仅当仍归属于被撤销 forget 且版本保护一致时恢复 prior_status，再递增并清 owner。评分/retract 评分始终不写 mastery。

为不修改冻结事件列，另加 `review_mastery_guards(event_id PK FK, status_revision NOT NULL)`，仅在本地新 forget 同事务登记，UPDATE/DELETE 禁止。v3 state.progress 增加 revision/owner 与 guards 完整列表，校验 guard/目标 legacy_forget/profile/版本；JSON 合并已有目标 mastery 优先，不将源 owner 绑定到本地同值手动状态。新行采用源状态但归属清空，源 guard 作为历史保全，不赋予本地 undo 所有权；ZIP 保留本地完整归属。旧 v1/v2/0008 无保护信息时解释为 owner 空/归属未知，undo 只撤销遗忘事实、不冒险恢复 mastery；这保持后续手动标记保护，不能把无法证明的旧所有权推断出来。旧无手动历史测试在新服务新 forget 仍可正常恢复。DDL 增量不重写历史迁移或学习事实。

### 执行与验收映射

A 新增 0009/ORM/registry/guards、v3/ZIP v2/C3与持久恢复；B 单题读取、评分/改分/撤销、旧动作及掌握保护；C 一致队列、preview/CAS/收据、fixed回退；D 新前端/历史/确认/备份闭环。每步先新增失败回归，记录 red→green、相关兼容和回退；首个可发布评分构建同时含完整备份恢复。完整后端、相关前端、显式临时库端到端及迁移/回滚演练最后联合验证，不能停在某个步骤。

新增重点：无历史读取→首次评分、刷新后改分/撤销、全部撤销重读、迟到/并发/事务失败、手动 clear→weak→undo保护、v1独立事实不被评分影子吞掉、switch跨库完整往返但不激活、恢复pending跨重启/失败重试/再次恢复、过期计算拒绝发布。性能未作为优化目标；工程基线、逐次日志、失败和 skipped 均按第9节及PLANS3.4归档。
