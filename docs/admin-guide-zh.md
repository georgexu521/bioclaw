# BioClaw 中文管理员手册（实验室部署与运维）

这份文档面向：实验室管理员、老师、平台运维同学。目标是让 `bioclaw` 在共享服务器上做到：

1. 安全可控
2. 稳定可用
3. 结果可追溯

---

## 一、部署原则

1. 最小权限运行（不要 root）
2. 项目隔离（每个项目独立工作区）
3. 可审计（日志和元数据可追溯）
4. 可恢复（备份可用）

---

## 二、推荐部署拓扑

## 1）账户与目录

建议按课题组或项目分配运行用户：

- 运行用户：`bioclaw_groupA`
- 工作区根：`/data/bioclaw/groupA/...`

示例结构：

```text
/data/bioclaw/
  groupA/
    project1/
    project2/
  groupB/
    project3/
```

建议：

- 组内成员只操作自己的工作区
- 工作区外不给写权限

## 2）初始化模板

```bash
python3 bioclaw.py init --workspace /data/bioclaw/groupA/project1
python3 bioclaw.py wizard setup-project --workspace /data/bioclaw/groupA/project1 --project p1 --no-prompt
python3 bioclaw.py doctor --workspace /data/bioclaw/groupA/project1 --strict
```

---

## 三、daemon 运维建议

## 1）启动/停止

```bash
python3 bioclaw.py daemon start --workspace /data/bioclaw/groupA/project1
python3 bioclaw.py daemon stop --workspace /data/bioclaw/groupA/project1
```

## 2）队列巡检

```bash
python3 bioclaw.py daemon jobs --workspace /data/bioclaw/groupA/project1 --watch
python3 bioclaw.py daemon jobs --workspace /data/bioclaw/groupA/project1 --status failed --sort-by created_at --order desc
```

## 3）任务控制

```bash
python3 bioclaw.py daemon cancel --workspace /data/bioclaw/groupA/project1 <job_id>
python3 bioclaw.py daemon retry --workspace /data/bioclaw/groupA/project1 <job_id>
```

## 4）优先级与并发

- `--priority` 数值越小越优先
- `max_concurrency` 取决于 CPU/IO 和工具特性
- `max_concurrency=0` 可用于“只排队不执行”的维护窗口

---

## 四、安全要点（管理员必须关注）

当前版本已有：

1. daemon token 鉴权
2. endpoint 文件权限收紧（600）
3. 危险命令模式拦截（deny pattern）
4. 审计日志 hash 链

管理员还应补充：

1. OS 层隔离（容器/namespace/chroot）
2. 网络收敛（仅管理平面可访问）
3. 账号最小化授权
4. 定期审计 `execution_policy`

---

## 五、备份与恢复

最少备份：

```text
<workspace>/.bioclaw/
<workspace>/memory/
<workspace>/MEMORY.md
<workspace>/reports/
```

建议策略：

1. 每日增量 + 每周全量
2. 每月做恢复演练
3. 关键项目加异地备份

恢复后先做：

```bash
python3 bioclaw.py doctor --workspace <workspace> --strict
python3 bioclaw.py daemon jobs --workspace <workspace> --status queued
```

---

## 六、审计与合规

关键审计文件：

- `audit`: `<workspace>/.bioclaw/audit/audit.jsonl`
- `run metadata`: `<workspace>/.bioclaw/runs/*.json`
- `daemon state`: `<workspace>/.bioclaw/daemon/jobs.json`

月度建议检查：

1. 失败任务占比是否异常
2. 是否存在重复危险命令模式
3. 是否长期堆积 queued 任务
4. 是否出现非预期资源占用

---

## 七、常见故障 SOP

## 场景 A：任务一直排队

1. 检查 daemon 是否启动
2. 检查 `max_concurrency` 是否为 0
3. 检查工具是否缺失（`doctor --strict`）

## 场景 B：大量 `exit=127`

1. 大概率工具缺失
2. 执行 `wizard install-tools`
3. 再执行 `doctor --strict` 复检

## 场景 C：daemon 异常退出

1. 重启 daemon
2. 检查 queued/running 任务是否自动恢复
3. 导出 `wizard report` 给项目负责人

---

## 八、管理员日常巡检命令

```bash
python3 bioclaw.py doctor --workspace /data/bioclaw/groupA/project1 --strict
python3 bioclaw.py daemon jobs --workspace /data/bioclaw/groupA/project1 --status failed --sort-by created_at --order desc --limit 50
python3 bioclaw.py wizard report --workspace /data/bioclaw/groupA/project1 --output reports/admin-daily.md
```

---

## 九、上线检查清单（建议）

1. 非 root 运行
2. 工作区权限边界明确
3. `doctor --strict` 通过
4. 备份策略已启用
5. 恢复演练已做
6. 审计日志可导出
7. 团队已分发学生版文档

