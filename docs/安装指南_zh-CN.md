# BioClaw 安装指南（学生版）

本文目标：让你第一次安装后，终端直接输入 `bioclaw` 就能使用。

## 1. 安装前检查

在终端确认 Python 版本：

```bash
python3 --version
```

建议 `3.10+`。

## 2. 一键安装（推荐）

进入项目目录后执行：

```bash
cd <你的项目目录>/bioclaw-cli
./install.sh
```

安装脚本会：

1. 优先尝试 `pipx` 安装（推荐）
2. 若失败，自动回退到独立运行时安装
3. 自动处理 `~/.local/bin` 的 PATH 配置
4. 不会写入默认 `workspace/model/api` 用户配置
5. 不会自动安装 Docker、也不会自动安装 `fastqc/bwa/bcftools` 等系统/生信工具

## 3. 立即生效

如果是 `zsh`（macOS 默认）：

```bash
source ~/.zshrc
```

然后验证：

```bash
which bioclaw
bioclaw
```

## 4. 首次启动配置

进入配置中心：

```bash
bioclaw config setup
```

说明：安装阶段不会自动写入默认 workspace/model/api 配置，需在这里手动确认。

建议至少完成：

1. 设置默认 workspace
2. 设置模型
3. 设置 API base
4. 设置 API key

## 5. Docker 相关（可选）

默认策略是 host-guarded（`sandbox_enabled=false`），即不依赖 Docker 也可用。

如果你要启用 Docker 沙箱，可在 `bioclaw config` 中：

- 选 `1) Setup wizard` 按提示检测 Docker，并在你确认后尝试执行安装命令
- 或选 `7) Docker mode switch` 切换 `hybrid/docker/host`

推荐学生使用：

- `hybrid`（Docker可用时用Docker，不可用自动回退host）

服务器场景建议：由管理员预先安装并启动 Docker；不要依赖交互式向导在生产机自动安装。

## 6. 常见问题

### Q1：安装后 `bioclaw: command not found`

先执行：

```bash
source ~/.zshrc
which bioclaw
```

若仍失败，临时可用：

```bash
~/.local/bin/bioclaw
```

### Q2：启动提示 Missing config: `<workspace>/.bioclaw/config.json`

说明 workspace 还没初始化：

```bash
bioclaw init --workspace /path/to/your/workspace
```

再运行：

```bash
bioclaw config setup
bioclaw
```

### Q3：Docker 安装提示需要密码

那是系统管理员权限提示。输入你电脑登录密码即可。  
若不想现在装 Docker，可选择 host 策略继续使用。

### Q4：我之前机器上已有旧配置，想“干净重配”

可以先清空关键用户配置，再重新 `setup`：

```bash
bioclaw config workspace clear
bioclaw config unset model
bioclaw config unset api_base
bioclaw config unset api_key
bioclaw config unset api_key_env
bioclaw config setup
```
