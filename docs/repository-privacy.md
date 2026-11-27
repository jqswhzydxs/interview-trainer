# 仓库隔离与隐私说明

## 三类文件

| 类别 | 位置 | 是否提交 |
| --- | --- | --- |
| 面试笔记 | 独立 interview-notes 仓库 | 按文档仓库的允许清单提交 |
| 项目源码、通用文档、虚构示例 | interview-trainer | 提交 |
| 真实简历、生成题目、私有映射 | `private/` 或外部个人目录 | 不提交 |
| 数据库、发布快照、图片、备份、日志 | `app/data/` | 不提交 |
| 模型密钥、本机路径 | `app/.env` | 不提交 |
| 旧单文件题库 HTML、截图、个人验收报告 | 本机原位置或 `private/` | 不提交 |

`backend/resume/`、简历页面组件及相关测试是功能源码，可以公开；真实简历内容和真实生成结果是运行数据，必须排除。文件名叫“源码”并不自动代表安全，示例和测试也不能夹带个人资料。

## 本地使用个人题库

在 `app/.env` 中配置，路径不要写入 `.env.example`：

```dotenv
NOTES_ROOT=D:/your-private-notes
NOTES_SYNC_CONFIG=../private/notes.local.json
BANK_SNAPSHOT=private/bank.json
PROJECT_LINKS_FILE=private/project-links.json
```

`NOTES_SYNC_CONFIG` 的相对路径以 `app/` 为基准；`BANK_SNAPSHOT` 和 `PROJECT_LINKS_FILE` 的相对路径以仓库根目录为基准。保留原来的数据库时，启动初始化会复用已发布题库，不用示例数据覆盖现有学习记录。

个人历史回归还需要原来的笔记和缺失文件的历史快照。在 PowerShell 中设置本机私有配置后运行：

```powershell
$env:RUN_PRIVATE_BASELINE_TESTS='1'
$env:BASELINE_GIT_ROOT='D:/your-private-notes'
$env:BASELINE_GIT_REF='your-local-baseline-ref'
cd app
.\.venv\Scripts\python.exe -m pytest -q
```

这些回归包含固定题量、固定知识点和历史定位约束，不能用虚构的 3 题样本冒充通过。公开示例验证与个人历史基线验证应分别说明结果。

## 上传到新远程仓库

先在 GitHub 创建一个空仓库，建议初次设为私有；源码审查完成后可以改为公开。不要初始化 README、License 或 `.gitignore`，因为本地已有这些内容。

```powershell
git config core.hooksPath .githooks
git status --short
python .githooks/check_public.py head
git remote add origin https://github.com/YOUR_ACCOUNT/YOUR_NEW_REPOSITORY.git
git push -u origin main
```

本仓库使用全新的 Git 历史，不复制旧混合仓库的 `.git`。`.gitignore` 只影响未跟踪文件，不会清理已经提交的隐私。即使最新版删除了隐私文件，旧提交也仍可能包含它们。

不要使用 `git add -f`、`--no-verify`、`git push --all` 绕过检查。不要把 `private/`、`app/data/`、`.env` 或旧仓库 `.git` 打包上传。

## 原文档仓库的历史

文档仓库中的本地混合提交作为恢复依据保留在原分支。日常文档提交改用从 GitHub 文档版本派生的文档分支，推送检查会拒绝带私有路径的提交。普通推送不应使用包含混合历史的旧分支。

该措施保护未来提交；它不代表扫描了每一份文档的所有自由文本，也不抹除已经对外公开过的信息。发布前仍应浏览最终差异。
