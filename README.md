# BioClaw（学生快速开始）

打开终端后，只做这三步：

```bash
cd <你的项目目录>/bioclaw-cli
./install.sh
bioclaw
```

如果 `bioclaw` 提示找不到命令，执行：

```bash
source ~/.zshrc
bioclaw
```

首次使用时，直接运行 `bioclaw` 会自动进入一键 `config setup` 引导。
安装脚本会默认在项目目录创建并设置 `workspace/` 作为默认工作区。

如果你看到的 `bioclaw config` 菜单还是旧版（例如只有 `Set model`，没有 `Set provider + model`），在项目根目录重新安装一次本地版本：

```bash
cd <your-path>/bioclaw-cli
./install.sh
bioclaw config
```

## 文档入口

- 安装指南：`docs/安装指南_zh-CN.md`
- 操作手册：`docs/操作手册_zh-CN.md`
- 管理员手册：`docs/admin-guide-zh.md`
- 安全模型说明：`docs/安全模型_zh-CN.md`
- 文档索引：`docs/README.md`
