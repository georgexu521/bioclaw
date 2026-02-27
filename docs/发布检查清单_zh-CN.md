# BioClaw 发布检查清单（简版）

适用场景：准备给学生或组内同学发一个可安装版本前。

## 1. 代码与测试

```bash
pytest -q
ruff check .
mypy
```

要求：

1. 测试全通过
2. 静态检查通过（`ruff` / `mypy`）
3. 存在 `LICENSE` 文件并与开源协议一致
4. 无明显本地临时改动（`git status` 可解释）

## 2. 文档一致性

检查以下文件命令是否一致使用 `bioclaw ...`：

1. `README.md`
2. `docs/安装指南_zh-CN.md`
3. `docs/操作手册_zh-CN.md`
4. `docs/admin-guide-zh.md`

## 3. 安装可用性

在新终端里验证：

```bash
./install.sh
bioclaw --help
bioclaw config setup --no-prompt --workspace <workspace> --init-if-missing --model gpt-4.1 --api-base https://api.openai.com/v1 --api-key-env OPENAI_API_KEY
```

要求：

1. `bioclaw` 可直接调用
2. 安装阶段不会自动写入默认 workspace/model/api 配置
3. `config setup` 可正常完成初始化

## 4. 工作区边界回归

在 chat 中做两类验证：

1. workspace 内写入命令：应成功
2. workspace 外绝对路径命令：应被拒绝

可先执行：

```bash
bioclaw doctor --workspace <workspace> --repair
```

要求：

1. 不应出现 `workspace_root_match` 失败
2. heartbeat 配置应为有效正整数间隔（`interval_sec > 0`）

## 5. Conda 路径策略

确认环境默认落到：

`software/miniconda3/envs`

不应再引导学生优先使用 `.bioclaw/conda/envs`。

## 6. 版本发布动作（建议）

1. 更新 `pyproject.toml` 版本号
2. 打 tag（例如 `0.1.x`）
3. 在发布说明里写清：
   - 主要改动
   - 已知限制
   - 升级注意事项
