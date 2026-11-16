# 协议（A2UI v0.9 loop profile + 最小 A2A/MCP 子集）

本 PoC 的呈现层采用**对齐官方 A2UI v0.9.1 wire 格式的 loop profile**：判别联合消息信封、
平铺组件属性、JSON Pointer 数据绑定、多 surface；在此之上保留 loop 的强校验 / 白名单 /
零代码执行边界。A2A 与 MCP 仍为跑通闭环的最小子集。

## 1. A2UI v0.9 Transport 消息

每个 SSE 事件承载一条消息信封：`version` 固定 `v0.9`，`seq` 严格递增（loop 扩展，
官方信封无序号），且**恰好包含一个**操作键。

```jsonc
// 建 surface（官方 createSurface）
{ "version": "v0.9", "seq": 1,
  "createSurface": { "surfaceId": "main", "catalogId": "...basic/catalog.json", "sendDataModel": true } }

// 更新数据模型（path 为 JSON Pointer；省略 value 表示删除该节点）
{ "version": "v0.9", "seq": 2,
  "updateDataModel": { "surfaceId": "main", "path": "/metrics", "value": [{ "name": "cpu", "value": 12, "unit": "%" }] } }

// 更新组件（按 id keyed patch；remove 删除组件）
{ "version": "v0.9", "seq": 3,
  "updateComponents": { "surfaceId": "main",
    "components": [
      { "id": "root", "component": "Card", "title": "Resource metrics", "children": ["metrics-table"] },
      { "id": "metrics-table", "component": "Table",
        "columns": [{ "key": "name", "label": "Metric" }], "rows": { "path": "/metrics" } }
    ], "remove": [] } }

// 删除 surface
{ "version": "v0.9", "seq": 8, "deleteSurface": { "surfaceId": "insights" } }

// 客户端 → 服务端动作（官方 action；context 已解析为标量）
{ "version": "v0.9", "seq": 9,
  "action": { "name": "loop:refresh", "surfaceId": "main", "sourceComponentId": "refresh-btn",
              "context": { "value": "collect metrics" } } }
```

### 组件白名单（平铺 props，`src/loop/a2ui/catalog.py` 与 `web/src/a2ui/transport.ts` 同源）

| component | 允许的 props | 约束 |
| --- | --- | --- |
| `Card` | `title`(≤120) `subtitle`(≤240) `tone` | 容器，`children` 引用子组件 |
| `Text` | `text`(≤2000，可绑定) `variant` `tone` | `text` 必填；variant ∈ body/caption/heading |
| `Button` | `label`(≤60) `action`(安全 token) `disabled` `tone` | 点击回传 action |
| `TextField` / `Input` | `label` `placeholder` `value` `name` `inputType` | value 支持 `{"path"}` 两向绑定 |
| `List` | `items`(≤50 字符串数组，可绑定) `ordered` `tone` | 语义 `ul`/`ol` |
| `Table` | `columns`(≤8，key+label) `rows`(≤50 对象数组或绑定) `caption` | 语义 table，单元格仅标量 |
| `Progress` | `value`(标量或绑定) `max` `label` `tone` | `role="progressbar"` |
| `Badge` | `text`(可绑定) `tone` | 状态色 chip |
| `Tabs` | `tabs`(≤8，id+label+content) `active` `tone` | role=tab/tablist |
| `Form` | `title` `submitLabel` `action` `children` | 原生表单隐式提交，IME 安全 |
| `Column` | `children` | 垂直布局容器 |
| `Divider` | `tone` | 分隔线 |

- `tone` ∈ neutral/info/success/warning/danger。
- 单条 `updateComponents` ≤40 组件；组件 `id` 匹配 `^[A-Za-z][A-Za-z0-9_-]{0,63}$`，消息内唯一。
- `children` 可为字符串 id 数组，或 `{"path": "/list", "componentId": "row"}` 动态列表模板。
- `visible` 只接受布尔、单个 `{"path": ...}` 或 `{"path": ..., "equals": <标量>}`，前端渲染前解析，
  任何其它形态一律隐藏；**没有表达式求值**。

### 数据绑定（纯数据）

