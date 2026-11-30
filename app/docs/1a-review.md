# 1A 只读审查与修复

2026-11-28 使用 executing-plans / requesting-code-review 要求的独立只读审查。范围仅 PLANS 1A，基于 HEAD `f65b8bf32b1822f904cc766fb3ce808a2bebd411` 上的本次工作区差异和新增文件。审查未修改工作区，不包含用户既有前端、简历文档及后续单元。

| 发现 | 处理及证明 |
| --- | --- |
| 合并同题同日独立事件后，按日撤销只撤一条，重建会恢复标记 | 重要；成功/忘记分别用 `test_undo_after_merging_independent_same_day_facts_replays_consistently` 复现失败，再改为同事务逐个追加撤销，测试通过。 |
| 题目退役后先做题库校验，拒绝合法幂等重试 | 按对可靠重试的实际影响升级为重要；`test_idempotent_api_retry_survives_question_retirement` 先失败，再将已保存请求查找放到新写入题库校验前，测试通过；新请求仍拒绝退役题。 |
| 旧 checked-only 行残留 priorStatus，导出 v2 后与事件不一致 | 重要；v1 导入和迁移历史行两种路径先复现失败。仅规范化导出的无效 priorStatus，保留迁移时旧表原值/哈希，相关测试通过。 |

执行者额外先写失败回归并修复了：DDL 中断后的表残留、导入旧回填事实被误判为可删除、请求载荷与事件不一致、全部撤销后的空计划重建、配置中布尔值与整数的 Python 相等陷阱、旧 v2 预览忽略本地后来撤销。最终命令与结果见执行记录。

延后的小项：ORM `LearningEvent` 的约束声明尚未逐项复制冻结 DDL 中的时间精度一致性及 rating NULL 检查。当前生产使用 Alembic 的冻结 DDL，这些约束已在数据库生效；后续 metadata 对齐时处理，不影响本次运行与数据约束。0007 的既有可变 ORM 风险继续按 PLANS 维护，不改历史迁移。

未判断后续阶段、真实用户数据库效果或用户既有前端修改；这些是明确排除的范围，不作为 1A 验收结论。最终统筹验收仍由统筹方决定。
