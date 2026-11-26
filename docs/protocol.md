# 协议（AG-UI 1.0 + A2UI 1.0 + A2A/MCP 子集）

`loop` 的四层交互由三个开放协议承载：

- **AG-UI 1.0**：Agent 运行时与前端之间的标准事件流；
- **A2UI 1.0**：Agent 生成的用户界面描述、catalog、表达式与渲染；
- **A2A / MCP**：Agent 间能力发现与委派、Agent 到资源的工具/上下文访问。

旧的自定义 `a2ui.*` / `audit` / `tick` / `done` SSE 事件已经移除。

## 1. AG-UI 1.0 传输

### HTTP/SSE 绑定

前端以 `@ag-ui/client` 的 `HttpAgent` 向 `POST /api/agui/run` 发送 `RunAgentInput`；
后端以 `ag_ui.encoder.EventEncoder` 输出标准 SSE（`data:` 行内为 AG-UI 事件 JSON）。

```json
{
  "threadId": "demo-thread",
  "runId": "demo-1",
  "messages": [{ "id": "u1", "role": "user", "content": "Collect one resource metric" }],
  "forwardedProps": { "intent": "Collect one resource metric" }
}
```

UI action 通过新一轮 `RunAgentInput.forwardedProps` 回传，不经过旧的 `/api/events`：

```json
{
  "threadId": "demo-thread",
  "runId": "demo-2",
  "messages": [{ "id": "u2", "role": "user", "content": "UI action" }],
  "forwardedProps": {
    "action": "loop:refresh",
    "surfaceId": "main",
    "value": "collect metrics",
    "context": { "value": "collect metrics" }
  }
}
```

### 事件族

| 事件族 | 代表事件 | loop 中的用途 |
| --- | --- | --- |
| run | `RUN_STARTED` / `RUN_FINISHED` / `RUN_ERROR` | 开始、完成、失败 |
| steps | `STEP_STARTED` / `STEP_FINISHED` | orchestrator / delegate 阶段 |
| text | `TEXT_MESSAGE_START/CONTENT/END` | 给用户的结果摘要 |
| tool | `TOOL_CALL_START/ARGS/END/RESULT` | MCP 工具调用与结果 |
| state | `STATE_SNAPSHOT` / `STATE_DELTA` / `ACTIVITY_SNAPSHOT` | 双门状态与活动状态 |
| reasoning | `REASONING_START` / `REASONING_MESSAGE_*` / `REASONING_END` | 能力选择解释 |
| subagent | `SUBAGENT_STARTED` / `SUBAGENT_FINISHED` / `SUBAGENT_ERROR` | A2A 专家委派 |
| custom | `loop:a2ui` / `loop:audit` / `loop:done` | A2UI 消息、脱敏审计、结果码 |

`loop:a2ui` 的载荷是 `{ "messages": <A2UI 1.0 messages> }`；
`loop:audit` 是 `{ "records": <AuditRecord[]> }`；
`loop:done` 是 `{ "ok": bool, "reason_code": str, "messages": int }`。

事件顺序约束：`CUSTOM(loop:audit)` 必须先于终态事件发出；`RUN_FINISHED` 或 `RUN_ERROR`
必须是流的最后一个事件。官方 client 在收到终态事件后会拒绝后续 `CUSTOM`。

## 2. A2UI 1.0 消息与 catalog

后端由 `a2ui-core` / `a2ui-agent-sdk` 生成并校验消息，前端由
`@a2ui/web_core` / `@a2ui/react` 消费；不再有 loop 自实现的 `seq`、镜像白名单、
`extra="forbid"` schema 或受限 binding。

### wire 形态

```json
{
  "version": "1.0",
  "createSurface": {
    "surfaceId": "main",
    "catalogId": "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json",
    "sendDataModel": true,
    "dataModel": { "workflow": { "intent": "Collect one resource metric" } },
    "components": [
      { "id": "root", "component": "Card", "child": "root__column_1" }
    ]
  }
}
```

### 官方表达式

A2UI 1.0 使用数据绑定与函数调用 AST：

```json
{ "@path": "/workflow/intent" }
{ "@call": "formatString", "args": { "value": { "@path": "/workflow/summary" } } }
```

表达式由官方 core 求值；loop 只限制 payload 大小、节点数、深度和危险键，
不再禁止表达式本身。危险键包括 `__proto__` / `constructor` / `prototype` /
`__class__` / `__dict__`；越界即整条消息拒绝。

### 宿主 catalog

- 官方 BasicCatalog v1：`Card` / `Column` / `Text` / `Button` / `TextField` /
  `List` / `Tabs` / `Divider` 等；
- 官方 MCP catalog：`McpApp`、`callMcpTool` 及数据整形函数；
- 前端在 `web/src/a2ui/catalog.tsx` 将两者合并为宿主 catalog，并注册 web components；
- 组件 schema、属性校验、表达式求值由官方 core 负责；
- 组件 ID 必须是 UAX #31 兼容标识符。宿主边界采用 ASCII 安全子集
  `^[A-Za-z_][A-Za-z0-9_]*$`，因为浏览器端 web-core 会比 Python core 更严格地拒绝
  `flow-status` 这类带连字符的 ID。

