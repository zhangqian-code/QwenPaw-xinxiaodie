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

桌面回退同样先正常停止 App 和共享后端，再恢复 App 包备份。本次实际发布结果见下一节。


## 2026-11-20 发布与验收记录

完整版本已推送到 `origin/byoc-hub` 与 `origin/codex/hub-credits`，两者为 `949f194e`。基础分支 `codex/hub-no-credits-mobile` 从 `68f14711` 创建，打包源码提交为 `ebc6261dc78681f5d64471525cbfb2971c52ed85`。业务源码与该基线一致，仅另行带入独立打包修复、部署工具和测试桩修正；后续此记录的提交只更新文档。

| 项目 | 当前位置 |
| --- | --- |
| 本地工作区 | `/Users/clearlovesym/vscode_project/QwenPaw-hub-standard` |
| Hub Python | `/root/.qwenpaw/releases/hub-standard-ebc6261dc786/python/qwenpaw` |
| Hub 网页 | `/root/.qwenpaw/releases/hub-standard-ebc6261dc786/web` |
| 正式数据库 | `/root/.qwenpaw/hub/control.db` |
| 服务覆盖配置 | `/etc/systemd/system/qwenpaw-hub.service.d/97-standard-release.conf` |
| 安装的 App | `/Applications/新小蝶.app` |
| 基础版安装包 | `/Users/clearlovesym/vscode_project/QwenPaw-hub-standard/dist/Xinxiaodie-Tauri-2.3.0b3-macOS-no-credits-mobile.zip` |

App 为 full 完整包，约 3.6 GB，ZIP 约 1.2 GB。版本为 `2.3.0-beta.3+byoc.1`，本次用构建提交与二进制指纹区分分支。构建日志为 `/private/tmp/package-macos-20261120-090551.log`。

验证结果：

- 后端相关基线测试 577 passed、3 skipped；前端 12 个文件、311 passed。旧 Token 用量测试中的翻译函数模拟现保持引用稳定，业务组件未改动。
- TypeScript 生产与桌面构建、Rust release 构建均通过。1,116 个打包 Python 文件与源码逐个核验，冻结模块清单未包含新增积分、会话积分和手机连接模块。
- App 通过 deep/strict 签名校验，图标与源码一致。旧包中存在、基础版中不存在 `hub_conversation_usage`、`hub_register_mobile_entry` 与 `hub_unregister_mobile_entry` 三个原生命令。
- 候选数据库副本的重复初始化保持 16 张表及 144 笔历史请求不变，Token 预算写入和真实监听器请求通过。策略读取、校验和保存也通过。
- 正式切换保留 6 个账号、144 笔已有请求、Token 额度、模型连接、授权与策略。实际配置中没有持久化的倍率扩展字段，因此本次配置投影为空，未转换额度或删除账本字段。
- 公网 `/login`、`/hub/admin`、认证状态、成员模型目录及模型网关目录正常；用量返回 Token。14 个入口和 Hub 页面相关静态资源均返回 200，内容指纹与构建产物一致。旧会话积分与手机连接入口返回 404。
- 安装版“设置 → 企业 Hub”实际显示 Token 额度 30,000,000，设置菜单没有手机连接。真实新会话正常回复“你好，世界。”，没有积分摘要。
- 该会话的主回复与自动命名共两笔请求，分别 13,703 与 290 Token，合计 13,993，与 Hub 增量相符。新账单沿用 Token 字段，积分和会话归属扩展列留空。原有聊天、工作区和账号连接保留。

网页 index.html SHA-256：`86e01fe0f2f3ce82877a4db081ab5cd23dbc3134e8b98b8d7640c77da4d393fd`，本机与公网一致。

已安装后端 SHA-256：`11f5b4cb247b0d3e49b73ece198dd6b5705a15484c11d49d27ea08cf27e4294c`。

桌面二进制 SHA-256：`82dc2ad03ec60b904ac53a3b90639c908ba84a9f7d8e25773b9896b4947e0c49`。

ZIP SHA-256：`f1daf2ac931d25324ff618b1fb62c79d2b4264f5b02cdda07e4039d7a0e841e5`。


本次回退资料：

- 旧 App：`/private/tmp/qwenpaw-standard-release-ng8f6amr/previous-install-app-standard-ebc6261dc786/新小蝶.app`。
- 上一 Hub：`/root/.qwenpaw/releases/conversation-usage-38f3372056b3`。
- 切换前数据库与服务配置备份：`/root/.qwenpaw/releases/hub-standard-ebc6261dc786/pre-cutover`。
- 本次停用配置归档 `pre-cutover/retired-settings.json` 为空，未调整倍率字段。回到上一 Hub 时可在无在途请求后停止服务，移除 `97-standard-release.conf`，执行 `systemctl daemon-reload` 并启动服务，由原有覆盖配置选择上一代码目录。保留当前正式数据库，以免丢失本次发布后的新请求。

实体手机功能在此分支没有入口；本次未构建 Windows 包。完整功能分支及其原有安装产物仍保留。
