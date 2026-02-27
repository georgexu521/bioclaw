# BioClaw 管理员 SOP（部署与运维）

本文是执行手册，面向实验室管理员和运维同学。

## 1. 目录与权限基线

推荐每个项目单独工作区，例如：

```text
/data/bioclaw/groupA/project1
```

要求：

1. 使用非 root 账号运行 `bioclaw`
2. 工作区外不授予写权限
3. 工作区目录可读写，便于审计和恢复
4. 若计划使用 Docker sandbox，请由管理员预先安装并启动 Docker（`install.sh` 不会自动安装 Docker）

## 2. 新项目初始化（标准流程）

```bash
bioclaw init --workspace /data/bioclaw/groupA/project1
bioclaw wizard setup-project --workspace /data/bioclaw/groupA/project1 --project p1 --no-prompt
bioclaw doctor --workspace /data/bioclaw/groupA/project1 --strict
```

通过标准：`doctor --strict` 无 FAIL。

## 3. daemon 运维命令

启动与停止：

```bash
bioclaw daemon start --workspace /data/bioclaw/groupA/project1
bioclaw daemon stop --workspace /data/bioclaw/groupA/project1
```

队列巡检：

```bash
bioclaw daemon jobs --workspace /data/bioclaw/groupA/project1 --watch
bioclaw daemon jobs --workspace /data/bioclaw/groupA/project1 --status failed --sort-by created_at --order desc
```

任务控制：

```bash
bioclaw daemon cancel --workspace /data/bioclaw/groupA/project1 <job_id>
bioclaw daemon retry --workspace /data/bioclaw/groupA/project1 <job_id>
```

## 4. 安全与审计最小集

重点路径：

1. 审计日志：`<workspace>/.bioclaw/audit/audit.jsonl`
2. 运行元数据：`<workspace>/.bioclaw/runs/*.json`
3. 队列状态：`<workspace>/.bioclaw/daemon/jobs.json`

月度最小检查：

1. 失败任务是否异常升高
2. 是否出现大量被拒绝高风险命令
3. 队列是否长期堆积

## 5. 备份与恢复 SOP

最小备份集：

```text
<workspace>/.bioclaw/
<workspace>/memory/
<workspace>/MEMORY.md
<workspace>/reports/
```

建议策略：

1. 每日增量
2. 每周全量
3. 每月至少一次恢复演练

恢复后必跑：

```bash
bioclaw doctor --workspace <workspace> --strict
bioclaw daemon jobs --workspace <workspace> --status queued
```

## 6. 故障处理 SOP

场景 A：任务一直排队

1. 检查 daemon 是否在运行
2. 检查是否误设 `max_concurrency=0`
3. 执行 `bioclaw doctor --workspace <workspace> --strict`

场景 B：大量 `exit=127`

1. 先判定为工具缺失
2. 执行 `bioclaw wizard install-tools --workspace <workspace>`
3. 再跑 `bioclaw doctor --workspace <workspace> --strict`

场景 C：daemon 异常退出

1. 重启 daemon
2. 复核 queued/running 是否恢复
3. 导出报告给项目负责人

```bash
bioclaw wizard report --workspace <workspace> --output reports/admin-daily.md
```

## 7. 值班巡检命令（可直接复制）

```bash
bioclaw doctor --workspace /data/bioclaw/groupA/project1 --strict
bioclaw daemon jobs --workspace /data/bioclaw/groupA/project1 --status failed --sort-by created_at --order desc --limit 50
bioclaw wizard report --workspace /data/bioclaw/groupA/project1 --output reports/admin-daily.md
```
