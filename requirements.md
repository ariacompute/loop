# requirements.md — loop（Agent OAuth + tailcat + A2A + A2UI 端到端安全 PoC）

> 功能边界 / 四层契约 / 双门不变量 / 接口与错误码 / 非功能约束 / 验收标准。
> 当前实现对应 **M1（四层闭环）已全部落地**，逐项实施记录见 `task.md`。
>
> 渐进式披露：协议细节见 `docs/protocol.md`，安全模型见 `docs/security.md`，
> 启动与排错见 `docs/runbook.md`，前端规则见 `docs/web-guidance.md`。
> 本文件只固定「必须成立」的契约，不复述实现细节。

## 1. 功能边界

### 1.1 范围内

- **授权层**：OIDC Authorization Code + PKCE（S256）+ `state` / `nonce` + 显式 scope；
  支持 Keycloak 容器与进程内 `dev` 两种模式，两种模式的验签、scope、撤销判定完全一致。
- **网络层**：以 tailcat 为唯一网络底座，`tc...` 地址带外交付、`serve --allow=<nodekey>`
  白名单由 tailcat 在 WireGuard 握手阶段执行；PSK 由 tailcat 生成并编码进地址，真实模式不要求外部 PSK 环境变量有值，
  二进制固定为 v0.8.0 并双重校验 sha256；缺失或版本不匹配时**硬错误**，除非显式允许不安全回环。
- **编排层**：AgentCard 能力发现 → 按意图选择已声明 skill → 委派专家 Agent →
  聚合结果；未声明能力返回 `CAPABILITY_DENIED`。
- **传输层**：AG-UI 1.0 完整运行时（`RunAgentInput` + run/steps/text/tool/state/reasoning/
  activity/subagent/custom 事件族 + 官方 client SDK），HTTP/SSE 绑定，不保留自定义 SSE 事件。
- **呈现层**：A2UI 1.0 官方 core / catalog / expression / React renderer 为硬依赖；官方
  `BasicCatalog` 与 MCP catalog 定义组件/函数白名单，官方 core 负责数据绑定与表达式求值；
  loop 只保留 payload 规模、危险键、脱敏审计与宿主 widget 注册边界。
- **资源层**：MCP JSON-RPC 只读工具，所有调用经过唯一双门判定；写操作需 `mcp:write`（默认不授予）。
  工具结果与 UI resource 可携带 A2UI 1.0 消息，经 MCP catalog 在前端渲染。
- **存储层**：以 `LOOP_STORAGE_BACKEND` 显式选择 `memory`（默认）/ `postgres` / `agentmem`；
  默认内存路径保持离线零依赖。结构化状态经 `contracts.storage` SPI 访问，`postgres` 以
  OAuth `sub` 做 RLS 行隔离、`agentmem` 经 HTTP `/v1` 用独立 Bearer 代理 Knowledge/Graph/RAG，
  双门判定仍在 `mcp.guard`，RLS 不替代双门。
- **控制台**：链路控制台 + 授权与审计双页，展示四层状态、双门矩阵（徽标反映最近一次判定结果）、脱敏事件流，
  支持撤销令牌、移除白名单对端、登出。
- **工程交付**：`make` 一键启停、API 级冒烟、Playwright E2E、自动截图（PNG，输出到
  `screenshots/en/`）、容器镜像、CI 门禁、中英文档与发布说明。
- **前端指南**：以 `GoogleChrome/modern-web-guidance` 作为 `web/` 的唯一权威指南
  （遥测关闭、离线检索、`.mwgrc` 门控实验特性），并据此采用原生
  `dialog` / `popover` / View Transitions / `content-visibility` 等平台能力。
