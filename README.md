# Interview Trainer

面向求职者的本地面试训练应用，包含可追溯题库、学习记录、复习计划、简历题单和大模型文档识别。后端为 FastAPI，前端为 Vue 3。

后续优化方向以 [AGENTS.md](AGENTS.md) 为准：可信题库、FSRS 自适应复习、知识关系和版本化评测。路线图不代表相关功能已经全部完成。

## 本地启动

需要 Python 3.11 及以上、Node.js 22.12 及以上。Windows PowerShell：

```powershell
cd app
.\start.ps1
```

首次运行安装依赖、构建前端并初始化数据库。默认使用 `examples/` 内的 3 道虚构题目及虚构简历，运行不依赖任何真实个人资料或外部笔记仓库。

模型功能可选：将 `app/.env.example` 复制为 `app/.env` 后自行填写供应商配置。模型密钥只在后端使用。

## 仓库与本地数据

- 本仓库提交程序源码、测试、通用说明和虚构示例。
- 真实简历、生成题单、SQLite 数据库、发布快照、上传图片、备份、日志和旧 HTML 题库保留在本机，并通过 `.gitignore` 排除。
- 原面试笔记单独维护在文档仓库；接入自有笔记时，在被忽略的 `.env` 中设置 `NOTES_ROOT` 和本地清单路径。
- 私有目录请使用 `private/`。不要将真实简历复制到 `examples/` 或测试源码中。

## 测试

```powershell
cd app
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix frontend test
npm --prefix frontend run build
```

公开版始终执行独立的空库初始化与复习测试；依赖原有 1250 题和个人关联数据的历史回归，在没有私有基线时会明确跳过。恢复这些回归的配置见 [仓库隔离与隐私说明](docs/repository-privacy.md)。

## 提交检查

克隆后启用随仓库提供的本地检查：

```powershell
git config core.hooksPath .githooks
git add .
python .githooks/check_public.py staged
```

`pre-commit` 检查 Git 索引；`pre-push` 检查待推送的提交历史。检查能拦截常见的私有路径、凭证格式，以及本机配置的个人标识，但不能替代人工核对。参见 [隔离与上传说明](docs/repository-privacy.md)。
