# BioClaw

[![CI](https://github.com/georgexu521/bioclaw-cli/actions/workflows/ci.yml/badge.svg)](https://github.com/georgexu521/bioclaw-cli/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
[![Platform](https://img.shields.io/badge/platform-linux%20server%20first-0b5fff?logo=linux&logoColor=white)](#cli-first-linux-server-ready)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](https://github.com/georgexu521/bioclaw-cli/pulls)
[![Issues Welcome](https://img.shields.io/badge/issues-welcome-brightgreen.svg)](https://github.com/georgexu521/bioclaw-cli/issues)
[![Roadmap](https://img.shields.io/badge/roadmap-public-blue.svg)](ROADMAP.md)
[![Contributing](https://img.shields.io/badge/contributing-guide-1f883d.svg)](CONTRIBUTING.md)
![Status](https://img.shields.io/badge/status-beta-orange)

![BioClaw Hero](assets/hero.svg)

**BioClaw is a CLI-first bioinformatics agent for Linux servers and local workstations, focused on safe, auditable, workspace-bounded execution.**

BioClaw 不是“聊天工具壳”，而是把 AI 真正放进生信项目流程里的执行层：
- 默认只在 workspace 内执行，降低误操作风险
- 全链路可追踪（策略、命令、结果、报告）
- 经验可沉淀为可复用流程（memory -> skill）

## CLI-First, Linux-Server Ready

- 产品形态就是终端工具：围绕 `bioclaw` 命令设计，不依赖 GUI。
- 主要使用场景是 Linux 服务器：适合 `ssh` 登录后直接执行任务与运维巡检。
- 默认执行策略是 `host-guarded`，在服务器上可先无 Docker 起步，再按需切换 sandbox。
- 支持通过脚本、CI、队列/守护进程（`daemon`）接入团队日常流程。
- `install.sh` 不会自动安装 Docker 或生信工具，便于按你们现有服务器基线自行管理依赖。

## Why BioClaw

在教学和科研协作场景里，常见痛点不是“AI 不会回答”，而是：

- 执行边界不清：能说但不敢放手做
- 过程不可审计：出了问题很难复盘
- 经验不复用：每个项目重复踩坑

BioClaw 的核心目标：**让 AI 执行默认安全、产出可复现、经验可积累。**

## Quick Links

- Start here: [安装指南（学生）](docs/安装指南_zh-CN.md)
- Team operations: [管理员手册](docs/admin-guide-zh.md)
- Security model: [安全模型说明](docs/安全模型_zh-CN.md)
- Full docs: [文档索引](docs/README.md)
- Contribution guide: [CONTRIBUTING.md](CONTRIBUTING.md)
- Project roadmap: [ROADMAP.md](ROADMAP.md)

## What Makes It Different

| Conventional AI Tooling | BioClaw |
|---|---|
| 对话强，执行弱 | 对话 + 受控执行一体化 |
| 结果在聊天记录里 | 结果落到 workspace 报告与审计轨迹 |
| 经验难传承 | memory/skill 机制可长期复用 |
| 环境策略松散 | 默认 guardrail + 可配置 sandbox/host 模式 |

## How It Works

```mermaid
flowchart LR
  U["User Task"] --> P["Policy & Boundary Checks"]
  P --> R{"Execution Route"}
  R -->|"sandbox_enabled=true\nDocker available"| D["Docker Sandbox"]
  R -->|"default / fallback"| H["Host-Guarded Execution"]
  D --> A["Audit + Runs + Report"]
  H --> A
  A --> M["Memory / Skill Promotion"]
```

## 30s Session Preview

![BioClaw Terminal Demo](assets/demo-terminal.svg)

## Architecture Snapshot

![BioClaw Architecture](assets/architecture.svg)

## Core Capabilities

- Workspace-first execution guardrails
  - 路径逃逸、危险命令、写入操作都在策略层可控。
- Auditable runtime
  - 运行元数据、审计日志、报告可追踪可回放。
- Guided bioinformatics workflows
  - `qc / align / variant / report` 向导化流程。
- Memory and skill system
  - 项目经验可沉淀并提升成团队 SOP。
- Ops-ready controls
  - `doctor / daemon / heartbeat` 支撑运维巡检与队列管理。

## Runtime Model (Important)

- 默认执行策略：`host-guarded`（`sandbox_enabled=false`）
- 若启用 sandbox 且 Docker 可用：走 Docker sandbox
- 若 Docker 不可用：可按策略回退 host-guarded
- `install.sh` 不会自动安装 Docker 或生信工具（如 `fastqc/bwa/bcftools`）

## Who It's For

- 生信教学团队（课程/训练营/实验课）
- 研究组内部协作（多项目并行、可审计要求高）
- 需要“可控 AI 执行”而非纯聊天的个人研究者

![BioClaw Use Cases](assets/use-cases.svg)

## Quick Start (Minimal)

```bash
./install.sh
bioclaw config setup
bioclaw
```

详细安装和使用请看文档，不在首页展开。

Linux 服务器常见用法（示例）：

```bash
ssh <user>@<server>
git clone https://github.com/georgexu521/bioclaw-cli.git
cd bioclaw-cli
./install.sh
bioclaw config setup
bioclaw doctor
```

## Docs

- [安装指南（学生）](docs/安装指南_zh-CN.md)
- [操作手册（学生）](docs/操作手册_zh-CN.md)
- [管理员手册](docs/admin-guide-zh.md)
- [安全模型说明](docs/安全模型_zh-CN.md)
- [文档索引](docs/README.md)

## Open Source

- License: [MIT](LICENSE)
- Contributions: PRs and issues are welcome
- Stage: beta (teaching/research production workflows)

## Vision

Build a bioinformatics AI execution layer that is **safe by default, auditable by design, and reusable across teams**.
