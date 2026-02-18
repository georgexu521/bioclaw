# BioClaw 中文入门手册（研究生版）

这份文档给第一次接触 `bioclaw` 的同学使用。目标是：

1. 看完就知道从哪里开始
2. 能独立跑通 `qc -> align -> variant -> report`
3. 出错时知道先查什么

---

## 一、先知道 BioClaw 做什么

`bioclaw` 是一个运行在 Linux 服务器上的生信流程助手。它帮你做三件事：

1. 规范项目目录（避免文件乱放）
2. 记录执行过程（方便追溯和复现）
3. 提供向导命令（不熟命令行也能用）

---

## 二、两个关键词

1. `workspace`（工作区）
: 你的项目根目录，数据、结果、日志都在这里。

2. `wizard`（向导）
: 一步步提问或接受参数，自动拼出正确命令并执行。

---

## 三、5 分钟上手

假设你的工作区是 `/path/to/my_ws`：

```bash
cd /path/to/my_ws
python3 bioclaw.py init
python3 bioclaw.py wizard setup-project --no-prompt
python3 bioclaw.py doctor
python3 bioclaw.py wizard install-tools --show-doctor
```

你会得到：

- 初始化配置完成
- 标准目录创建完成
- 环境体检结果
- 缺失工具安装建议

---

## 四、推荐目录结构

运行 `wizard setup-project` 后，建议结构如下：

```text
workspace/
  data/
    raw/         # 原始测序数据
    processed/   # 中间处理数据
  refs/          # 参考基因组和索引
  results/
    qc/
    align/
    variant/
  reports/       # 汇总报告
  logs/          # 额外日志
  PROJECT_README.md
  .bioclaw/      # 系统元数据（不要手改）
```

---

## 五、标准流程（建议按顺序）

## 1）QC

交互方式：

```bash
python3 bioclaw.py wizard qc
```

非交互方式：

```bash
python3 bioclaw.py wizard qc \
  --workspace /path/to/my_ws \
  --input data/raw/sample_R1.fastq.gz \
  --output-dir results/qc \
  --run-now --no-prompt
```

## 2）比对

```bash
python3 bioclaw.py wizard align
```

非交互示例：

```bash
python3 bioclaw.py wizard align \
  --workspace /path/to/my_ws \
  --reference refs/grch38.fa \
  --input-r1 data/raw/sample_R1.fastq.gz \
  --input-r2 data/raw/sample_R2.fastq.gz \
  --output-sam results/align/sample.sam \
  --run-now --no-prompt
```

## 3）变异检测

```bash
python3 bioclaw.py wizard variant
```

非交互示例：

```bash
python3 bioclaw.py wizard variant \
  --workspace /path/to/my_ws \
  --reference refs/grch38.fa \
  --input-bam results/align/sample.bam \
  --output-vcf results/variant/sample.vcf.gz \
  --run-now --no-prompt
```

## 4）报告

```bash
python3 bioclaw.py wizard report \
  --workspace /path/to/my_ws \
  --output reports/final-report.md \
  --print
```

---

## 六、常用命令速查

```bash
python3 bioclaw.py doctor --workspace /path/to/my_ws
python3 bioclaw.py wizard install-tools --workspace /path/to/my_ws
python3 bioclaw.py logs --workspace /path/to/my_ws --tail 100
python3 bioclaw.py status --workspace /path/to/my_ws --tail 20
```

如果你在用队列（daemon）：

```bash
python3 bioclaw.py daemon start --workspace /path/to/my_ws
python3 bioclaw.py daemon submit --workspace /path/to/my_ws "echo hello"
python3 bioclaw.py daemon jobs --workspace /path/to/my_ws --watch
python3 bioclaw.py daemon stop --workspace /path/to/my_ws
```

---

## 七、常见问题

### 1）报错 `command not found`

说明工具没装好。先执行：

```bash
python3 bioclaw.py wizard install-tools --workspace /path/to/my_ws
```

安装后再复检：

```bash
python3 bioclaw.py doctor --workspace /path/to/my_ws --strict
```

### 2）任务失败了怎么看

```bash
python3 bioclaw.py logs --workspace /path/to/my_ws --tail 100
```

如果是 daemon 任务：

```bash
python3 bioclaw.py daemon jobs --workspace /path/to/my_ws
python3 bioclaw.py daemon job --workspace /path/to/my_ws <job_id> --tail 100
```

### 3）怕误删数据怎么办

1. 每个课题独立 `workspace`
2. 原始数据只放 `data/raw`
3. 不手动修改 `.bioclaw/` 内文件

---

## 八、给研究生的实践建议

1. 先小样本跑通，再跑全量。
2. 每次记录参考版本和关键参数。
3. 每次阶段完成后导出报告（`wizard report`）。
4. 任务异常优先看 `doctor + logs`。

---

## 九、一条完整可复制流程

```bash
cd /path/to/my_ws
python3 bioclaw.py init
python3 bioclaw.py wizard setup-project --project demo --no-prompt
python3 bioclaw.py doctor
python3 bioclaw.py wizard install-tools --show-doctor
python3 bioclaw.py wizard qc --input data/raw/sample_R1.fastq.gz --output-dir results/qc --run-now --no-prompt
python3 bioclaw.py wizard align --reference refs/grch38.fa --input-r1 data/raw/sample_R1.fastq.gz --input-r2 data/raw/sample_R2.fastq.gz --output-sam results/align/sample.sam --run-now --no-prompt
python3 bioclaw.py wizard variant --reference refs/grch38.fa --input-bam results/align/sample.bam --output-vcf results/variant/sample.vcf.gz --run-now --no-prompt
python3 bioclaw.py wizard report --output reports/final-report.md --print
```