- **前端渲染检查**：以 [Impeccable](https://www.impeccable.style)（`npx impeccable detect`）
  作为 `web/` 的渲染质量与可访问性检查器，与 mwg 互补：扫描源码与真实渲染页面，识别对比度、
  溢出、触控目标过小与品牌漂移；`web/DESIGN.md` 与 `web/.impeccable/config.json` 把
  高密度深色仪表盘（品牌青/紫、辉光、画布网格、嵌套卡片、10–11px 功能标签）登记为
  设计系统契约，使检查只报真实缺陷。

### 1.2 范围外（明确不做）

- 消息队列 / 服务发现：会话、PKCE 暂存、撤销表仍为进程内内存；结构化状态可选落 PostgreSQL
  或代理到 agentmem，但不引入队列或分布式会话。
- 生产级 OAuth 加固：无 DPoP、无 token binding、无分布式撤销广播。
- 生产级网络：不接自建 DERP、不做多机部署，单机用本地端口模拟两端。
- 任意代码执行、插件化渲染、富文本 / HTML 注入。

## 2. 四层契约

### 2.1 授权层

| 项 | 契约 |
| --- | --- |
| 授权端点 | `${LOOP_KC_URL}/realms/${LOOP_KC_REALM}/protocol/openid-connect/{auth,token,revoke,certs}` |
| 客户端 | `loop-agent`，public client，PKCE `S256`，`consentRequired=true` |
| scope | 默认只申请 `mcp:read`；`mcp:write` 需显式加入 `LOOP_OAUTH_SCOPES` |
| 令牌 TTL | Keycloak `accessTokenLifespan=300`；dev 模式默认 300s |
| 会话 | HttpOnly Cookie `loop_session`，服务端内存态，暂存 TTL 600s |
| 校验项 | 签名（JWKS）、`iss`、`aud`、`exp`/`iat`、scope、`jti` 撤销表 |
| JWKS 缓存 | TTL 300s，`kid` 未命中时强制刷新一次（支持轮换） |
| 撤销 | 本地 `jti` 拒绝表 + 调用 Keycloak revoke；撤销后同令牌立即失效 |

`dev` 模式使用进程内随机 HS256 密钥（`kid=loop-dev-key`），重启即失效；
它只替换签发方，**不放松**验签、scope 与撤销语义。

### 2.2 网络层

| 项 | 契约 |
| --- | --- |
| 二进制定位 | `LOOP_TAILCAT_BIN`（默认 `./bin/tailcat`），`LOOP_TAILCAT_REF=v0.8.0`，由 `scripts/fetch-tailcat.sh` 双重 sha256 校验 |
| 版本门禁 | `LOOP_TAILCAT_VERSION_PREFIX=v0.8.0` 必须命中实际版本，否则 `TAILCAT_VERSION_MISMATCH` |
| 白名单 | `LOOP_ALLOWED_PEERS_FILE` 一行一个 `nodekey:<64 hex>`；`tailcat serve --allow=<逗号分隔>` 在握手阶段拒绝非白名单 nodekey；运行期移除对端即重建 serve 并由 `mcp.guard` 拒绝 |
| PID 文件 | `LOOP_TAILCAT_PID_FILE`（默认 `./artifacts/tailcat.pid`，0600）记录本栈 tailcat 子进程的 `pid:<starttime>`；`make down` 读取同一变量或 `.env` 中的同名键，按令牌 / 可执行文件或父子范围 / 命令行三重校验后才回收，PID 复用不误杀外部进程 |
| PSK | 只保存环境变量名（`LOOP_PSK_ENV`），值不入配置对象、不入日志；真实 PSK 由 tailcat 编码进 `tc...` 地址，该变量仅在显式提供值时兼容注入，缺失不再阻止启动 |
| 隧道令牌 | 单机 PoC 由 MCP 侧额外校验 `X-Loop-Tunnel-Token`，证明请求来自隧道网关（不参与双门判定） |
| 降级 | 缺失二进制且 `LOOP_ALLOW_INSECURE_TUNNEL=1` 时使用进程内回环代理，`e2e_encrypted=false` |
| 状态 | `/api/status.network` 暴露 `mode`、`ready`、`local_endpoint`、`allowed_peers`、`e2e_encrypted`、`rebuild_error`（白名单重建失败时的可恢复状态） |

### 2.3 编排层

- AgentCard 是**唯一能力凭据**：`name`、`version`、`endpoint`、`capabilities`、
  `required_scopes`、`skills[{id, name, required_scope}]`。
- 编排器只能委派 Card 显式声明的 skill；未命中 → `CAPABILITY_DENIED`，
  并通过 AG-UI `CUSTOM(loop:a2ui)` 与 `RUN_FINISHED/CUSTOM(loop:done)` 告知前端。
- 专家 Agent 调用资源时必须携带 `Authorization`、`X-Loop-Peer-Key`、`X-Loop-Tunnel-Token`。
- 委派动作的授权由能力白名单约束，不额外做 token scope 判定；
  控制台展示的 `a2a:invoke` 是解释性条目，不是可申请 scope。

### 2.4 呈现层

A2UI 1.0 的 wire、组件 schema、catalog、数据绑定和表达式求值全部来自官方包；
后端以 `a2ui-core` / `a2ui-agent-sdk` 生成与校验，前端以 `@a2ui/web_core` /
`@a2ui/react` 维护 surface 状态并渲染。loop 的宿主边界（`src/loop/a2ui/catalog.py`
与 `security.py`）只负责：

- 固定官方协议版本 `1.0` 与官方 basic catalog ID；
- 注册 MCP catalog（`McpApp` + `callMcpTool`）并允许工具结果携带 A2UI 消息；
- 单消息 ≤256KB、≤40 组件、≤400 数据节点、JSON Pointer ≤12 段、字符串 ≤2000 字符；
- 禁止 `__proto__` / `constructor` / `prototype` / `__class__` / `__dict__` 等危险键；
- 审计只记录消息数量、surface、来源与判定码，不记录绑定值或凭据。

官方 core 支持 `{"@path": ...}` 与 `{"@call": ...}` 表达式；loop 不再自建 binding，
也不再维护前端镜像白名单。渲染端仍只允许字符串进入文本节点，禁止
`eval` / `new Function` / `dangerouslySetInnerHTML` / `innerHTML` 拼接；
官方 renderer 按组件 id 订阅节点状态，避免整树重建。

### 2.5 存储层

| 项 | 契约 |
| --- | --- |
| 后端选择 | `LOOP_STORAGE_BACKEND=memory\|postgres\|agentmem`，默认 `memory`；未知值启动即 `CONFIG_INVALID` |
| SPI | `KnowledgeStore` / `GraphStore` / `EventSource` / `Notifier` 打包为 `StorageBundle`；组件只依赖 Protocol |
| 装配点 | `contracts/backends.build_storage(settings, subject, ...)` 唯一工厂；`runtime` 一处调用，默认内存零改动 |
| PostgreSQL | `LOOP_PG_DSN_ENV` 只存变量名；短事务内参数化 `SET LOCAL app.subject = %s`；迁移 `migrations/*.sql` 幂等 |
| RLS | 策略用 `current_setting('app.subject', true)` 过滤；主体来自 OAuth `sub`（请求期注入 `current_subject`） |
| 连接角色 | `LOOP_PG_DSN_ENV` 指向的 DSN 必须是非 superuser、无 `BYPASSRLS` 的普通应用角色；DDL 可用管理员连接，但跨主体隔离断言不得用管理员身份自证；`FORCE ROW LEVEL SECURITY` 对 superuser 无效 |
| agentmem | `LOOP_AGENTMEM_BASE_URL` + `LOOP_AGENTMEM_TOKEN_ENV`（独立 Bearer，非用户令牌）；`POST /v1/knowledge`、`GET /v1/knowledge`、`POST /v1/query`；超时 `LOOP_AGENTMEM_TIMEOUT`、top_k ≤100 |
| Graph | agentmem 无独立 Graph REST，用 `/v1/query` 的 RAG 结果投影为 `Edge(relation="related_to")`，`GraphStore` 接口不变 |
| 错误语义 | 401/404/5xx/超时/坏 JSON 统一映射为受控 `LoopError`（`AGENTMEM_UNAVAILABLE` / `PG_UNAVAILABLE`），fail-closed，不透传 stderr/DSN/token |
| 健康 | `layer_health()["contracts"]["storage"]` 暴露 `backend`（不暴露凭据）；`/api/status` 仅给脱敏摘要 |

存储层只读结构化状态；任何资源访问仍必须过 `Guard.verify_request`，存储后端不引入第二套授权逻辑。

### 2.6 外部系统集成（adapter）

| 项 | 契约 |
| --- | --- |
| 四类 kind | `compute` / `monitor` / `ticket` / `notify`（`ADAPTER_KINDS`）；清单 `AdapterSpec.kind` 只接受这四类，`fallback` 只能为 `mock` |
| 默认离线 | URL 环境变量未设置时 `dispatch()` 返回确定性 mock（`provider=mock`），不读 token、不开 socket |
| 出口白名单 | `LOOP_EGRESS_ALLOWED_HOSTS`（逗号分隔裸主机名）；配置 URL 但白名单为空启动即 `CONFIG_INVALID`；URL 主机名未命中即 `EGRESS_DENIED` |
| URL 约束 | 只接受 `http(s)` 绝对 URL；禁止 URL 内嵌 `user:pass`；违规即 `ADAPTER_CONFIG_INVALID` |
| 凭据 | 每类独立 `LOOP_INT_*_TOKEN`（Bearer），仅运行时读取；绝不转发用户 OAuth 令牌；配置对象只存 env 名 |
| HTTP | `httpx` 可注入 transport；超时 `LOOP_ADAPTER_TIMEOUT`；`intent` 截断至 120 字符 |
| 错误语义 | 401/404/5xx、超时、传输失败、非法/非 dict JSON 统一 `ADAPTER_UNAVAILABLE`；空 Bearer `ADAPTER_CONFIG_INVALID`；错误红化，不透传 URL/token/stderr |
| 插件装配 | 样例包 `plugins/ext-integrations/` + `src/loop/verticals/integrations/`；仅 `LOOP_PLUGIN_PACK=integrations` 时 `install(runtime)`，默认注册数不变 |
| 双门边界 | 出口调用不获得资源权限；资源访问唯一判定仍是 `mcp.guard.Guard.verify_request` |
| 健康 | `layer_health()["adapters"]` 仅暴露 kind 数与白名单主机数，不含 URL / Bearer 明文 |

## 3. 双门安全不变量

```
allowed = network_gate AND auth_gate
network_gate = peer_pubkey ∈ allowlist
auth_gate    = 签名有效 ∧ iss/aud 正确 ∧ 未过期 ∧ 未撤销 ∧ scope 命中
```

- 唯一判定入口：`loop.mcp.guard.Guard.verify_request(peer_pubkey, bearer_token, required_scope)`；
  其他模块不得另起分支重写该逻辑。
- **Fail-Closed**：缺 peer、缺 token、scope 不足、已撤销、签名错误、iss/aud 错误
  一律拒绝，且拒绝结果同样写审计。
- 四象限（对应 `tests/test_guard.py`）：

| token \ peer | 白名单内 | 白名单外 |
| --- | --- | --- |
| 合法且含 scope | 放行 | `PEER_NOT_ALLOWED` |
| 缺失 / 过期 / 撤销 / scope 不足 | `NO_TOKEN` / `TOKEN_EXPIRED` / `TOKEN_REVOKED` / `SCOPE_DENIED` | 先判网络门，`PEER_NOT_ALLOWED` |

- 网络门先于授权门判定：不在白名单的 peer 拿不到「令牌是否有效」的信息。

## 4. 接口契约

### 4.1 宿主 HTTP（`src/loop/app.py`）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/healthz` | 四层健康聚合，`ok` 为各层 `ok` 的 AND |
| `GET` | `/api/status` | 授权态（脱敏指纹）、网络态、四层健康、两份 AgentCard、存储后端摘要（`storage.backend`，无凭据） |
| `GET` | `/api/catalog` | A2UI 1.0 catalog 与 AG-UI 1.0 事件摘要 |
| `GET` | `/api/audit?limit=` | 审计环形缓冲尾部（1–300 条） |
| `GET` | `/api/cards` | 编排器 / 专家 AgentCard |
| `GET` | `/login` | `dev` 直接签发；`keycloak` 302 至授权端点 |
| `GET` | `/callback` | 校验 state、换 token、本地验签后写 Cookie |
| `POST` | `/api/revoke` | 撤销当前令牌（本地 + Keycloak） |
| `POST` | `/api/peers/remove` | 移除 agent peer，验证网络门单独失效 |
| `POST` | `/api/logout` | 丢弃本地会话 |
| `POST` | `/api/agui/run` | AG-UI 1.0 `RunAgentInput` → HTTP/SSE 官方事件流 |
| `POST` | `/api/mcp/call` | MCP catalog 的浏览器代理；工具调用在服务端经双门判定 |
| `POST` | `/api/gates/{task_id}/decision` | 人工闸口决策；`task_id` 服务端生成、仅会话主体可提交，决策写审计 |

### 4.2 MCP JSON-RPC（独立端口 9100）

- 方法：`tools/list`、`tools/call`；工具：`loop.read_metrics`（`mcp:read`）、
  `loop.write_note`（`mcp:write`）。
- 必须携带三个头：`Authorization: Bearer`、`X-Loop-Peer-Key`、`X-Loop-Tunnel-Token`。
- `tools/list` 与每次 `tools/call` 都独立过双门；失败返回 `error.data.reason_code`，不泄露令牌细节。
- `loop.read_metrics` 结果内嵌 A2UI 1.0 消息，供 MCP catalog 渲染。

### 4.3 AG-UI 1.0 事件

| 事件族 | 代表事件 | 用途 |
| --- | --- | --- |
| run | `RUN_STARTED` / `RUN_FINISHED` / `RUN_ERROR` | 运行生命周期 |
| steps | `STEP_STARTED` / `STEP_FINISHED` | 编排阶段进度 |
| text | `TEXT_MESSAGE_START/CONTENT/END` | 给用户的结果摘要 |
| tool | `TOOL_CALL_START/ARGS/END/RESULT` | MCP 工具调用与结果 |
| state | `STATE_SNAPSHOT` / `STATE_DELTA` / `ACTIVITY_SNAPSHOT` | 双门状态与活动状态 |
| reasoning | `REASONING_START` / `REASONING_MESSAGE_*` / `REASONING_END` | 能力选择与决策解释 |
| subagent | `SUBAGENT_STARTED` / `SUBAGENT_FINISHED` / `SUBAGENT_ERROR` | A2A 专家委派 |
| custom | `loop:a2ui` / `loop:audit` / `loop:gate` / `loop:done` | A2UI 1.0 消息、脱敏审计、人工闸口状态与结果码 |

A2UI 消息作为 `CUSTOM(loop:a2ui)` 的 `value.messages` 承载，由 `@ag-ui/client`
订阅后交给 `@a2ui/web_core` 处理。

## 5. 错误码与降级

| code | 触发点 |
| --- | --- |
| `NO_PEER` / `PEER_NOT_ALLOWED` | 网络门 |
| `NO_TOKEN` / `BAD_SIGNATURE` / `TOKEN_EXPIRED` | 授权门 |
| `WRONG_ISSUER` / `WRONG_AUDIENCE` | 授权门 |
| `SCOPE_DENIED` / `TOKEN_REVOKED` | 授权门 |
| `NONCE_MISMATCH` | OIDC ID token 缺 nonce / nonce 不匹配 / `sub` 与 access token 不一致 |
| `CAPABILITY_DENIED` | AgentCard 未声明 skill 或技能所需 scope 不在卡的能力集 |
| `GATE_REQUIRED` | 三闸口未获显式人工审批、超时或跨主体回写 |
| `SCHEMA_INVALID` / `UNKNOWN_COMPONENT` / `SEQ_INVALID` | A2UI 通用结构 / 组件 / 序列错误 |
| `A2UI_PAYLOAD_TOO_LARGE` / `A2UI_COMPONENT_LIMIT` / `A2UI_UNSAFE_KEY` / `A2UI_UNKNOWN_COMPONENT` | A2UI 宿主边界细分（字节/组件数/危险键/未知组件） |
| `TAILCAT_MISSING` / `TAILCAT_VERSION_MISMATCH` | 网络层启动 |
| `BAD_ADDRESS` / `INTERNAL_ERROR` | tailcat 地址解析 / MCP 工具执行兜底 |
| `AUTH_REJECTED` / `STATE_MISMATCH` / `NO_CODE` / `AUTH_BAD_RESPONSE` / `AUTH_UPSTREAM_ERROR` / `INVALID_TOKEN_RESPONSE` | OAuth/OIDC 授权码流程 |
| `MCP_METHOD_INVALID` / `MCP_BAD_RESPONSE` / `MCP_HTTP_ERROR` / `MCP_UNREACHABLE` / `MCP_ERROR` | MCP 代理与资源调用 |
| `GATE_PENDING` / `NO_GAIN` / `INTERNAL` | 闸口等待事件 / harness 无增益 / AG-UI 兜底 |
| `PLUGIN_RESULT_INVALID` | 插件 dispatch 结果违约或试图在闸口前发布答案 |
| `ADAPTER_UNKNOWN` | 未知外部系统 adapter kind |
| `CONFIG_INVALID` / `SESSION_MISSING` | 配置 / 会话（含未知 backend 或缺失凭据环境变量名、`LOOP_TOKEN_LEEWAY` 越界） |
| `PG_UNAVAILABLE` | PostgreSQL 连接 / 事务失败（错误红化） |
| `PG_MIGRATION_FAILED` | 迁移语句缺失或执行失败；只回传语句序号与 SQLSTATE，不透传 SQL/DSN |
| `AGENTMEM_UNAVAILABLE` | agentmem 401/404/5xx、超时、传输失败或非法 JSON（错误红化） |
| `ADAPTER_UNAVAILABLE` | 外部系统 401/404/5xx、超时、传输失败或非法 JSON（错误红化） |
| `EGRESS_DENIED` | 外部系统 URL 主机名不在出口白名单 |
| `ADAPTER_CONFIG_INVALID` | 未知 adapter kind、非法 URL/空 Bearer、非法清单 adapter 声明 |

降级只保留一条：无 tailcat 二进制 → `LOOP_ALLOW_INSECURE_TUNNEL=1` 回环代理，
状态标注 `e2e_encrypted=false`。A2UI 1.0 官方包与 AG-UI 1.0 官方包是硬依赖，
不再提供 wire 兼容自实现降级；依赖版本由 `uv.lock` 与 `web/package-lock.json` 固定。

## 6. 容器与发布契约

### 6.1 镜像

| 项 | 契约 |
| --- | --- |
| 构建 | 多阶段：`node:22-bookworm-slim` 跑 `npm ci` + `tsc --noEmit && vite build` → `python:3.12-slim` + `uv 0.13.7` 按 `uv.lock` 冻结安装 |
| 布局 | 保持 `/app/src/loop/...` 与 `/app/web/dist`，使 `app.py` 的 `parents[2]/web/dist` 静态挂载零改动生效 |
| 运行用户 | 非 root（uid 10001），`/app/.venv`、`/app/keys`、`/app/artifacts`、`/app/web` 归其所有 |
| 监听 | `LOOP_HOST` 宿主默认 `127.0.0.1`，镜像内 `0.0.0.0`；端口 8000（API + 静态前端）、9100（MCP，默认不对外映射） |
| 健康 | `HEALTHCHECK` 用 `urllib` 只判 HTTP 200；不安全隧道下 `/healthz` 的 `ok` 可为 `false`，不得据此判失败 |
| 预置 | `keys/allowed_peers.txt` 含 `peer-loop-agent-dev`；审计写 `/app/artifacts/audit.jsonl` |
| 安全姿态 | 不含 tailcat，显式 `LOOP_ALLOW_INSECURE_TUNNEL=1`，状态标注 `e2e_encrypted=false`；默认 `LOOP_AUTH_MODE=dev` |
| 恢复真实 E2E | 挂载 `/app/bin/tailcat` 并把 `LOOP_ALLOW_INSECURE_TUNNEL` 置 0；接 Keycloak 时覆盖 `LOOP_AUTH_MODE` / `LOOP_KC_URL` |
| 上下文 | `.dockerignore` 排除 `.git`、`.venv`、`web/node_modules`、`web/dist`、`keys`、`bin`、`artifacts`、`.mwg`、`.playwright-cli` |

### 6.2 发布

| 项 | 契约 |
| --- | --- |
| 触发 | `release: types: [published]`；`concurrency: release` + 取消在跑任务 |
| registry | DockerHub `<DOCKERHUB_USERNAME>/loop`、Quay.io `<quay-namespace>/loop`、GHCR `ghcr.io/ariacompute/loop` |
| tag | `<version>`（release tag 去 `v`）、`latest`、`sha-<7 位提交>`；tag 为空即拒绝发布 |
| 平台 | `linux/amd64,linux/arm64`（QEMU + Buildx）；元数据带 `source` / `version` / `revision` / `licenses` |
| 顺序 | 先 `load: true` 构建 amd64 → 起容器冒烟（`/healthz` 含 `layers`，首页含「Loop 安全智能体控制台」）→ 通过后才多架构 push |
| 凭据 | CI 不接触 secret；发布用 `DOCKERHUB_USERNAME` / `DOCKERHUB_TOKEN`、`QUAY_USERNAME` / `QUAY_TOKEN`，GHCR 用长期 PAT `ARIACOMPUTE_TOKEN`（需 `packages: write`） |

### 6.3 CI 门禁（`.github/workflows/ci.yml`）

| job | 内容 |
| --- | --- |
| `lint` | `uvx --from ruff==0.13.0 ruff check src tests scripts`（ruff 不进 dev extra，避免污染 `uv.lock`） |
| `backend` | `uv sync --frozen --extra dev` + `make test`（用例自带 dev 授权与不安全隧道夹具） |
| `coverage` | 独立 pytest + XML/HTML 报告 + `--cov-fail-under=100`，报告作为 artifact 上传 |
| `postgres` | PostgreSQL 18 service：pglast 解析迁移 SQL + 真库 `migrate()` + 跨主体 RLS 隔离 + 旧库复合主键升级 |
| `catalog-integrity` | `npm ci` 后比对 vendored `mcp_catalog.json` 与 `@a2ui/catalog-mcp` 官方包的 sha256 |
| `web` | Node 22 + `npm ci` + `npm run build` + 上传 `web/dist`；`mwg:scan` 为 advisory，不阻断 |
| `ops-screen` | Node 22 + `npm ci` + 独立大屏 `npm run build`（typecheck + Vite） |
| `e2e` | Playwright 浏览器流（34 项基线断言；`LOOP_PLUGIN_PACK=integrations` 时 35 项）；无浏览器默认 SKIP，`LOOP_E2E_STRICT=1` 转硬失败 |
| `e2e-keycloak` | 真 Keycloak 容器 + 浏览器登录/同意页 + 同一双门断言（36 项；插件包 37 项）；口令只写 gitignored `artifacts/keycloak-e2e.env`；STRICT 模式无浏览器/容器即失败 |
| `impeccable` | `make impeccable` 源码扫描；渲染扫描仍需 dev server + Chromium，留在本地 |
| `policy` | `keys/`、`bin/`、`artifacts/` 仅允许 `.gitkeep`；`.env`（模板除外）与 `*.pem`/`*.key` 不得入库；`web/src` 不得出现 `dangerouslySetInnerHTML`/`innerHTML`/`eval(`/`new Function`；必须命中官方 core 与 AG-UI 1.0 依赖锚点 |

CI 刻意不跑 `make demo` / `docker build`：前者断言已在 pytest 同路径覆盖，后者属 release 职责。
十一个并行 job 全部只读、不接触 secret。

## 7. 非功能约束

- **脱敏**：日志 / 审计 / 错误消息只出现 `token:sha256:xxxxxxxx`、`peer:sha256:xxxxxxxx`；
  禁止明文令牌、PSK、公钥、完整 `tc...` 地址、DSN、agentmem Bearer 与用户 PII。
  `AuditLog.record()` 是统一写入边界：递归脱敏 `detail` 中的 subject/jti/token/peer/psk/dsn
  等敏感键；`/api/status.auth.subject` 与 `/api/revoke.jti` 同样只返回哈希指纹。
- **默认无持久化**：进程重启即丢失会话、撤销表与 PKCE 暂存（内存后端）；审计只追加 JSONL
  （环形 800 条）。可选 `postgres`/`agentmem` 后端只持久化结构化状态，不迁移会话/令牌。
- **性能**：JWKS 与撤销表只读快照，避免每请求打授权服务；AG-UI HTTP/SSE 单长连接增量推送；
  官方 core 按组件节点订阅状态，避免整树重渲染。
- **前端硬约束**：零 `eval` / `dangerouslySetInnerHTML` / `innerHTML` 拼接；
  只有白名单组件、白名单属性会被渲染；e2e 选择器契约不可破坏。
- **前端指南契约**：写 `web/` 前先 `mwg:search` → `mwg:retrieve`，改完跑 `mwg:scan`
  （期望 0 findings）；实验特性（`.mwgrc` 双开）必须能力检测 + 渐进增强 + 同步回退，
  且不得让默认演示链路依赖需注册的 Origin Trial token。
- **渲染检查契约**：`make impeccable` 跑源码扫描（期望 `[]`），`make impeccable URL=<dev>`
  跑渲染扫描（期望 0 findings，需 dev server + Chromium）；`web/DESIGN.md` 与
  `web/.impeccable/config.json` 为设计系统契约，新增视觉/文案改动后两者均应保持干净。
- **可访问性与输入正确性**：原生模态不得手写 `role="dialog"` / 焦点陷阱 / `inert`；
  通知用 `popover` + `role="status"`；所有文本输入必须 IME 安全（表单隐式提交，
  禁止在 `keydown` 里直接拦截 Enter）；动效同时尊重系统 `prefers-reduced-motion`
  与手动开关。
- **前端工具链与降级**：Vite 8 需 Node ≥ 20.19；指南 CLI 需 Node ≥ 22，缺失时
  `scripts/mwg.sh` 只打印降级提示，**不得**阻断 `make setup` / `make build` / CI 的主链路。
- **依赖方向**：`config` 被只读；`mcp.guard` 是唯一双门实现；业务层不直接拼 tailcat 命令。
- **可重复**：`make up` / `down` 幂等；`make clean` 只删生成物（`web/dist`、`.mwg`、审计产物），
  `screenshots/` 下的 en/zh 快照作为 README 引用资源保留。

## 8. 验收标准

| 门禁 | 命令 | 期望 |
| --- | --- | --- |
| 静态检查 | `uvx --from ruff==0.13.0 ruff check src tests scripts` | 无告警 |
| 单元 + 集成 | `make test` | **546 passed，语句与分支覆盖率 100%**；含 AG-UI 事件/路由、A2UI 1.0 官方表达式、MCP Apps catalog、宿主边界、双门断言与生产后端（工厂 / PG fake / agentmem MockTransport）断言；其余四层（授权/网络/编排/资源）断言不变 |
| 指南接入 | `make web-guidance` | 依赖就绪、skill 落到 `.mwg/skills/`；Node < 22 时降级不失败 |
| 指南回扫 | `npm --prefix web run mwg:scan` | **0 findings** |
| 渲染检查 | `make impeccable`（源码）/ `make impeccable URL=<dev>`（渲染） | 源码 `[]`、渲染 0 findings |
| 构建 | `make build`（`tsc --noEmit && vite build`） | 通过，产物入 `web/dist` |
| API 冒烟 | `make demo` | **6 项断言**：授权、编排+双门+A2UI 1.0 多 surface 渲染（main/insights/mcp-tool）、越权拦截、撤销、网络门、健康 |
| 浏览器 E2E | `make e2e` | **34 项基线断言**：在原 29 项（控制台/授权/AG-UI 渲染/A2UI 多 surface 与 Tabs/双门 allow 与两类 deny/恢复/四象限/撤销失权、状态壳、审计对话框、composer 预设、平台 API、harness 闭环与脱敏）之外，补 `CAPABILITY_DENIED` 负例、`/api/cards.merged` 一致性、闸口审批未知任务与坏请求 fail-closed、匿名端点 401、插件卸载后技能即时失效；`LOOP_PLUGIN_PACK=integrations` 时追加人工审批正例（低置信度四要素定稿）为 35 项；`LOOP_E2E_AUTH_MODE=keycloak` 时经真实登录/同意页与后端 auth mode 校验为 36 项（插件包 37 项）；`LOOP_E2E_SCREEN_URL` 可达时追加 ops-screen smoke |
| 策略门禁 | `git ls-files -- keys bin artifacts \| grep -vE '(^\|/)\.gitkeep$'`、`grep -rnE 'dangerouslySetInnerHTML\|innerHTML\|eval\(\|new Function' web/src`、`grep -rq 'ag_ui' src/loop/agui`、`grep -rq 'a2ui.core' src/loop/a2ui` | 仅允许 `.gitkeep`，无其他越界文件、无注入面、命中官方 core 与 AG-UI 依赖锚点 |
| 镜像 | `docker build -t loop:dev .` → 起容器打 `/healthz` 与 `/` | `/healthz` 200 且含 `layers`；首页为控制台 |
| 发布 | `release.yml`（release published） | 冒烟通过后才出现多架构 tag；冒烟失败 registry 无新增 |

E2E 在缺少浏览器/系统库时打印 SKIP 并以 0 退出；`LOOP_E2E_STRICT=1` 可转为硬失败。
任何安全断言失败都不得通过「放宽判定」修复，只能修复实现。

自动截图（`make screenshots`）复用同一套浏览器/就绪前置条件，自动走完未授权 → 授权 →
指标画布 → `SCOPE_DENIED` → `PEER_NOT_ALLOWED` → 审计四象限 → 撤销 → 失权共 8 个状态，
把 `.png` 写入 `screenshots/en/` 与 `screenshots/zh/`（zh 用本地化文件名）；
`LOOP_SHOT_LANGS` 可收窄输出目录。缺浏览器同样 SKIP，
`LOOP_E2E_STRICT=1` 转硬失败。截图脚本与 en/zh PNG 快照均位于 `screenshots/` 并入库，
README 直接引用；`make clean` 不删除这些快照。截图冻结时钟、按需刷新 4s 状态 / 审计轮询、
在 `/api/status` 边界归一化 token expiry、强制日志行参与布局、等待字体，并校验写盘前后
各连续三帧一致；固定 Chromium 渲染参数并对 PNG 做偏移量化 + 3×3 中值滤波，栈重启后重跑，跨运行差异
仅允许抗锯齿级噪声（≤ 10 px / 图、单通道 ≤ 3），
同轮 en/zh 两张逐字节一致。`make up` 在后端健康之外也等待控制台首页就绪，避免 E2E /
截图抢跑；等待次数由 `LOOP_WEB_READY_ATTEMPTS` 调整（默认 40 × 0.5s），Keycloak 模式的
realm 等待由 `LOOP_KC_READY_ATTEMPTS` 调整（默认 120 × 2s，慢主机可继续抬高以免回落 `dev`）。
`lint` / `backend` / `coverage` / `postgres` / `catalog-integrity` / `web` / `ops-screen` / `e2e` / `e2e-keycloak` / `impeccable` / `policy` 十一个 job 由 CI 在每次 push 与 PR 上执行，与上表同口径。

## 9. 已知限制

- PoC 非生产：无持久化、无多租户、无速率限制、无分布式撤销。
- 单机演示用回环代理或本机 tailcat，两端的网络隔离强度弱于真实跨机部署。
- `mcp:write` 只用于演示「scope 不足即拒绝」的负例，默认不授予。
- 审计写入为同步追加，未做轮转与外部采集。
- 镜像只承载演示姿态：不带 tailcat（`e2e_encrypted=false`）、默认 `dev` 授权、
  MCP 端口不对外映射；多架构镜像靠 QEMU 构建，arm64 未经原生机器验证。
- 指南 CLI 需要 Node ≥ 22（主链路 Vite 8 需 ≥20.19）；本机没有更高版本时只能降级为文档约定，
  检索与回扫不可用。
- `closedby`、`popover`、View Transitions 等新特性的回退分支目前只做过 Chrome 实测，
  WebKit / Firefox 依赖人工回归。
- 前端渲染检查（Impeccable）的渲染扫描需要本机 Chromium；无浏览器时自动降级为仅源码扫描，
  Playwright 缓存或系统 Chrome 会被自动探测复用。

## 10. 平台化扩展契约

> 用户已授权「全面放宽」原硬约束（引入新依赖、彩色大屏、更新 AGENTS.md）；
> 平台三层契约与可选生产存储后端均已落地。

### 10.1 内核契约
- 四要素 `AIAnswerEnvelope`：`conclusion` / `reasoning_chain` / `evidence` / `confidence`，
  严格 schema（extra forbid），`confidence < 0.6` 或 `degraded=true` → 强制人工闸口且禁止报告定稿；
  来源字段 `generated` / `generated_by` / `degraded`。
- 存储 SPI：`KnowledgeStore` / `GraphStore` / `EventSource` / `Notifier` 协议 + 内存实现
  （`MemoryStorage`）；生产可切换到 PostgreSQL/RLS 或 agentmem 后端而不改插件（见 §2.5）。
- 双门不变量不变：`Guard.verify_request` 仍是唯一判定点；插件 dispatch 不读凭据、不自建资源访问。

### 10.2 通用组件
workflow（任务状态机 + 派单前/报告前/入库前三闸口，不可跳过）、envelope 组装、ledger 资源台账、
report（Word/PDF 导出，仅闸口通过后）、inspection（模板/快照/对比/异常转事件）、knowledge 闭环、
graph 查询、rag 检索骨架、notify 分发。

### 10.3 插件契约
- manifest 严格校验：scope 只能申请平台白名单（默认 `mcp:read`）、禁止危险键
  （`__proto__`/`constructor`/`prototype`/`__class__`/`__dict__`）、三闸口必须声明且不可关闭。
- 生命周期：注册 → 发现（合并进 AgentCard，`plugin_of` 标识来源）→ 惰性加载 → 隔离 → 卸载；
  卸载后 capability 立即失效，未声明 skill 仍返回 `CAPABILITY_DENIED`。
- 插件技能合并后的 Card 参与编排器 `choose_skill`；`a2a:invoke` 仍不是可申请 scope。

### 10.4 新增验收
- 平台事件复用官方 AG-UI 族：`CUSTOM(loop:envelope)` / `CUSTOM(loop:gate)`，不新增自定义 SSE 类型。
- 新增端点：`/api/plugins`（GET/POST）、`/api/plugins/{id}/unload`、`/api/assets`、`/api/assets/import`、
  `/api/inspection/templates`、`/api/knowledge/stale`、`/api/graph/query`、`/api/ai-answers/{id}`、
  `/api/cards.merged`；全部不回传 token/peer/PSK 明文。
- 样例插件包 `plugins/` + `src/loop/verticals/`，`install(runtime)` 装配后可按领域语义定制闭环；
  独立彩色 3D 大屏 `ops-screen/` 构建通过。
- 全量测试 546 用例语句与分支覆盖率 100%；`web/` e2e 选择器契约保持不变。

## 11. 自我优化子系统（harness）

> 基于 Harness²（Recursive Agent Harnessing）：模型权重冻结，只修改模型外部的 execution harness；
> 新增 improvement harness 负责跨任务沉淀经验。仓库 `harness/base/` 为种子组件，`src/loop/harness/` 为实现。

### 11.1 功能边界
- 8 类可编辑组件：`systemprompt` / `guardrails` / `memory` / `tool_guidance` / `subagents` / `skills` / `scripts` / `plugins`，
  每个组件对应一个文件；`Harness` 为不可变快照，支持 `clone` / `diff` / `apply` / `digest`。
- 任务级递归：`base` 执行 → INV（怎么工作）与 DOM（需要知道什么）双路隔离提案 → 逐候选探测 →
  依证据合成 → 最终执行 → 主指标加阈值择优采纳（否则保留原版）。
- 探索预算 `k`（1–5）与模式 `parallel` / `serial`；`rounds` 支持串行递归，串行时上一轮采纳版本作为下一轮基线。
- harness 级递归：反思只保留有行为对比支撑的经验，写入 `library/EXPERIENCE.md`；下一任务从 base harness 出发，
  提案阶段按需检索、有选择地复用，不自动继承。
- 机械校验：仅白名单组件可改、长度上限（默认 50000 字符）、禁止照抄评测样本、禁止改变输出结构与三闸口。
- 不变量：双门判定仍只在 `mcp.guard`；三闸口不可跳过；采纳先组装 `AIAnswerEnvelope`，低置信度/降级强制人工闸口且禁止定稿。
  `auto_approve` 默认 `False`（配置与 HTTP 请求均如此），只有调用方显式传 `True` 才允许自动采纳；
  补丁校验用结构化模式识别中英文“跳过/禁用闸口”表述，保护性表述（如“禁止绕过闸口”）不误报。

### 11.2 API 与数据布局
- 新增端点：`GET /api/harness/status`、`GET /api/harness/versions`、`GET /api/harness/versions/{version}`、
  `GET /api/harness/experience`、`GET /api/harness/runs/{run_id}`、`POST /api/harness/optimize`（需会话）、
  `POST /api/harness/versions/{version}/promote`（需会话）。
- 工作区目录：`harness/base/`（种子，Git 可追踪）、`harness/versions/<version>/`（版本文件）、
  `harness/versions/current.json`（当前版本指针）、`harness/library/EXPERIENCE.md`（经验库）。
- 文件为权威源，storage SPI 只建索引：`KnowledgeStore` 存经验正文与回源引用，`GraphStore` 记 `derived_from` /
  `applies_to`，`EventSource` 记 `harness.experience` / `harness.run`。

### 11.3 模型接入
- `LLMProvider` 协议 + `LLMRequest` / `LLMResponse`；默认 `MockProvider` 确定性、零 socket。
- 可选 `OpenAICompatibleProvider`：主机名白名单 + 独立 Bearer + httpx；凭据只以环境变量名引用
  （`LOOP_HARNESS_LLM_KEY_ENV`），URL/模型/凭据缺失或出口未白名单时 fail-closed。
- `Executor` 协议 + `MockExecutor`：以内容摘要驱动的确定性预测，提供 precision / recall / F1、
  有效样本数、分歧样本（含模型判断依据）；评估器同时检查有效样本比例与其他指标回退，避免虚高。

### 11.4 异常与验收
- 错误码：`HARNESS_INVALID` / `HARNESS_NOT_FOUND` / `HARNESS_PATCH_REJECTED` / `HARNESS_EVAL_INVALID` /
  `HARNESS_LLM_UNAVAILABLE` / `HARNESS_RUN_NOT_FOUND`；detail 只含字段位置、版本摘要与指标，不含 prompt 正文或凭据。
- 审计：`layer=harness`，action 覆盖 `base` / `probe` / `compose` / `adopt` / `reflect`，主体只出哈希指纹。
- 验收：新增 9 个测试文件、98 个用例；`make test` 546 passed、4672 语句 / 1146 分支零缺失；
  默认运行时零网络；`k=1` 与 `k=5`、并行与串行、闸口拒绝、候选校验失败、模型出口拒绝均有负例。
