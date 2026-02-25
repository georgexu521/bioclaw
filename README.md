# BioClaw

[![CI](https://github.com/georgexu521/mac-bioclaw/actions/workflows/ci.yml/badge.svg)](https://github.com/georgexu521/mac-bioclaw/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)

BioClaw is a bioinformatics agent CLI focused on one thing: running real project tasks in a **workspace-constrained and auditable** way.

面向生信教学和项目协作场景，BioClaw 将“可执行 AI”落到工程化流程中：
- 在受控 workspace 内执行命令，降低误操作风险
- 用 memory/skill 机制沉淀经验，减少重复造轮子
- 通过 wizard + report + daemon，把日常流程标准化

## Why BioClaw

很多“能聊天的 AI 工具”在实验场景里会遇到同样的问题：
- 任务能说清，但执行不可控
- 经验分散，跨项目难复用
- 运行过程和结果缺乏可追踪性

BioClaw 的定位是：**让 AI 在可控边界内，持续交付可复现的项目产出**。

## Core Capabilities

- Workspace-first execution
  - 命令默认在 workspace 边界内校验，支持高风险命令确认和写入审批策略。
- Sandbox / host-guarded dual path
  - Docker 可用时走 sandbox；不可用时可按策略回退 host-guarded。
- Memory system for project continuity
  - 支持 long-term、daily、project 多层记忆检索，并可重建日记忆索引。
- Skill generation from project memory
  - 可从 `memory/projects/<project>.md` 自动生成 `skills/<name>/SKILL.md` 作为可复用流程模板。
- Guided bioinformatics workflows
  - 内置 `qc / align / variant` 向导流程与工具安装建议。
- Ops-ready reporting and queueing
  - 支持 daemon 队列、状态巡检、报告生成与审计日志。
- Heartbeat health checks
  - 可定期检查磁盘空间、队列积压、失败任务并记录历史。

## Quick Start

### 1) Install

```bash
cd <your-path>/bioclaw-cli
./install.sh
```

If `bioclaw` is not found after installation:

```bash
source ~/.zshrc
which bioclaw
```

### 2) First-time setup (manual confirmation)

```bash
bioclaw config setup
```

`install.sh` only handles installation and PATH setup.
It does **not** write default user values for `workspace/model/api`.

### 3) Launch

```bash
bioclaw
```

For first-time users (TTY), `bioclaw` will auto-enter setup when key config is missing.

## Typical Workflow

```bash
# 初始化 workspace
bioclaw init --workspace /path/to/workspace

# 进入交互式配置中心
bioclaw config

# 生信向导任务
bioclaw wizard setup-project --workspace /path/to/workspace
bioclaw wizard qc --workspace /path/to/workspace
bioclaw wizard align --workspace /path/to/workspace
bioclaw wizard variant --workspace /path/to/workspace

# 生成报告
bioclaw wizard report --workspace /path/to/workspace --open
```

## Memory & Skills

推荐实践：
- `MEMORY.md` 存放长期规则、团队约定、通用约束
- `memory/daily/*.md` 存放最近执行记录（默认优先近期）
- `memory/projects/*.md` 存放项目级经验总结
- `skills/<name>/SKILL.md` 存放可复用 SOP（可由项目记忆自动提升生成）

常用命令：

```bash
bioclaw remember add --scope project --project rnaseq "记录本次比对参数与坑点"
bioclaw remember search --project rnaseq "STAR index mismatch"
bioclaw skill promote --project rnaseq --name rnaseq-standard --overwrite
bioclaw skill list
```

## Security Model (Summary)

- Pre-check: policy + shell guard
- Execution:
  - `sandbox_enabled=true` 且 Docker 可用 -> Docker sandbox
  - 否则 -> host guarded（仍受 guard 约束）
- Sensitive operations:
  - 高风险命令需确认或拒绝
  - 超出 workspace 边界的操作会被拦截

详见：[docs/安全模型_zh-CN.md](docs/安全模型_zh-CN.md)

## Documentation

- [安装指南（学生）](docs/安装指南_zh-CN.md)
- [操作手册（学生）](docs/操作手册_zh-CN.md)
- [管理员手册](docs/admin-guide-zh.md)
- [安全模型说明](docs/安全模型_zh-CN.md)
- [文档索引](docs/README.md)

## Development

```bash
python -m pip install -e .[dev]
pytest -q
ruff check .
mypy
```

## Project Status

BioClaw is under active iteration for bioinformatics teaching and research operations.
Issues and pull requests are welcome.
