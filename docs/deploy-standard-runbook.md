# 基础 Hub 与桌面版发布手册

更新日期：2026-11-20。

本分支为 `codex/hub-no-credits-mobile`，工作区为 `/Users/clearlovesym/vscode_project/QwenPaw-hub-standard`。业务源码基于 `68f14711`，保留新小蝶品牌、企业 Hub、原有 Token 额度与用量，以及 project-hub 插件。分支未包含后续的积分策略、会话积分和手机连接改造。完整功能版本保留在 `byoc-hub` 与 `codex/hub-credits`。

## 完整 App 构建

在本分支工作区执行：

```bash
scripts/pack-tauri/pack-macos.sh
```

首次从另一功能分支切换时，Python 源码不同，必须完整重建后端。产物为 `dist/tauri-macos/新小蝶.app` 和 `dist/Xinxiaodie-Tauri-2.3.0b3-macOS.zip`。项目默认使用 full 变体。

安装前正常退出 App，确认没有其他客户端，再通过本地 runtime 控制接口正常停止共享后端、等待进程锁释放。先将新包暂存并检查签名、图标和版本，再备份 `/Applications/新小蝶.app`、替换并冷启动。用户工作区和 Hub 连接位于 App 包外。

## Hub 发布

现有地址为 `https://hub.xzkingdee.com`，模型网关为 `https://m.xzkingdee.com`。SSH 使用 `root@222.187.27.170:2522`。正式数据库为 `/root/.qwenpaw/hub/control.db`，服务为 `qwenpaw-hub.service`。

完整发布使用本分支构建的 Python wheel 与 `console/dist`，将同一版本暂存为独立 release。在正式数据库的备份副本上检查初始化幂等性、账号与账本保留、原有 Token 预算读写以及接口兼容。正式切换前确认没有在途模型请求，备份数据库与服务 drop-in，再修改服务的 `PYTHONPATH` 和 `QWENPAW_CONSOLE_STATIC_DIR`，重启并核验公开认证、模型目录、Token 用量与网页指纹。

历史数据库保留原字段、历史记录和用户设置；未使用的扩展数据继续留存。不要删除已有账单或用旧快照覆盖后续新增账单。

仅更新网页且运行的后端已经与本分支匹配时，可执行：

```bash
scripts/deploy-hub-console.sh --reuse-dist
```

该脚本只负责网页资源。服务端 Python 版本变化时，必须执行完整 release 切换。

## 回退

保留上一 Hub release 和旧服务配置。回退时先确认无在途请求、正常停止服务，再恢复上一版代码和静态资源配置。数据库继续使用现有正式文件；如需要数据恢复，应先核对切换后新增账单。

桌面回退同样先正常停止 App 和共享后端，再恢复 App 包备份。最终发布路径、指纹和验收结果在完成后补充到本文档。
