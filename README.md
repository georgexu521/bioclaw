# BioClaw（学生快速开始）

## 1) 安装

```bash
cd <你的项目目录>/bioclaw-cli
./install.sh
```

如果提示 `bioclaw: command not found`，先执行：

```bash
source ~/.zshrc
```

## 2) 首次配置（手动确认）

```bash
bioclaw config setup
```

安装脚本只负责安装和 PATH，不会写入默认 `workspace/model/api` 用户配置。

## 3) 启动

```bash
bioclaw
```

如果你看到的 `bioclaw config` 菜单还是旧版（例如只有 `Set model`，没有 `Set provider + model`），请在项目根目录重新安装本地版本：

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
