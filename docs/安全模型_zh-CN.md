# BioClaw 安全模型说明（学生/老师版）

这份文档只回答一个核心问题：`AI 到底能不能误删系统或外盘文件？`

## 1. 执行路径（先看这张图）

```text
用户/AI 产生命令
   |
   v
策略层校验（chat policy + shell guard）
   |-- 高危且需确认 -> 等待用户确认
   |-- 明确禁止 -> 直接拒绝
   v
执行层
   |-- sandbox_enabled=true 且 Docker 可用 -> Docker sandbox 执行
   |-- 否则 -> host guarded 执行（仍受 guard 约束）
```

## 2. 三种结果

1. 在 Docker sandbox 里执行  
常见条件：`sandbox_enabled=true` 且 Docker 可用。  
特点：命令运行在容器内，默认隔离更强。

2. 在 host 上执行（但带 guard）  
常见条件：关闭了 sandbox，或 Docker 当前不可用且策略允许回退。  
特点：仍受高危命令校验、写入审批和 workspace 边界约束。

3. 被拒绝或要求确认  
常见条件：命令匹配高风险模式，或超出策略允许范围。  
特点：不会直接执行，先拒绝或等待确认。

## 3. 高风险命令策略（当前建议）

以下类型应视为高风险并优先拦截/确认：

1. 破坏性删除：`rm -rf ...`
2. 递归权限改写：`chmod -R ...`、`chown -R ...`
3. 对系统关键目录写操作：如 `/`、`/home`、`/Users` 等高价值路径
4. 跨 workspace 边界的写入/移动

## 4. 你可以怎么快速核对当前模式

1. 查看策略：

```bash
bioclaw chat-policy show --workspace <workspace> --effective
```

2. 一键健康检查（含 Docker 可用性等）：

```bash
bioclaw doctor --workspace <workspace> --strict
```

3. 查看审计日志（确认命令是否被拒绝/确认/执行）：

```bash
bioclaw logs --workspace <workspace> --tail 50
```

## 5. 给老师/管理员的最低建议

1. 教学机房默认 `host guarded`，并开启高危确认与写入审批
2. 个人电脑优先 `hybrid`（Docker 可用时走 sandbox，不可用时回退 host guarded）
3. 每周抽查一次审计日志，重点看拒绝和高危确认记录
