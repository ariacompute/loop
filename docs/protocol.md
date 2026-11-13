# 协议（最小子集）

本 PoC 只实现跑通闭环所需的最小子集，所有契约都以「强校验 + 白名单」为前提。

## 1. A2UI Transport 消息

```jsonc
{
  "version": "0.1",
  "seq": 3,                    // 严格递增，客户端拒绝回退/重复
  "op": "create",              // create | update | delete
  "components": [
    { "id": "root", "kind": "Card", "props": { "title": "..." }, "children": ["t1"] },
    { "id": "t1", "kind": "Text", "props": { "text": "...", "tone": "info" } }
  ],
  "data": {}                   // 可选，只允许标量/字符串数组
}
```

### 组件白名单

| kind | 允许的 props |
| --- | --- |
| `Card` | `title`(≤120) `subtitle`(≤240) `tone` |
| `Text` | `text`(≤2000) `variant` `tone` |
| `Button` | `label`(≤60) `action`(小写 token) `disabled` |
| `Input` | `label` `placeholder` `value` `name` `inputType` |
| `List` | `items`(≤50，字符串≤200) `ordered` |

`tone` ∈ neutral/info/success/warning/danger；`variant` ∈ body/caption/heading；
`inputType` ∈ text/number/password/email。

### 校验规则

- `extra="forbid"`：消息、组件、props 出现任何额外字段直接拒绝。
- 组件 `id` 必须匹配 `^[A-Za-z][A-Za-z0-9_-]{0,63}$`，同一消息内唯一。
- `children` 引用的组件必须已存在或在本消息中声明，且不能自引用。
- `seq` 必须严格大于上一条；乱序返回 `SEQ_INVALID`。
- `create` 不允许重复 id；`update`/`delete` 目标必须存在。
- `Button.action` 只允许小写字母/数字/`:_-.`，防止 `javascript:` 之类载荷。
- 渲染端只把字符串当文本节点，绝不 `eval` / `dangerouslySetInnerHTML`。

### 错误码

| code | 含义 |
| --- | --- |
| `SCHEMA_INVALID` | 字段非法、超长、额外字段、悬空引用 |
| `UNKNOWN_COMPONENT` | `kind` 不在白名单 |
| `SEQ_INVALID` | 序号非递增 |

## 2. SSE 事件

| event | data |
| --- | --- |
| `a2ui.create` / `a2ui.update` / `a2ui.delete` | `A2UIMessage` |
| `audit` | `AuditEvent` |
| `tick` | `{ "ts": 1700000000.0 }`（20s 心跳） |
| `error` | `{ "code", "message", "detail" }` |
| `done` | `{ "ok": bool, "reason_code"?: string }` |

## 3. A2A Agent Card

```jsonc
{
  "name": "loop-specialist",
  "description": "经隧道携令牌调用 MCP 资源",
  "version": "0.1.0",
  "endpoint": "loop://specialist",
  "capabilities": { "streaming": false, "a2a": true },
  "required_scopes": ["mcp:read", "mcp:write"],
  "skills": [
    { "id": "read_metrics", "name": "读取指标", "required_scope": "mcp:read" },
    { "id": "write_note",  "name": "写入备注", "required_scope": "mcp:write" }
  ]
}
```

编排器只能委派 `skills` 中**显式声明**的 skill；否则 `CAPABILITY_DENIED`。

## 4. MCP JSON-RPC

请求：

```jsonc
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": { "name": "loop.read_metrics", "arguments": {} }
}
```

必须携带：

```
Authorization: Bearer <access_token>
X-Loop-Peer-Key: <peer public key>
X-Loop-Tunnel-Token: <单机 PoC 的隧道本地令牌>
```

成功：`result.structuredContent` 为工具返回值。
失败：`error.data.reason_code` ∈ `NO_PEER | PEER_NOT_ALLOWED | NO_TOKEN |
BAD_SIGNATURE | TOKEN_EXPIRED | WRONG_ISSUER | WRONG_AUDIENCE | SCOPE_DENIED |
TOKEN_REVOKED`。

工具分级：`loop.read_metrics` → `mcp:read`；`loop.write_note` → `mcp:write`。

## 5. A2UI Python 包降级判定

`scripts/bootstrap.sh` 会执行 `uv pip install --dry-run a2ui-core a2ui-agent-sdk` 并写入
`artifacts/a2ui-probe.txt`：

- **可安装**：可优先使用官方包（本 PoC 仍保留内置生成器以保持确定性）。
- **不可安装**：使用 `src/loop/a2ui/` 的最小 Transport 子集。

无论哪条路径，以下四条硬约束不变：

1. UI 是**数据**，不是代码；
2. schema 强校验，额外字段拒绝；
3. 组件与属性必须命中白名单；
4. 渲染端零代码执行。

## 6. 审计事件

```jsonc
{
  "ts": "2026-11-13T08:00:00.000+00:00",
  "seq": 12,
  "layer": "mcp",              // network | auth | a2a | a2ui | mcp
  "action": "guard_check",     // tunnel_start | token_verify | delegate | render | guard_check ...
  "decision": "deny",          // allow | deny
  "subject": "peer:sha256:ab12cd34",
  "reason_code": "SCOPE_DENIED",
  "detail": { "network_gate": true, "auth_gate": false, "required_scope": "mcp:write" }
}
```

落盘：`artifacts/audit.jsonl`（可被 `LOOP_AUDIT_PATH` 覆盖）。

## 7. 宿主 HTTP 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/login` | `dev` 模式直接签发；`keycloak` 模式 302 到授权端点（PKCE + state + nonce） |
| `GET` | `/callback` | 校验 state、换 token、本地验签后写入 HttpOnly `loop_session` |
| `GET` | `/api/status` | 授权态（含脱敏 token 指纹）、隧道态、四层健康、AgentCard |
| `GET` | `/api/audit?limit=120` | 审计环形缓冲尾部，供审计页时间线只读展示 |
| `POST` | `/api/intent` | 发起一轮编排，返回 `{ stream_id, stream_url }` |
| `POST` | `/api/events` | 界面交互回传（`action` / `value`），返回新的 `stream_id` |
| `GET` | `/api/stream/{id}` | SSE：`a2ui.*` / `audit` / `tick` / `error` / `done` |
| `POST` | `/api/revoke` | 撤销当前令牌（写本地 jti 拒绝表 + 调 Keycloak revoke） |
| `POST` | `/api/peers/remove` | 把 agent peer 移出白名单，验证网络门单独失效 |
| `POST` | `/api/logout` | 丢弃本地会话（不撤销令牌） |
| `GET` | `/api/catalog`、`/api/cards` | 组件白名单与 AgentCard 快照，便于调试与文档对齐 |

`/api/status` 只会暴露 `token:sha256:xxxxxxxx`、`peer:sha256:xxxxxxxx` 形式的指纹，
不会返回令牌或公钥明文。

### 客户端应用规则（`web/src/a2ui/transport.ts`）

前端持有一份与 `a2ui/catalog.py` 对齐的白名单，并在写入状态**之前**逐条校验：

- `version` 必须为 `0.1`，`op` ∈ create/update/delete，组件数组非空；
- 组件 `id` 匹配同一正则，`kind` 必须命中白名单；
- props 出现白名单外字段 → 整条消息拒绝（不部分应用）；
- `children` 引用必须已存在或同消息内声明；
- `seq` 严格递增，回退即报错；
- `create` 目标不得已存在，`update` 目标必须存在。

拒绝时界面显示原因并**不改变**当前 surface，避免半渲染的不可信状态。
