# BioClaw 学生 SOP（安装后怎么用）

安装请先看：`安装指南_zh-CN.md`

## 1. 每次开终端后的最短流程

```bash
bioclaw
```

如果第一次使用或换了电脑，先做：

```bash
bioclaw config
```

最少要配好 4 项：

1. `workspace`
2. `model`
3. `api_base`
4. `api_key`

环境建议：默认复用 `bioinfo`，不要为每个项目新建环境；若 `bioinfo` 尚未创建，系统会自动回退到 `base`。只有遇到版本冲突或需要严格复现时再建新环境。
执行模式建议：默认是 host-guarded（`sandbox_enabled=false`）；只有在 Docker 已安装且可用时，再切到 `hybrid` 或 `docker`。

## 2. 聊天里怎么提任务（稳定模板）

一次只说一个任务，直接用这种句式：

1. `请在 workspace 内创建 analysis 目录，并生成 README.md`
2. `请在 software 目录安装 fastqc，完成后告诉我版本和路径`
3. `请检查 results 目录最新文件，并给我 5 行总结`

## 3. 如何判断任务是否成功

看终端里的这两项：

1. `[tool:done] status=success`
2. `exit=0`

如果没有这两项，就不要继续下一步，先让 AI 解释错误。

## 4. 常用命令（只保留高频）

```bash
bioclaw
bioclaw config
bioclaw config show
bioclaw doctor
bioclaw doctor --repair
```

## 5. 报告文件在哪里

当前只使用一个主报告文件：

`reports/今日工作报告_YYYY-MM-DD.md`

聊天模式下，AI 每轮会自动把本轮摘要追加到这个文件（不再询问“是否生成报告”）。
如果你执行 `bioclaw wizard report`，会按运行元数据重建该报告内容。

如果你希望生成后立刻打开报告（桌面环境）：

```bash
bioclaw wizard report --open
```

## 6. 常见报错与处理

### 6.1 `command not found: bioclaw`

```bash
source ~/.zshrc
which bioclaw
```

若仍失败，临时用：

```bash
~/.local/bin/bioclaw
```

### 6.2 API 报错（400/401）

```bash
bioclaw config show
bioclaw config
```

重点检查 `model`、`api_base`、`api_key`。

### 6.3 命令跑到了系统环境而不是 workspace

先确认工作区：

```bash
bioclaw config show --effective-workspace
```

然后在对话里明确说：

`请只在当前 workspace 的 software 目录操作，不要使用系统路径。`

不要直接写 `conda activate bioinfo`（可能命中系统 anaconda）。建议用绝对路径激活：

```bash
source "<workspace>/software/miniconda3/bin/activate" "<workspace>/software/miniconda3/envs/bioinfo"
```

### 6.4 对话看起来卡住

先等 20-40 秒；仍无响应就输入：

`继续`

再不动就 `Ctrl+C` 结束本轮，重新发更明确的单条任务。

## 7. 助教执行建议

1. 开课前统一 workspace 路径规范
2. 要求学生第一次先跑 `bioclaw doctor`
3. 要求学生按“单任务单指令”提问
