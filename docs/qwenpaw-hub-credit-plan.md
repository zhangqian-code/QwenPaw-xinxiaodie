# QwenPaw Hub 积分策略改造方案

2026-11-18 方案 · 第一阶段已实现并部署 · QwenPaw `byoc-hub`（`68f14711`）对照 Bisheng `v3.0.2`（`81071da`）

在 QwenPaw 现有的 Hub 模型网关上实现 **按模型倍率扣积分、成员每月共享额度、管理员统一配置**。沿用 SQLite、请求账本和组织总预算。第一期交付模型倍率和积分余额，第二期补齐 Bisheng 的部门、角色额度规则。

本机旧报告《QwenPaw 积分策略分析报告》里「Bisheng 没有模型倍率」的判断已过时。Bisheng v3.0.0 就有倍率，v3.0.2 修复了共享额度恢复时被多个可见模型重复计入的问题。QwenPaw 对齐逐请求倍率、月度个人余额与多规则取最高的业务语义，同时保留已有的组织总预算与缺失 usage 时的保守结算。[倍率与额度规则](https://github.com/dataelement/bisheng/blob/v3.0.2/src/backend/bisheng/dsh/domain/schemas/unified_policy.py) · [逐请求计费公式](https://github.com/dataelement/bisheng/blob/v3.0.2/src/backend/bisheng/dsh/domain/schemas/usage.py) · [v3.0.2 发布说明](https://github.com/dataelement/bisheng/releases/tag/v3.0.2)

## 1. 产品规则

| 项目 | QwenPaw 目标 |
| --- | --- |
| 模型倍率 | 每个 Hub 托管模型别名一个倍率，默认 `1×`，范围 `0.01×–1000×`，最多两位小数。输入、输出使用同一个倍率。 |
| 扣费单位 | 内部用整数记账，1 计费单位等于 0.000001 积分。按单次请求把总 Token 乘倍率，然后向上取整到计费单位。 |
| 额度归属 | 同一 Hub 用户调用多个托管模型、使用多个客户端或运行时，共用一份个人月度额度。只要请求走 Hub 网关，聊天和智能体任务就从同一余额扣。 |
| 组织预算 | 保留现有组织总预算作为独立上限。每笔请求同时检查组织和成员额度，任意有限额度不足即拒绝。 |
| 月度周期 | 沿用 Hub 的 IANA 时区，月初自然进入新账期。跨月完成的请求仍计入接纳时的月份。余额按账期计算，无须在月初清空历史。 |
| 成员规则 | 第一期沿用个人覆盖、成员默认、显式不限额的语义。第二期支持个人、部门、角色规则，对命中的启用规则取最高额度，同一份额度只分配给该用户一次。 |
| 计费边界 | Hub 托管模型由网关统一扣费。本机自带 API Key 或本地模型的 Token 统计沿用独立的用量接口。 |
| 管理员模型测试 | 保持现有行为。测试通过同一网关，按管理员自己的成员预算与组织预算收费，明细标注「管理员测试」。 |

例如，某成员月度额度为 3 积分。调用 A 模型消耗 80 万原始 Token，倍率为 `1.25×`，扣 1 积分。随后调用 B 模型消耗 50 万原始 Token，倍率为 `2×`，再扣 1 积分。两笔结算后还剩 1 积分，原始用量仍显示 130 万 Token。

## 2. 账本、迁移与计费

### 2.1 数据和迁移

| 位置 | 改动 |
| --- | --- |
| `hub_managed_models.value_json` | 增加整数 `credit_rate`。以百分之一倍为单位，`100` 表示 `1×`，`125` 表示 `1.25×`。旧模型没有该字段时按 `100` 读取。沿用模型的 `revision` 校验管理员并发编辑。 |
| `hub_model_requests` | 增加 `credit_rate INTEGER NOT NULL DEFAULT 100`、`reserved_credit_micros INTEGER NULL`、`charged_credit_micros INTEGER NULL`。倍率整数范围为 1 到 100000，积分列只能为非负整数或 `NULL`。保留现有 `actual`、`reserved`、`charged` 的原始 Token 口径，便于对账。 |
| `hub_token_budgets` 和成员默认配置 | 保持原整数列和既有数值，积分预算以该整数作为微积分上限。旧上限 250 万 Token 在 `1×` 下等价于 2.5 积分。沿用 `NULL` 表示显式不限额、无个人记录表示继承。0 表示无可用额度。 |
| `hub_governance_settings.value_json` | 增加管理员控制的 `credit_multipliers_enabled`，默认关闭。关闭时新请求以 `1×` 接纳，已在途的请求继续按快照结算。后台区分配置倍率和生效倍率，旧管理端保存其他策略时保留该开关。 |

在 [`GovernanceStore`](../src/qwenpaw/hub/model_service/storage.py) 增加幂等的增量迁移。新库建表时带三列，旧库先在治理表初始化完成后执行 `BEGIN IMMEDIATE`，用 `PRAGMA table_info` 补列并校验，事务成功后才启动模型监听器和账本恢复。保持主库 schema generation，旧列和索引保留。用旧库文件做测试，确认第二次初始化无变化，任一 DDL 失败会阻止服务开放且不会留下半次迁移。

历史行倍率默认为 `100`，积分列为 `NULL` 时以 `COALESCE(积分列, 原 Token 列)` 读取，旧行无需批量重写。新请求创建时同时写入倍率、两种预留和已扣积分 0。结算后同时更新两种扣费。旧库遗留的在途请求按原数值以 `1×` 恢复。账本、额度、时区沿用已有数据库文件和主键。

### 2.2 准入、结算和恢复

在 [`TokenBudgetService`](../src/qwenpaw/hub/model_service/budget.py) 接入换算。统一的计量函数供预算预留、结算、用量序列化和测试使用。网关接到的上游 usage 继续由 [`protocol.py`](../src/qwenpaw/hub/model_service/protocol.py) 归一化，原始用量口径为已归一化的输入与输出之和。缓存和推理子项沿用已有协议映射，避免和总量重复计入。

```text
扣除计费单位 = (原始 Token × credit_rate + 99) // 100
展示积分 = 计费单位 / 1,000,000
可用计费单位 = max(0, 上限 − 已扣计费单位 − 在途预留计费单位)
```

1. **预留**。继续用 `BEGIN IMMEDIATE` 同事务复核用户、运行时、授权、模型、策略版本和两级预算。按已验证输入上限加有效输出上限算原始预留，按快照倍率折算。任一有限额度不足，返回现有错误且还未创建预留或调用上游。有限额度保留现有模型边界验证要求，`可用 = 预留` 时可准入。远程模型调用在 SQLite 事务提交后进行。
2. **分发**。继续在发送上游之前持久化 `dispatched`。只有从 `reserved` 成功转换且该事务提交的请求可以发出。模型请求保留现有的取消保护、并发限制和禁用 SDK 自动重试行为。
3. **结算**。一次事务读取不可变的倍率和原账期，按下表写入结果。更新条件限定在同一个请求 ID 和非终态，已经结算或恢复的请求再次进入结算时返回原结果或无操作。终态的预留金额只留作历史记录，从当前在途总额移除。
4. **超额与数值边界**。可信实际用量超出原始预留时，按实计费，记录异常并按现有机制撤销仍适用的模型预算边界验证。原始用量只和原始预留比较。单笔及限额转换先在 Python 整数中校验 SQLite int64 上界。超范围上游数据按无效 usage 走保守结算并记 `usage_out_of_range`。累计用量允许超过 int64，SQL 整数求和溢出时在同一读快照逐行用 Python 整数累加，防止溢出或浮点近似影响准入。
5. **策略快照**。管理员将倍率从 `1.25×` 改成 `2×` 后，新接纳的请求才使用 `2×`。跨月、断线或重启继续使用原周期和快照倍率。修改倍率、倍率开关或额度时，在同一数据库事务写业务变更和审计，记录操作者、目标 ID、前后值和时间。

| 请求情况 | 终态与扣费 |
| --- | --- |
| 尚在 `reserved` 就失败或取消 | `released`，原始和积分扣费均为 0。 |
| `dispatched`，完成且有可靠 usage（含可信的 0） | `settled`，保存原始实际 Token 及按快照倍率折算的积分。 |
| `dispatched`，usage 缺失、无效或流未完整结束 | `conservative`，用已保存的原始预留和预留积分结算，原始实际 Token 保持 `null`，防止将估算值当成事实。 |
| Hub 重启前已有在途行 | `reserved` 释放，`dispatched` 保守结算。沿用网关恢复等待期，重复启动不会重复扣费。 |

余额从请求账本按 `period + user_id` 汇总，组织余额按 `period` 汇总。所有余额和报表使用同一套终态与在途过滤口径。模型只参与用量归类。费用预留的数量决定能否发新请求，当前进度条的取整结果不参与准入。

## 3. API 契约与客户端兼容

| 入口 | 改动 |
| --- | --- |
| `POST /api/hub/admin/models`、`PUT /api/hub/admin/models/{id}` | 写入字符串 `credit_multiplier`，例如 `"1.25"`。创建省略取 `"1"`，更新省略保留旧值，显式 `null` 和非法数值返回 422。列表读取返回配置倍率、生效倍率和 `revision`，旧版本号写入返回 409。控制只读字段的回写，编辑表单按允许字段构造请求。 |
| `PUT /api/hub/admin/model-policy` | 允许 `default_member_monthly_credits` 与 `credit_multipliers_enabled`，沿用策略版本校验。旧页面省略开关时保留现值。新页面更新策略时保留与积分无关的现有参数。 |
| `PUT /api/hub/admin/budgets/{subject}` | `subject` 沿用 `organization` 或用户 ID。新客户端写 `monthly_credits`。旧客户端继续写 `token_limit`。两种金额字段同传返回 422。新表单将「继承」提交为 `inherit: true`，将「不限额」提交为 `monthly_credits: null`，将显式零提交为字符串 `"0"`。兼容旧客户端带空字段的继承请求。两个管理员直接更新同一额度仍是后提交者生效，现有接口无版本，审计顺序与写入顺序一致。 |
| `POST /api/hub/admin/invite-batches`、邀请兑换 | 新邀请表单使用 `monthly_credits`，服务端转换成整数并沿用邀请策略的 `token_limit` 快照。保留请求幂等键、已有邀请及原来的模型授权行为。显式额度随原邀请保存。继承型邀请兑换后，成员持续使用 Hub 的成员默认额度。 |
| `GET /api/hub/me/usage` | 在 `member.credits` 增加下方所列字段。顶层保留 `timezone` 和 `organization_blocked`，增加 `reset_at`，由服务端返回下个月第一天零点对应的 ISO 时间。只返回当前成员的用量。 |
| `GET /api/hub/admin/usage`、`/admin/usage/details` | 保留现有汇总结构，在组织、成员、模型及适用的趋势或分组行增加 `credits`。分组行只给出适用的消耗、预留、保守扣费。现有 `daily[].tokens` 继续作为旧图表的计费单位字段，新图表读取积分字段。 |
| `GET /api/hub/admin/usage/requests` | 新的逐笔明细接口，复用现有日期窗口及管理员权限。以 `created_at, id` 倒序进行游标分页，默认 50 条，最大 100 条。支持按成员、模型和状态过滤。一次请求返回对应的倍率快照，按日或按模型汇总的数据无需计算一个虚构的平均倍率。 |
| `GET /api/hub/me/models`、`/api/hub/model-runtime/catalog` | 在现有授权目录中只增 `effective_credit_multiplier`。关闭倍率应用时返回 `"1"`，旧 Hub 无字段时客户端隐藏倍率标签。目录版本随倍率和开关更新，仍按现行模型可见性过滤。 |

积分输入是普通十进制字符串，精度最多六位小数。倍率最多两位小数。服务端校验类型、范围、位数和 int64 目标值，拒绝指数、负数、分隔符、`NaN`、`Infinity` 和隐式截断。金额字符串的 `null` 仅用于明确允许不限额的字段。旧整数读写仍按每整数单位等于百万分之一积分的规则解释。

### 3.1 余额响应示例

下例里的 `credits` 是在已有 `member` 对象上新增的字段。旧字段不要求客户端同时升级。日期以示例 Hub 的 `Asia/Shanghai` 时区为准。

```json
{
  "member": {
    "subject": "example-member",
    "period": "2026-11",
    "token_limit": 10000000,
    "charged": 2350000,
    "reserved": 150000,
    "remaining": 7500000,
    "actual": 2000000,
    "conservative": 0,
    "requests": 3,
    "credits": {
      "limit": "10",
      "charged": "2.35",
      "reserved": "0.15",
      "remaining": "7.5",
      "conservative": "0"
    }
  },
  "timezone": "Asia/Shanghai",
  "reset_at": "2026-12-01T00:00:00+08:00",
  "organization_blocked": false
}
```

已扣包含保守扣费。无上限时 `member.credits.limit`、`member.credits.remaining` 和对应的旧字段为 `null`。显式零额度则分别返回数值 `0` 或字符串 `"0"`。预算汇总的旧数字字段仍反映准入使用的整数计费单位，`actual` 继续表示原始 Token。当非 `1×` 上线，旧 UI 即使还能算出正确的金额比例，也可能使用旧的 Token 文案。试点前先升级会使用非 `1×` 模型的客户端。

单笔明细返回 `request_id`、成员 ID、模型别名 ID、时间、账期、终态、原始实际 Token（十进制整数字符串或 `null`）、快照倍率、预留及扣除积分、扣费依据和是否管理员测试。不返回提示词、回复、模型连接密钥或运行时凭证。金额精度由服务端十进制串维护。客户端只做展示，金额求和及额度比较使用整数量级或精确十进制。

### 3.2 权限、错误与兼容

- 模型倍率和额度写入须凭 Hub 管理员权限，普通成员和运行时凭证不能写入。模型调用不接受客户端提交的倍率、价格或额度。审计复用 [HubOperationsStore](../src/qwenpaw/hub/operations.py) 的审计写入，支持在调用方事务内记录，避免相同变更被通用路由记录两次。
- 余额不足沿用 `403 hub_budget_exceeded`。成员余额已为零时显示成员余额不足，`organization_blocked` 为真时显示组织当前额度不足。余额大于零但低于该次请求的预留需求时也可能返回 403，提示「本次请求所需积分超过当前可用额度」。保持鉴权、模型不可用、限流等原有错误各自的含义。
- 旧 App 访问新 Hub 时保留所有原有必需字段。新 App 访问旧 Hub 时，只有在新字段确实存在且有效时才启用积分 UI，旧 Hub 保持 Token 界面。缺少 usage、格式异常及网络失败分别走现有加载或错误状态，不能用 0 代替。不同版本组合纳入联调。

## 4. App 与 Hub 管理端的展示

### 4.1 App

| 入口或状态 | 显示与交互 |
| --- | --- |
| 「设置 → 企业 Hub」与 Hub 托管模型卡片 | 主数字显示「本月剩余 7.50 积分」，辅助显示「已用 2.35 / 10 积分」和「12 月 1 日重置」。预留大于 0 时显示「在途预留 0.15 积分」。提供刷新按钮，模型卡片保留现有 30 秒轮询。 |
| 个人不限额 | 显示「个人额度不限额 · 本月已用 2.35 积分」。隐藏百分比，保留重置日期和非零预留。 |
| 额度耗尽 | 显示「剩余 0 积分」。组织当前余额为零时优先显示组织额度提示，即使个人仍有额度。两种错误均保留手动刷新入口。 |
| 聊天模型选择 | 对 Hub 托管选项展示生效倍率，例如「模型 A · 1.25×」。倍率作为说明标签，模型 ID、选择历史和使用偏好仍用原来的字段。模型切换不会预先扣费。 |
| 断线、切换 Hub 或退出账号 | 暂时失败时保留同一账号最后成功的数据并标记未更新。换账号、换 Hub 或断开后清除旧数据，丢弃迟到的旧请求。未连 Hub 时沿用现有连接提示。 |

桌面余额使用 [`hub_status` 类型](../console/src/tauri/hubConnection.ts) 从远程 Hub 获取。Hub Web 成员界面使用同一个 `/me/usage`。两处共用一套余额解析和展示规则。模型倍率从授权目录经 [Hub 托管 Provider](../src/qwenpaw/providers/hub_managed.py)、[后端 ModelInfo](../src/qwenpaw/providers/model_info.py) 和 [前端 Provider 类型](../console/src/api/types/provider.ts) 传给 [聊天模型选择器](../console/src/pages/Chat/ModelSelector/index.tsx)。Rust 已透传 usage JSON，保留连接凭证和权限边界。第一期移动浏览器复用现有聊天模型选择器及其适配。移动页面如需独立的余额入口，作为另外一项界面需求，现有移动连接接口不承担计费。

### 4.2 Hub 管理端

| 页面 | 显示与交互 |
| --- | --- |
| 组织预算和成员管理 | 组织卡片显示额度、已用、预留、剩余及账期。成员行显示个人生效额度、来源、已用及剩余。第一期来源为「个人设置」「继承默认」或「不限额」，第二期加部门与角色来源。 |
| 托管模型管理 | 模型列表显示倍率，编辑表单校验小数与范围。开关关闭时展示「生效 1×」与已配置倍率。并发保存冲突须让用户刷新确认，旧表单省略倍率不得覆盖新版数据。 |
| 邀请批次 | 沿用「继承默认」「不限额」「指定额度」三种选项，指定额度用积分输入。已生成批次保留当时承诺的显式额度。 |
| 用量报表及逐笔明细 | 趋势和排行以积分消耗为默认，明细同时列原始 Token、结算倍率、扣除积分、时间和状态。保守扣费标为「按预留扣费」，原始 Token 未知显示「—」。聚合结果按各笔已扣之和展示，多倍率只能在逐笔看到。 |

小数展示使用本地化格式，卡片和明细统一保留两位小数。正数小于 `0.01` 时显示「<0.01」，账本保留六位精度用于对账。单位、加载、错误、无上限及可访问标签覆盖 Console 当前支持的语言。余额进度按「已扣 + 预留」计算，组件的百分比可舍入，原值不变。

## 5. 分步开发任务

| 阶段 | 文件与顺序 | 验收门槛 |
| --- | --- | --- |
| P0 · 基线与隔离 | 确认 `byoc-hub` 实际提交和已有移动功能改动。使用隔离工作树实施。记录相关后端和前端测试基线、SQLite 样本状态与 API 快照。已有工作产生的共享文件改动在集成前逐一比对。 | 样本含旧邀请、旧额度、已完成及在途请求。可在同一环境复现基线结果。 |
| P1 · 计量与账本 | 先确定换算、展示和校验的统一函数，再改 [storage.py](../src/qwenpaw/hub/model_service/storage.py) 的迁移与 [budget.py](../src/qwenpaw/hub/model_service/budget.py) 的准入、结算、恢复。沿用 [request.py](../src/qwenpaw/hub/model_service/request.py) 的取消保护和 [gateway.py](../src/qwenpaw/hub/model_service/gateway.py) 的供方 usage 路径。 | 旧账对账差异为 0。并发、重启和迟到结算用例通过。新请求所有收费字段可重算。 |
| P2 · 配置与接口 | 改 [api_models.py](../src/qwenpaw/hub/model_service/api_models.py)、[catalog.py](../src/qwenpaw/hub/model_service/catalog.py)、[routes.py](../src/qwenpaw/hub/model_service/routes.py)、[invitations.py](../src/qwenpaw/hub/invitations.py)，补治理配置和审计。用 [analytics.py](../src/qwenpaw/hub/model_service/analytics.py) 补汇总积分及逐笔明细。 | 新旧输入、目录权限、历史倍率、分页、审计事务及非法输入用例全部通过。旧 App 和旧 Hub 的交叉兼容已验证。 |
| P3 · Hub 管理端 | 修改 [治理页面目录](../console/src/pages/Hub/governance/) 下的 `ManagedModelTable.tsx`、`ModelForms.tsx`、`BudgetEditor.tsx`、`OrganizationBudget.tsx`、`UserManagement.tsx`、`Invitations.tsx`、`ModelUsage.tsx` 和相关类型与翻译。 | 每个编辑入口都验证继承、不限额、零和精确小数。报表合计和逐笔开销与账本一致。 |
| P4 · App | 改 [HubConnectionSettings.tsx](../console/src/pages/SettingsCenter/HubConnectionSettings.tsx)、[HubProviderUsage.tsx](../console/src/pages/Settings/Models/components/cards/HubProviderUsage.tsx) 及第 4.1 节的 Provider 和选择器。 | 实机验证远程 Hub、Hub Web、旧 Hub 和断线恢复。相同账户跨端显示同一份积分余额。选择器与本地个人模型回归通过。 |
| P5 · 集成与上线 | 先在隔离环境按第 6 节跑完整回归。再备份、部署 `1×` 版本、对账并试点启用模型倍率。 | 所有必测项通过，出现第 7 节停止条件立即关闭倍率应用并调查。 |
| P6 · 部门与角色规则 | 第一阶段试点稳定后，按第 8 节增量实现成员关系、额度规则、管理界面和专项测试。 | 第二期可独立发布，现有成员和模型授权语义保持向后兼容。 |

## 6. 必测用例与通过标准

| 核验项 | 操作与预期 |
| --- | --- |
| 精确折算 | `800000 × 1.25 = 1000000` 个计费单位，`500000 × 2 = 1000000`。`1 × 1.25` 向上取整为 2 个单位。两个微小请求先逐笔取整再求和。 |
| 数值边界 | `0.01` 和 `1000` 倍有效，超范围或第三位小数返回 422。额度与大金额展示精确。超出单笔 int64 的 usage 进入保守结算，聚合溢出仍按真实整数比较，不产生负余额或错误放行。 |
| 旧库和旧邀请 | 以原版本创建样本库，再执行两次迁移。账户、记录条数、模型、历史额度、月度用量逐条一致。旧邀请兑换成功且额度不变。迁移中途失败时保留可恢复的原结构，并阻止监听器启动。 |
| 双预算和并发 | 用户从两个运行时同时申请同一余额，只允许可满足额度的预留。个人和组织各自不足时均拒绝，拒绝请求没有账本预留和上游请求。余额恰等于所需预留时可调用。跨用户并发同时受同一组织额度约束。 |
| 正常调用和协议 | 对现有 Chat Completions、Responses 和 Anthropic 适配覆盖流式、非流式与可信 usage。输入、输出和协议子项无重复。测试调用按管理员扣费且标识正确。 |
| 失败与恢复 | 覆盖发出前取消、缺失 usage、截断流、上游错误、重启恢复、同一 ID 多次回调以及结算与恢复竞争。金钱字段只有一次终态变更，预留都会释放或转为保守扣费。 |
| 在途改倍率与跨月 | 接纳后从 `1.25×` 调成 `2×`，旧请求按 `1.25×` 且账期不变，下一笔才用 `2×`。验证 Hub 时区的月界线和有夏令时的时区。 |
| 使用量超上限 | 提供可信 usage 大于原始预留的返回。实际与加权结果精确记录，可用余额最低为 0。与异常请求对应的仍适用模型边界会被撤销验证。 |
| 接口与权限 | 检查新旧版本交叉、普通会员和运行时凭证拒绝管理接口、旧模型表单省略倍率时保值、模型版本冲突、逐笔列表分页及过滤。审计失败时额度和倍率更新一并回滚。 |
| 账单一致性 | 用同一请求集验证原始账本、逐笔明细、模型与成员汇总、组织汇总和 App 余额。不同倍率混合后合计等于逐笔扣除之和。组织汇总包含测试请求等有效账单。 |
| 展示与隔离 | 验证不限额、显式 0、组织不足、少量积分、在途预留、保守扣费、旧 Hub、网络错误、切换账户及迟到响应。用键盘和屏幕阅读标签核对主要操作。 |
| 关闭倍率与回退 | 发生一笔非 `1×` 账单后关闭开关，新请求按 `1×`，现有预留及已扣金额保持原样。重新开启后仅新接纳请求读取已配置倍率。 |

在与基线一致的 Python 和 Node 环境运行下列项目。后端新增测试放在 [Hub 单测目录](../tests/unit/hub/)，复用现有控制面、模拟上游和临时 SQLite fixtures。以确定性屏障模拟并发，避免依赖 sleep 和真实上游服务。

```bash
# 项目根目录，使用已安装测试依赖的 Python 环境
PYTHONPATH=src python -m pytest -q tests/unit/hub

# Console 目录
npm run test:run -- src/pages/Hub/governance src/pages/SettingsCenter src/pages/Settings/Models src/pages/Chat/ModelSelector
./node_modules/.bin/tsc -b --noEmit
```

联调先调用 Web 和桌面实际入口，再检查后台请求账本。记录提交、环境、命令、通过数量、存在的基线失败和复现证据。临时截屏与日志遮蔽账号、连接密钥、运行时凭证和对话。CI 原有构建和测试规则继续适用。

### 6.1 贯穿 App、网关与 Hub 报表的验收脚本

在测试 Hub 使用模拟上游和两个已授权的运行时，给成员设置 3 积分，给组织设置 10 积分。分别使用倍率 `1.25×` 和 `2×` 的测试模型，配置可覆盖下列 usage 的已验证 Token 边界。

1. 用桌面 App 发起 A 模型请求，模拟上游返回 800,000 原始 Token。逐笔明细显示 1 积分，App 剩余 2 积分。
2. 同一账号在第二个运行时发 B 模型请求，模拟上游返回 500,000 原始 Token。成员两笔已扣合计 2 积分，原始 Token 合计 1,300,000，App 剩余 1 积分。组织其余成员无请求时，组织剩余 8 积分。
3. 发起一条需要预留恰好 1 积分的请求并暂停上游响应。App 刷新后显示预留 1、剩余 0，已用仍是 2。并发的另一条非零申请返回 403，检查模拟上游未收到该请求。
4. 让在途请求结算为 0.25 积分。验证预留归零，App 剩余 0.75，Hub 成员和组织的累计已扣均为 2.25 积分。两端的账期、余额、逐笔明细及当日汇总对账差异均为 0。

## 7. 发布、观察与回退

1. **发布前**。确认集成分支包含当前 Hub 的移动连接等已验收功能，确认待发布的是 QwenPaw Hub 服务，不是用来对标的 Bisheng 容器。用 SQLite Backup API 或 `sqlite3 .backup` 备份治理数据库，在副本运行 `PRAGMA integrity_check` 并演练恢复。记录备份位置、镜像或安装包版本、原策略和账期基线。
2. **先迁移，维持 1×**。停止旧 Hub 接受新的模型请求并排空在途，再启动新版，避免新旧进程同时写入。确认服务版本、迁移结果和恢复的在途行。任选至少一个有限额度成员与一个不限额成员，核对同账期余额、历史用量及 App 显示。
3. **试点启用**。更新试点 App 和 Hub Console 后开启倍率，给只有试点成员可见的模型设置倍率。其余模型保留 `1×`。用已知 usage 的请求核对每笔扣费，关注 `hub_budget_exceeded`、保守扣费数、SQLite 写锁等待、迁移或结算错误，并与试点前基线比较。
4. **扩大范围**。试点账单与账本逐笔一致、无新增错误后再扩大生效范围。模型倍率或额度的后续修改沿用管理端审计。

**停止条件**。发现一次账单重复、单位或倍率错误、余额对账不一致、越权、迁移失败、缺少必要的客户端兼容测试，或无法解释的准入错误，立即停止扩大范围。已经启用的试点先关闭倍率应用，保留原始账本、配置审计和故障证据。

**回退**。关闭开关后只影响新接纳请求。快照和已记历史保留。在首笔非 `1×` 请求之前，可在停写并验证兼容后回退至旧应用。之后只回退到能识别加权账本的构建。整库备份用于灾难恢复，恢复前记录备份后的用户、邀请和用量变化，避免将新账直接覆盖。

## 8. 第二期 · 部门与角色规则

[现有 Hub 用户表](../src/qwenpaw/hub/database.py) 的 `admin/user` 继续只用于鉴权。第二期默认由 Hub 管理员维护平级部门与业务角色。外部组织目录接入属于独立集成，可使用同一成员关系存储。

1. 新增治理数据表保存部门及业务角色、用户成员关系与额度规则。主体带类型、ID、名称、启用状态和版本，成员关系保证用户与主体组合唯一。组额度为有限整数且支持启用/停用，带管理员审计。个人规则继续通过现有个人额度编辑，选择「继承」即无个人规则。
2. 在个人预算解析时同事务读取有效成员关系，再从个人、部门与业务角色的有效规则取最大值。个人 3、部门 10、角色 6 时生效 10。没有规则时使用 Hub 默认额度。既有个人显式不限额仍作为个人兼容语义，组织总上限依然适用。变更规则、退出部门、禁用角色影响新准入。已扣和已预留仍归入原月度余额。
3. Hub 新增部门与业务角色管理、成员分配和规则编辑。成员详情显示生效额度与命中来源，有同值来源可全部列出。部门额度按照每位成员分别生效。成员归属变化不修改模型可见性。
4. 上线前验证多归属取最高、同一用户多模型只拥有一份额度、零额度、规则停用、成员进出、同时修改预算、降低额度后禁止新超额调用、历史账单保持一致。旧库只增加数据表，现有个人与组织预算结果须全部一致。

## 9. 第一阶段部署与测试记录

2026-11-18 至 2026-11-19 执行。积分代码位于 `/Users/clearlovesym/vscode_project/QwenPaw-hub-credits`，分支 `codex/hub-credits`，基于手机访问提交 `dff3b70b`。积分改动按功能提交到该分支，后续会话消耗功能见第 10 节。

### 9.1 生产发布

| 项目 | 实际结果 |
| --- | --- |
| Hub 地址 | `https://hub.xzkingdee.com/hub/admin` |
| 服务与服务器 | `qwenpaw-hub`，`root@222.187.27.170`，SSH 端口 `2522` |
| Python 发布目录 | `/root/.qwenpaw/releases/credits-p1-17478f500cc2/python/qwenpaw` |
| Console 发布目录 | `/root/.qwenpaw/releases/credits-p1-17478f500cc2/web` |
| systemd 发布配置 | `/etc/systemd/system/qwenpaw-hub.service.d/95-credits-p1-release.conf` |
| 迁移前数据库备份 | `/root/.qwenpaw/releases/credits-p1-17478f500cc2/pre-cutover/control.db`，同目录保存旧配置与服务配置 |
| 当前计费策略 | `credit_multipliers_enabled=false`，有效倍率 `1×` |
| 发布验证 | 服务 active，`/api/auth/status` 返回 Hub 状态，公网 `/login`、`/hub/admin` 返回新版网页且首页 SHA-256 一致 |
| 数据验证 | SQLite 完整性检查通过，迁移副本连续执行两次通过，122 条历史账单逐字段一致，最终核验时新增账单为 0 |

候选发布包 SHA-256 为 `17478f500cc28d94de1c385caa80907721006df1f5e2be4389430b25838a6e7d`。网页首页 SHA-256 为 `608f26777f60fda6963ce9db17454c40641c4548408e3b878def6ec57c46e558`。

已参考现有 [部署手册](deploy-runbook.md)、`scripts/deploy-hub-console.sh` 和 `scripts/pack-tauri/pack-macos.sh`。网页部署脚本已补充从 systemd 读取实际静态目录，并按该目录名称清理网页备份。保留显式 `HUB_CONSOLE_DIR` 覆盖与旧安装目录回退。脚本语法与生产目录的只读解析均已验证。

### 9.2 测试结果

- Hub 单元测试 517 项通过、3 项跳过。执行 `PYTHONPATH=src /Users/clearlovesym/vscode_project/QwenPaw/.venv-byoc/bin/python -m pytest -q tests/unit/hub`。
- 前端治理、设置中心、模型设置及模型选择器共 665 项通过。最初并行运行出现超时和 worker 启动失败，使用 `npm run test:run -- src/pages/Hub/governance src/pages/SettingsCenter src/pages/Settings/Models src/pages/Chat/ModelSelector --maxWorkers=1` 完整重跑通过。
- `tsc -b --noEmit`、生产前端构建与 `git diff --check` 通过。
- 服务器隔离环境用模拟上游验证真实登录、模型凭证、网关监听与结算。`800000 × 1.25` 和 `500000 × 2` 各扣 1 积分，个人剩余 1、组织剩余 8，原始 Token 合计 1300000，逐笔账单一致。
- 在途请求预留 1 积分时，个人已扣 2、预留 1、剩余 0，并发请求返回 403 且未进入上游。以 200000 原始 Token、`1.25×` 结算后，累计已扣 2.25、预留 0、个人剩余 0.75、组织剩余 7.75，逐笔合计一致。关闭倍率后，既有账单与余额保持一致，模型目录的新有效倍率为 `1×`。
- Chrome 实测模型倍率、逐笔原始 Token 与扣费积分、组织余额与倍率开关显示通过。手机稳定入口重定向和管理接口权限隔离通过。
- 隔离测试使用独立数据目录。临时测试服务已停止，本机测试 App 进程、隧道与生成的连接凭证已清理。

### 9.3 macOS 首轮测试包

完整测试包位于 `/Users/clearlovesym/vscode_project/QwenPaw-hub-credits/dist/Xinxiaodie-Tauri-2.3.0b3-macOS.zip`。App 位于同目录下 `tauri-macos/新小蝶.app`，版本 `2.3.0-beta.3+byoc.1`，测试包使用独立 App ID `com.xinxiaodie.desktop.creditsqa` 和本地 ad-hoc 签名。

首轮 ZIP SHA-256 为 `3f7a241ab23dff3116cfeb4ae342b45a6c9ad70b6158b402afa4d4ee0d10d7b5`。完整后端已从积分工作区重新构建。代码签名、图标一致性、ZIP 完整性与隔离后端启动检查通过。同一产物路径现已更新为下节记录的日常安装版。

首轮窗口检查返回 `cgWindowNotFound`，当时仅确认打包后端成功启动。个人积分页面已在下节补验。模型倍率及非零在途预留的原生页面仍需专项复核。生产倍率开关维持关闭，后续试点按第 7 节执行。

### 9.4 日常客户端更新与个人积分页面补验

2026-11-19 核实用户运行的 `/Applications/新小蝶.app` 为积分改造前的安装版，实际页面仍显示 Token 额度。保存的 Hub 连接有效，生产接口已返回 `member.credits`。

从积分工作区使用 `scripts/pack-tauri/pack-macos.sh --skip-backend` 生成日常安装版。沿用上一轮已重新构建且源码未变的完整后端，App ID 恢复为 `com.xinxiaodie.desktop`。签名、安装文件指纹与图标检查通过。关闭旧 App 和旧后端后安装到 `/Applications/新小蝶.app`，原安装包保存到 `/private/tmp/qwenpaw-app-credits-36bw17kl/previous-install/新小蝶.app`。构建日志位于 `/private/tmp/package-macos-20261119-082520.log`，文件指纹与安装记录位于 `/private/tmp/qwenpaw-app-credits-36bw17kl/release.json`。

已通过原生窗口进入「设置 → 企业 Hub」，核实已有账号连接与实际页面显示一致。接口精确值为已用 `1.418774`、剩余 `1.081226`、额度 `2.5` 积分。页面显示「本月剩余 1.08 积分」「已用 1.42 积分 / 2.5 积分」「12月1日重置」。当前预留为 0。

该次验收时，客户端展示账号月度积分汇总，Hub 管理端提供逐笔模型调用明细。当时回复与会话消耗尚未实现；后续已完成，见第 10 节和关联验收文档。

### 9.5 主页面加载错误的配置修复

2026-11-19 复现主页面 `TypeError: Load failed`。本机 `/api/chats/thinking-default` 返回 500，异常为 `ProviderError: Organization model is no longer available`。本机全局默认聊天模型保存的 Hub ID `998c323199d34eff963f5b8b836e8c19` 已不在当前授权目录中。Hub 目录接口本身返回 200。

通过本机正常的 `PUT /api/models/active` 接口，将全局默认聊天模型恢复为 Hub 当前配置的默认模型 `qwen3.8-max`，ID 为 `6a89d47650974aab984cbeef999cf54c`。原模型设置保存在 `/private/tmp/qwenpaw-invalid-model-swtudgrr/previous-default-model.json`。本次修复涉及本机默认模型配置。

修复后默认思考设置接口连续返回 200，并返回当前模型名称与能力。在原生 App 中重新打开聊天主页面通过，页面显示正常，未出现加载失败提示。

## 10. 回复与会话消耗展示的后续方案

按回复、会话展示积分以及自配模型显示 Token 的具体数据链路、接口、开发顺序和验收标准，已整理为 [按回复与会话展示消耗的实现方案](qwenpaw-conversation-usage-plan.md)。该部分已实现并完成 macOS 安装版与账本对账验证，以关联文档的最终执行记录为准；手机真机尚未实测。
