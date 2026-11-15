# 项目总控台（Project Hub）

一个可独立安装到 QwenPaw / 新小蝶的 PawApp。它把项目、进展、待跟进、截止日期和风险集中在一个本地优先的工作台中，并允许用户用自然语言生成**可预览、需确认、可撤销**的变更计划。

## 功能

- 七个工作视图：概览、模块看板、状态看板、列表、日历、时间线、待跟进。
- 项目、进展记录和待跟进事项的增删改查。
- 逾期、阻塞、紧急、进度落后、临近、未排期等风险信号。
- 确定性的本地问答，以及周报、状态汇报、风险清单、会议纪要骨架。
- AI 填充：模型只生成变更计划；本地代码负责校验、预览、确认和事务提交。
- revision 冲突检测，避免另一个窗口的修改被静默覆盖。
- 持久化撤销：只有没有后续写入时才允许安全撤销。
- Markdown 导出和两个只读 Agent 工具。

## 数据库

本插件已经集成 SQLite，使用 Python 标准库，不需要安装数据库服务或额外 Python 包。

默认数据库位置：

```text
<QWENPAW_WORKING_DIR>/plugin-data/project-hub/project-hub.sqlite3
```

未配置工作目录时通常位于：

```text
~/.qwenpaw/plugin-data/project-hub/project-hub.sqlite3
```

可以通过环境变量指定其他 SQLite 文件：

```bash
PROJECT_HUB_DATABASE_PATH=/absolute/path/project-hub.sqlite3
```

数据库启用了：

- WAL 日志模式；
- 外键和级联删除；
- 10 秒 busy timeout；
- schema version 与启动迁移；
- revision CAS；
- operation log 与安全撤销。

当前版本以本地单机/单个 QwenPaw 服务进程为目标。若需要团队跨设备共享，可在 `backend/store.py` 的 Repository 边界增加 PostgreSQL/MySQL 实现；不要让多个独立进程直接共享同一个网络盘 SQLite 文件。

## 安装给自己或他人使用

要求 QwenPaw `>= 2.2.0`。

### 安装发布 ZIP

获得 `project-hub-0.1.0.zip` 后运行：

```bash
qwenpaw plugin install /absolute/path/project-hub-0.1.0.zip
```

如果 QwenPaw 正在运行，插件会通过现有安装接口热加载；否则会在下次启动时加载。随后进入应用中心，打开“项目总控台”。

### 从源码目录安装

在 QwenPaw 源码仓库中运行：

```bash
qwenpaw plugin install ./plugins/apps/project-hub
```

### 构建可分发 ZIP

在 QwenPaw 仓库根目录运行：

```bash
python scripts/pack/generate_plugin_metadata.py \
  --only project-hub \
  --dist dist/plugins
```

产物位置：

```text
dist/plugins/apps/project-hub/project-hub-0.1.0.zip
```

ZIP 中只有一个 `project-hub/` 插件目录，该目录根部包含 `plugin.json`；QwenPaw
安装器会自动识别这层目录。接收方无需本仓库源码、Node.js 或 npm 依赖。

## 验证

```bash
# 后端领域、数据库和 API
pytest -q plugins/apps/project-hub/tests \
  --ignore=plugins/apps/project-hub/tests/frontend_smoke.test.mjs \
  --ignore=plugins/apps/project-hub/tests/frontend_render.test.mjs

# 前端语法、注册和真实 React/jsdom 渲染
node --check plugins/apps/project-hub/ui/index.js
node --test \
  plugins/apps/project-hub/tests/frontend_smoke.test.mjs \
  plugins/apps/project-hub/tests/frontend_render.test.mjs

# 插件清单/入口
qwenpaw plugin validate plugins/apps/project-hub
```

## 备份与恢复

最简单的做法是在 QwenPaw 停止后复制整个 `plugin-data/project-hub/` 目录。运行中备份建议使用 SQLite 自带的在线备份：

```bash
sqlite3 /path/to/project-hub.sqlite3 ".backup '/path/to/project-hub-backup.sqlite3'"
```

恢复前停止 QwenPaw，保留原数据库副本，再替换目标文件。

## AI 安全边界

AI 解析接口只会创建 `pending_plans` 记录，不会修改项目表。用户点击“确认执行”后，后端会再次检查 revision、操作白名单、项目匹配和字段格式，再在单个 SQLite 事务中提交。模型不可用或输出无效时，插件回退到有限的本地规则解析。

插件不会向模型发送整个无限项目库：先在本地按项目名和指令词筛选候选，再发送至多 80 个紧凑快照。

## 开发边界

- 前端是预构建的单文件运行时模块，使用宿主 React，不需要发布时执行构建。
- 后端通过 PawApp 注册在 `/api/project-hub/*`。
- 插件数据不写入安装包目录，更新或重新安装插件不会覆盖数据库。
- SQLite 是当前已实现的数据库；PostgreSQL/MySQL 是可扩展方向，不应通过修改 UI 业务代码接入。
