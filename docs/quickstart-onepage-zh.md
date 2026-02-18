# BioClaw 一页纸速查（新同学版）

目标：10 分钟内跑通最小流程。

## 0. 进入工作区

```bash
cd /path/to/my_ws
```

## 1. 初始化 + 体检

```bash
python3 bioclaw.py init
python3 bioclaw.py wizard setup-project --no-prompt
python3 bioclaw.py doctor
python3 bioclaw.py wizard install-tools --show-doctor
```

如果 `doctor` 有 `WARN/FAIL`，先按 `install-tools` 提示安装依赖。

## 2. 跑三步流程

## QC
```bash
python3 bioclaw.py wizard qc --run-now
```

## Align
```bash
python3 bioclaw.py wizard align --run-now
```

## Variant
```bash
python3 bioclaw.py wizard variant --run-now
```

## 3. 生成汇总报告

```bash
python3 bioclaw.py wizard report --output reports/final-report.md --print
```

## 4. 出错先看这里

```bash
python3 bioclaw.py doctor --strict
python3 bioclaw.py logs --tail 100
```

若使用 daemon：

```bash
python3 bioclaw.py daemon jobs --watch
python3 bioclaw.py daemon job <job_id> --tail 100
```

## 5. 常见报错

1. `command not found`  
: 工具没装好，先 `wizard install-tools` 再 `doctor --strict`。

2. 任务一直排队  
: 检查 daemon 是否启动、`max_concurrency` 是否为 0。

3. 找不到结果文件  
: 确认输入/输出路径都在 `workspace` 内。

## 6. 推荐习惯

1. 每个课题一个工作区。  
2. 先小样本跑通，再批量跑。  
3. 每个阶段结束都导出一份 `wizard report`。  
