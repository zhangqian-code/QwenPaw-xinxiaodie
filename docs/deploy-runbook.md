# 新小蝶 部署手册（桌面 App + Hub 网页端）

> 积分功能开发工作区：`/Users/clearlovesym/vscode_project/QwenPaw-hub-credits`，分支 `codex/hub-credits`。在该目录执行下述发布命令。
> 更新日期：2026-11-19。功能验收与构建记录见 [会话用量方案](qwenpaw-conversation-usage-plan.md)。

---

## 一图流

```
改完代码
   │
   ├─ 只改了前端/桌面壳 ──► 命令 A（约 13 分钟，自动安装并重启 App）
   │                         └─ 产物 console/dist 顺带就是 Hub 网页端资源
   ├─ 还要发 Hub 网页端 ──► 命令 A 完成后接命令 B --reuse-dist（约 2 分钟）
   └─ 只发 Hub 网页端 ────► 命令 B（自带构建，约 5 分钟）
```

## 命令 A：桌面 App 打包 + 安装 + 重启

```bash
scripts/pack-tauri/pack-macos.sh --skip-backend --install
```

- 前提：**Python 后端源码自上次打包以来没改**（`--skip-backend` 复用已构建的后端）。
  改了 Python 代码就去掉该参数（约 30–37 分钟）。
- 自动完成：前端构建 → 品牌覆盖 → 预压缩 → Tauri 打包 → 签名 → 关闭运行中的 App → 安装到 /Applications → 重启。
- 产物：`dist/tauri-macos/新小蝶.app` + `dist/Xinxiaodie-Tauri-*.zip`。

## 命令 B：Hub 网页端部署

```bash
# 常规（自己构建 + 部署，约 5 分钟）
scripts/deploy-hub-console.sh

# 快路径（命令 A 刚跑完，直接复用它产出的 console/dist，约 2 分钟）
scripts/deploy-hub-console.sh --reuse-dist
```

自动完成：构建 → 品牌覆盖（含 cache-bust）→ **预压缩（顺序在品牌之后，不可颠倒）** →
上传 → 服务器备份旧版并切换 → 等待就绪（最多 45 秒，失败自动回滚）→ 公网验证（/login、
/hub/admin、index.html 哈希与本地一致）。只保留最近 3 个服务器备份。

服务器参数可用环境变量覆盖：`HUB_SSH_HOST`、`HUB_SSH_PORT`、`HUB_CONSOLE_DIR`、
`HUB_SERVICE`、`HUB_PUBLIC_URL`、`HUB_KEEP_BACKUPS`。

省略 `HUB_CONSOLE_DIR` 时，脚本读取 systemd 的 `QWENPAW_CONSOLE_STATIC_DIR`，定位当前发布目录。服务未配置该变量时沿用原安装目录。目前会话积分功能的实际网页目录为 `/root/.qwenpaw/releases/conversation-usage-38f3372056b3/web`，Python 代码位于同级 `python/qwenpaw`。正式数据库为 `/root/.qwenpaw/hub/control.db`。发布前应再次核对实际服务配置；客户端本地采集修复还需要更新 App，单独部署网页不会替换 App 内的 Python 后端。

## 手动回滚（网页端）

```bash
ssh -p 2522 root@222.187.27.170
ls /root/.qwenpaw/releases/conversation-usage-38f3372056b3/web.backup-*  # 选一个已存在的网页备份
systemctl stop qwenpaw-hub
mv .../web{,.broken} && mv <选中的backup> .../web
systemctl start qwenpaw-hub
```

## 注意事项（踩过的坑）

1. **顺序铁律**：`apply_brand.sh` 必须在 `precompress-assets.mjs` 之前，否则 .br/.gz
   压缩包里是替换前的文案，浏览器（带 Accept-Encoding）会看到旧文案（11-12 事故根因）。
2. **不要并行构建**：命令 A 和命令 B 都写 `console/dist`，且 CPU 争抢会让 vite 构建
   从 1.5 分钟拖到 35 分钟。先 A 后 B（--reuse-dist）是最快组合。
3. **品牌替换规则改过**要同步调高 `apply_brand.sh` 里的 `BRAND_ASSET_VERSION`，
   否则旧缓存用户看不到更新。
4. 服务器就绪检查必须等（脚本已内置 45 秒等待），服务实际约 6–7 秒后才 200。
5. 短时间内反复 SSH/scp 可能触发服务端限流，报 `Connection reset by peer`：等 2–3 分钟
   重跑即可，不是凭证或防火墙问题。
6. **Hub 管理的本地运行时由 Hub 自己停止**：systemd 使用 `KillMode=mixed`，先向
   Hub 主进程发送 SIGTERM，让它关闭运行时并保存状态，超时后仍由 systemd 清理整个
   控制组。默认 `control-group` 会同时终止运行时，可能留下 `failed / code -15`，
   而失败运行时需要显式重启。参见 [systemd 官方说明](https://www.freedesktop.org/software/systemd/man/latest/systemd.kill.html#KillMode=)。

## 2026-11-19：网页提示后端启动失败的处理

本次 Hub 主服务及 `/api/auth/status` 正常，但管理员个人运行时的健康接口返回
`status=degraded`、`runtime_state=failed`、`Runtime process exited with code -15.`。
失败记录时间为 11 月 18 日 17:28:52（北京时间），与 systemd 服务重启吻合。
通过现有 `POST /api/hub/me/runtime/restart` 恢复运行时后，健康状态恢复为 `ok / running`。

服务器已新增 `/etc/systemd/system/qwenpaw-hub.service.d/96-runtime-shutdown.conf`：

```ini
[Service]
# Let Hub shut down its supervised runtimes before systemd kills leftovers.
KillMode=mixed
```

已执行 `systemd-analyze verify qwenpaw-hub.service`、`systemctl daemon-reload`，并完成
一次真实 `systemctl restart qwenpaw-hub` 回归：停止后记录为 `stopped` 且错误为空，
下一次健康检查自动启动个人运行时，最终为 `running`，代理后的 `/api/agents` 和
`/api/settings/language` 均返回 200。此问题涉及 systemd 与真实子进程的退出顺序，
回归在运行环境执行。

随后用户登录，浏览器实测 `/settings/enterprise-hub` 正常加载，Default 智能体显示
“运行中”，原“后端服务启动失败”提示已消失；该页的“企业 Hub 连接仅在桌面客户端中
可用”为正常功能说明，Hub 管理入口为 `/hub/admin`。

变更前的服务生命周期配置与运行时状态保存在服务器
`/root/.qwenpaw/releases/credits-p1-17478f500cc2/startup-fix-20261119-085156/`。
需要撤销此配置时，删除上述 `96-runtime-shutdown.conf`，再执行
`systemctl daemon-reload`；无需恢复数据库。

## 省 AI token 的用法

- 两条命令都在**你自己的终端**跑：日志、验证、回滚信息脚本自己会打印，全程 0 token。
- 只在脚本**报错**时再找 AI，直接贴脚本的错误输出即可。
- 本文档即交接文档，无需重复解释流程。