## 3. MCP Apps + A2UI catalog

`loop.read_metrics` 的 JSON-RPC 结果内嵌 `a2uiMessages`；MCP catalog 可从
tool result、UI resource 或 `application/a2ui+json` 资源中提取 A2UI 消息并交给
web-core 渲染。

浏览器不直接持有 peer key / tunnel token。`web/src/a2ui/catalog.tsx` 配置的 MCP
客户端把 `listTools` / `readResource` / `tools/call` 代理到 `POST /api/mcp/call`，
服务端仍调用唯一的 `loop.mcp.guard.Guard.verify_request` 做双门判定。
`tools/list`、`resources/read`、`tools/call` 三个方法统一从 `mcp/server.py:TOOLS`
读取描述与 scope，并在返回任何内容前完成双门判定；未知 URI/工具返回 `MCP_METHOD_INVALID`。

三闸口触发时发 `CUSTOM(loop:gate)`，value 含
`{gate, passed, reason_code, task_id}`；`task_id` 即 AG-UI `run_id`。
浏览器用 `POST /api/gates/{task_id}/decision`（JSON：`gate`、`approved`）回写决定，
服务端校验会话主体与 pending gate 绑定；未决定 / 超时 / 跨主体回写均为 `GATE_REQUIRED`。

## 4. A2A Agent Card

编排器只能委派 AgentCard `skills` 中显式声明的 skill；否则返回 `CAPABILITY_DENIED`。
委派过程通过 `SUBAGENT_STARTED` / `SUBAGENT_FINISHED` / `SUBAGENT_ERROR` 与 reasoning 事件呈现。
三类子代理事件必须复用同一个 `subagent_run_id`，否则官方 client 会拒绝该事件流。

## 5. MCP JSON-RPC

独立端口 9100，方法 `tools/list` / `tools/call`。工具：

| tool | scope |
| --- | --- |
| `loop.read_metrics` | `mcp:read` |
| `loop.write_note` | `mcp:write` |

必须携带 `Authorization`、`X-Loop-Peer-Key`、`X-Loop-Tunnel-Token`；
失败只返回 `error.data.reason_code`，不泄露令牌细节。

## 6. 宿主 HTTP 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/agui/run` | AG-UI 1.0 run，返回标准 SSE |
| `POST` | `/api/mcp/call` | MCP catalog 浏览器代理（服务端双门） |
| `GET` | `/api/catalog` | A2UI 1.0 catalog 与 AG-UI 1.0 事件摘要 |
| `GET` | `/api/status` | 公开状态 + `ops` 态势指标（大屏数据源） |
| `GET` | `/api/audit` / `/api/cards` / `/api/cards.merged` | 审计、AgentCard、插件合并后的 Card（需会话） |
| `POST` | `/api/gates/{task_id}/decision` | 人工闸口审批回写（需会话，按主体绑定） |
| `GET` | `/login` / `/callback` | OAuth 授权入口与回调 |
| `POST` | `/api/revoke` / `/api/peers/remove` / `/api/logout` | 撤销、移除白名单、登出 |
| `GET` | `/api/harness/status` | 子系统开关、provider、k、版本列表、当前版本、经验条数 |
| `GET` | `/api/harness/versions` / `/api/harness/versions/{version}` | 版本列表 / 单版本 8 组件快照 |
| `GET` | `/api/harness/experience?category=` | 经验库条目（按类别 + general 检索） |
| `GET` | `/api/harness/runs/{run_id}` | 完整优化运行记录（每轮 base/candidate/composed 证据） |
| `POST` | `/api/harness/optimize` | 触发优化；需会话；body 见下 |
| `POST` | `/api/harness/versions/{version}/promote` | 人工提升当前版本；需会话 |

`POST /api/harness/optimize` 请求体：`task_id`、`category`、`samples:[{id,expected,context?}]`，
可选 `k`(1–5)、`mode`(parallel|serial)、`rounds`、`threshold`、`min_valid_ratio`、
`max_metric_drop`、`max_concurrency`、`auto_approve`。响应为 `OptimizationRun.to_dict()`。

执行证据（`ExecutionEvidence.to_dict()`）字段：`precision` / `recall` / `f1` /
`valid_samples` / `total_samples` / `disagreements[{sample_id,expected,predicted,reasoning,kind}]` /
`trace`；`kind` 为 `miss` / `false_positive` / `format`。响应不回传 harness 之外的凭据或 token。

`/api/intent`、`/api/events`、`/api/stream/{id}` 已删除，不是兼容别名。

## 7. 审计

审计字段不变：`ts / seq / layer / action / decision / subject / reason_code / detail`。
A2UI 相关 `render` 事件只记录消息数量、surface、source 与 version；
MCP catalog 相关事件只记录工具名、scope 与判定码，不记录绑定值或凭据。
