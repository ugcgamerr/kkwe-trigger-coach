# KKWE 触发编写助手

版本 2026.12.08.2（候选版）

加载 Skill 后，直接描述要实现的效果，例如“英雄进入营地加 100 金币，普通单位不给奖励”。可以先问写法，也可以打开地图，明确说“请写进这张测试图”。

## 安装与开始

[下载 2026.12.08.2 候选版安装包](https://github.com/ugcgamerr/kkwe-trigger-coach/releases/download/public-2026.12.08.2/kkwe-trigger-coach-lite.zip) · [版本说明](https://github.com/ugcgamerr/kkwe-trigger-coach/releases/tag/public-2026.12.08.2)

1. 解压本 ZIP，将整个 `kkwe-trigger-coach-lite` 文件夹导入支持本地 Skill 的 AI 客户端，刷新技能列表或新开会话。
2. 问普通写法可以直接开始。自动查资料需要客户端能运行本地 Python 3.8 或更高版本。安装包附带基础模板和压缩资料库，首次查资料可离线完成。
3. 查当前地图或写入时，打开目标地图，让 AI 检查连接。Windows 可在解压目录运行 `.\检查环境.ps1`；使用已有 Python 环境的客户端也可直接运行 `python -X utf8 scripts/doctor.py`。

## 可以直接问

- “英雄进区怎么加金币？给我完整触发树。”
- “击杀敌方单位时，怎样把奖励发给击杀者？”
- “指定技能对敌人生效时，怎么额外造成一次伤害？”

## 当前地图连接

工具会核对正在运行的 KKWE 编辑器监听端口，并向官方 MCP 读取当前地图名。发现多个实例时，按地图名和连接地址选择。未连接时，请先确认地图已在 KKWE 打开，再查看对应安装目录 `logs/kkwe.log` 的 `MCP server port`。使用客户端原生 MCP 配置时，把该端口填入 `http://127.0.0.1:端口/mcp`；安装随附的 `kkwe/SKILL.md` 含配置示例。未出现端口记录时请检查该版本的官方 MCP 插件是否加载。通用写法仍可离线查阅。

## 资料和更新

如果 Windows 提示无法运行 PowerShell 脚本，可在客户端已有的 Python 环境直接执行 `python -X utf8 scripts/doctor.py --editor-url http://127.0.0.1:实际端口/mcp`，把“实际端口”替换为日志中的数字。这个入口直接核对地图；只问写法时也可以使用 `scripts/ask.py --offline 关键词`。

随包目录包含 2.0.17.2634 的 181 条变更定义、三个基础模板和既有历史资料。普通查询优先使用本机资料。主动更新资料时可让 AI 运行 `scripts/ask.py --update-library`，更新失败会提示并保留可用缓存。替换 Skill 前请备份自行修改的内容。卸载时移除客户端中的 Skill，缓存位于 `%LOCALAPPDATA%/kkwe-trigger-coach`，可按需清理。

连接当前地图和运行脚本需要客户端具备本地工具权限。未公开地图相关的对话与工具结果按所用客户端的数据处理规则处理。社群公开地图和材料仅供学习，使用范围见 [NOTICE.md](NOTICE.md)。