| 形态 | 语义 |
| --- | --- |
| `{"path": "/a/b"}` | 从当前 surface 根解析的绝对值 |
| `{"path": "name"}` | 动态列表行内相对值（列表模板作用域） |
| `value` 上的绑定 | 两向绑定：用户输入写回 surface 数据模型 |
| `action.context` 中的绑定 | 发送 action 前解析为标量 |
| `rows` / `items` 上的绑定 | 动态列表：按 path 指向的数组展开 |

路径段校验：仅 `[A-Za-z0-9_-]`，≤12 段，禁止 `__proto__`/`constructor`/`prototype` 等危险键；
`parse_pointer` 拒绝即整条消息拒绝。

### 校验规则

- 消息、组件、操作模型全部 `extra="forbid"`：任何额外字段直接拒绝（CI grep 锚点）。
- 判别键必须恰好一个；`createSurface` 重复 surface、`updateComponents` 悬空 `children`、
  不存在的 `remove` 目标、`updateDataModel`/`deleteSurface` 指向未知 surface → 整条拒绝。
- `seq` 必须严格大于当前值；乱序返回 `SEQ_INVALID`。
- 客户端拒绝整条消息而非部分应用，拒绝原因可见，surface 保持上一条合法状态。

### 错误码

| code | 含义 |
| --- | --- |
| `SCHEMA_INVALID` | 字段非法、超长、额外字段、悬空引用、嵌套 props |
| `UNKNOWN_COMPONENT` | `component` 不在白名单 |
| `SEQ_INVALID` | 序号非递增 |
| `SURFACE_INVALID` | surface 重复 / 未知 |
| `BINDING_INVALID` | 绑定路径非法或数据模型越界 |

## 2. SSE 事件

| event | data |
| --- | --- |
| `a2ui.createSurface` / `a2ui.updateComponents` / `a2ui.updateDataModel` / `a2ui.deleteSurface` | `A2UIMessage` |
| （兼容别名）`a2ui.create` / `a2ui.update` / `a2ui.delete` | 旧流在途消息，前端同样按 v0.9 解析 |
| `audit` | `AuditEvent` |
| `tick` | `{ "ts": 1700000000.0 }`（20s 心跳） |
| `error` | `{ "code", "message", "detail" }` |
| `done` | `{ "ok": bool, "reason_code"?, "messages"? }` |

## 3. A2A Agent Card

（同前版本，未变更。）编排器只能委派 `skills` 中显式声明的 skill；否则 `CAPABILITY_DENIED`。

## 4. MCP JSON-RPC

（同前版本，未变更。）工具分级：`loop.read_metrics` → `mcp:read`；`loop.write_note` → `mcp:write`。
失败 `error.data.reason_code` ∈ 双门错误码集合。

## 5. A2UI Python 包降级判定

`scripts/bootstrap.sh` 探测官方包可安装性并写入 `artifacts/a2ui-probe.txt`。本 PoC 采用
**wire 兼容 + 自实现强校验内核**：对齐官方 v0.9.1 消息与组件形状，但渲染器与校验完全自实现，
不把官方 Python 包作为硬依赖（其可装性与信任边界均未纳入本 PoC）。四条硬约束不变：

1. UI 是**数据**，不是代码；
2. schema 强校验，额外字段拒绝；
3. 组件与属性必须命中白名单；
4. 渲染端零代码执行（无 `eval` / `dangerouslySetInnerHTML` / `innerHTML` 拼接）。

## 6. 审计事件

（同前版本，未变更。）`layer="a2ui"` 的 `render` 事件 detail 现含 `messages` 与 `surfaces`，不含绑定值内容。

## 7. 宿主 HTTP 接口

（13 条路由不变。）变更点：

- `GET /api/catalog` → `{ "version": "v0.9", "operations": [...], "components": [...] }`。
- `POST /api/events` 接受官方 `{ "action": { "name", "surfaceId", "context" }, "surfaceId" }`，
  同时兼容旧 `{ "action": "<token>", "value" }`；`context` 的值由客户端解析后传入。

### 客户端应用规则（`web/src/a2ui/transport.ts`）

前端持有与 `a2ui/catalog.py` 对齐的白名单，在写入状态前逐条校验：version 为 `v0.9`、恰好一个操作键、
组件 id/kind/平铺 props 合法、`children` 引用已存在或同消息声明、`seq` 严格递增；
`createSurface` 建空 surface、`updateDataModel` upsert 数据、`updateComponents` 按 id keyed patch、
`deleteSurface` 清理。拒绝时界面可见原因且 surface 保持上一条合法状态。
