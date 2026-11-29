# 安全模型

## 1. 四道边界

| 边界 | 机制 | 防护目标 |
| --- | --- | --- |
| 网络 | tailcat WireGuard E2E + PSK + `serve --allow=<nodekey>` + 隧道本地令牌 | 仅白名单 nodekey 可完成握手；无账号、无控制面、无公网暴露 |
| 授权 | OIDC 同意页 + 显式 scope + 本地验签 + 撤销注册表 | 用户知情同意；仅最小权限；令牌可即时撤销 |
| Agent | Agent Card 显式 skill + 每个 agent 各自 token | 仅能委派已声明能力；跨 agent 权限隔离 |
| UI | A2UI 1.0 官方 core/catalog + 宿主 payload 限制 + 原生文本节点渲染 | agent 只能输出受控数据；表达式由官方 core 求值；无 DOM 注入 |
| 存储 | PostgreSQL RLS（`app.subject` = OAuth `sub`）+ agentmem 独立 Bearer + 错误红化 | 行级隔离；后端凭据与用户令牌分离；后端失败 fail-closed |
| 出口 | adapter 主机名白名单 + 独立 Bearer + 超时 + 错误红化 | 外部系统只按白名单可达；用户令牌不外泄；默认离线零 socket |

## 2. 双门语义（唯一判定点）

```python
allowed = network_gate and auth_gate
```

- `network_gate`：`X-Loop-Peer-Key` 存在且位于 nodekey 白名单；真实隧道下 `tailcat serve --allow` 在 WireGuard 握手阶段先行拒绝未授权客户端，而判定语义仍只由 `mcp.guard` 给出。
- `auth_gate`：令牌签名/iss/aud/exp 合法、未撤销、且包含所需 scope。
  `aud` 必须包含本客户端；`azp` 只在存在时附加校验，不能替代 `aud`。
  `exp`/`nbf` 的时钟宽限由 `LOOP_TOKEN_LEEWAY` 显式配置，默认 0 秒（严格），上限 300 秒。

实现位置：`src/loop/mcp/guard.py`。任何其他位置不得复制该判定。

### 单层失效的结果

| 情形 | 结果 |
| --- | --- |
| 令牌泄露，但攻击者不在白名单 | 无法建立隧道 → 资源不可达 |
| peer 密钥泄露，但无合法令牌 | 资源服务器拒绝（`NO_TOKEN` / `BAD_SIGNATURE`） |
| 两者都失效 | 拒绝 |

## 3. 威胁模型

| 威胁 | 缓解 |
| --- | --- |
| 令牌被窃取重放 | 短时效（默认 300s）+ 本地撤销 + 建议生产启用 DPoP 发送方约束 |
| 模型幻觉注入未知组件/属性 | 官方 catalog 组件白名单 + 宿主显式组件名检查 + 官方 core schema 校验 |
| 表达式造成 CPU/内存放大 | payload 256KB / 40 组件 / 400 节点 / 12 段 / 2000 字符上限 |
| 原型链污染 | 危险键在官方 core 之前被宿主安全层拒绝 |
| 通过 `javascript:` action 注入 | 官方 renderer 只把 action 当事件名，不执行字符串代码 |
| 授权服务不可用导致放行 | 验签失败即拒绝，不 fail-open |
| 日志泄露凭据 | 主体统一哈希前缀脱敏；`.env`/`keys/` gitignore |
| 越权写入 | 写入工具需 `mcp:write`，默认不授予 |
| OIDC 授权响应被替换 | `openid` scope + ID token nonce 绑定本地 `PendingAuth.nonce`，并比对 `sub` |
| 隧道 PSK/白名单被隐式绕过 | `require()` 版本门禁（v0.8.0）+ 真实 `serve --allow=<nodekey>` 由 tailcat 执行握手拒绝 + 子进程仅继承白名单环境；真实 PSK 由 tailcat 写入 `tc...` 地址，`psk_env` 仅在显式提供值时兼容注入、缺失不再阻止启动；拒绝非 nodekey 白名单后 fail-closed |
| 低置信度/降级输出被当成定稿 | 三闸口真实求值 + `GATE_REQUIRED` + 显式人工审批；超时无决定即拒绝 |
| 闸口决定跨会话/跨进程冒用 | dev 登录按会话签发唯一 `sub`；闸口审计只记录 task_id 指纹且按主体绑定；`GateDecisionStore` 绑定进程 pid，跨进程一律 fail-closed |

## 4. 撤销

两条独立路径，均即时生效：

1. `POST /api/revoke`：撤销注册表记录 `jti`，并调用授权服务 revoke 端点 → 后续资源访问 `TOKEN_REVOKED`。
2. `POST /api/peers/remove`：从 nodekey 白名单移除公钥、持久化并重建 `tailcat serve --allow` → 后续访问 `PEER_NOT_ALLOWED`。

> 注意：OIDC 的 access token 在有效期内通常无法被授权服务单方面作废，
> 因此本 PoC 用本地 `jti` 注册表补足即时撤销语义。

## 4.1 A2UI 表达式与 MCP catalog 边界

A2UI 1.0 官方 core 支持的 `{"@path": ...}` / `{"@call": ...}` 表达式是允许的，
“零表达式求值”旧约束已废止。安全边界改为：

- 只有官方 core 求值，应用层不调用 `eval` / `new Function`；
- 只有官方 BasicCatalog / MCP catalog 中的组件与函数可被渲染；
- 危险键、payload 规模、节点数、路径深度由 `src/loop/a2ui/security.py` 在官方 core 之前检查；
- 渲染端仍只把字符串写入文本节点，禁止 `innerHTML` / `dangerouslySetInnerHTML` 拼接；
- MCP catalog 只解析和渲染工具结果中的 UI 数据，**不参与授权**。

浏览器不持有 peer key / tunnel token。`@a2ui/catalog-mcp` 的客户端请求被代理到
`POST /api/mcp/call`，服务端仍调用 `mcp.guard.Guard.verify_request`。
任何新增工具或 UI resource 都不得绕开该判定。

## 4.2 外部系统出口边界

- **出站不等于资源权限**：`components/adapters.py` 的出口调用是「loop → 外部系统」的出站能力，
  与「用户 → 资源」的双门判定完全分离；出口调用不获得任何资源侧权限，也不得绕过 `mcp.guard`。
- **主机名白名单**：`LOOP_EGRESS_ALLOWED_HOSTS` 是逗号分隔的裸主机名集合，装配时解析为 set；
  URL 主机名不在其中即 `EGRESS_DENIED`，请求不会发出。禁止 URL 内嵌 `user:pass`，只接受 http(s)。
- **fail-closed 配置**：配置了任一 `LOOP_INT_*_URL` 却没设白名单，启动即 `CONFIG_INVALID`；
  Bearer 值为空即 `ADAPTER_CONFIG_INVALID`；未配置 URL 时走确定性 mock，不开 socket、不读 token。
- **凭据隔离**：每类系统有独立 `LOOP_INT_*_TOKEN`，用户 OAuth 令牌绝不转发给外部系统；
  401/404/5xx、超时、传输失败、非法 JSON 统一映射为 `ADAPTER_UNAVAILABLE`，不透传 URL / token / stderr。
- **可观测性**：`layer_health()["adapters"]` 只暴露 kind 数与白名单主机数，不含 URL / Bearer 明文。

## 4.3 存储后端边界（RLS ≠ 双门）

- **RLS 只做行隔离，不替代双门**：`postgres` 后端在短事务内参数化执行
  `SELECT set_config('app.subject', %s, true)`，主体为 OAuth `sub`（HTTP 请求期注入 `current_subject`）；
  RLS 策略用 `current_setting('app.subject', true)` 过滤行。它防止跨主体读，但**不判断**
  网络门/授权门；资源访问仍只能走 `Guard.verify_request`。
- **连接角色必须无 RLS 豁免**：superuser 或带 `BYPASSRLS` 的角色无条件绕过 RLS，
  `FORCE ROW LEVEL SECURITY` 对 superuser 也无效。`LOOP_PG_DSN_ENV` 指向的 DSN 必须是
  普通应用角色；DDL 迁移可用管理员连接单独执行，但跨主体隔离断言不能用管理员身份自证。
- **agentmem 凭据隔离**：`LOOP_AGENTMEM_TOKEN_ENV` 只保存环境变量名，Bearer 值是 loop 与
  agentmem 之间的独立凭据，**绝不转发用户令牌**。401/404/5xx、超时、传输失败、非法 JSON
  统一映射为 `AGENTMEM_UNAVAILABLE`，不透传后端 stderr / SQL / DSN。
- **PG 凭据隔离**：`LOOP_PG_DSN_ENV` 只保存环境变量名；连接、错误与 `/api/status` 不出现 DSN
  明文；落库内容只含哈希前缀与元数据，不写 token/PSK/公钥明文。
- **fail-closed**：后端不可用即报错，不静默回退到内存或 mock；只有显式
  `LOOP_STORAGE_BACKEND=memory` 才是离线默认路径。未知 backend 或缺凭据环境变量名启动即失败。

## 5. 凭据约束

- `.env`、`keys/`、`bin/`、`artifacts/` 不入库。
- 配置对象只保存**环境变量名**（如 `LOOP_PSK_ENV`、`LOOP_PG_DSN_ENV`、
  `LOOP_AGENTMEM_TOKEN_ENV`），不保存值。
- Keycloak realm 导入文件不含口令；测试用户口令由启动脚本用环境变量注入。
- 审计/日志中的主体一律为 `token:sha256:xxxxxxxx`、`peer:sha256:xxxxxxxx`；
  `AuditLog.record()` 递归脱敏 `detail` 敏感键（subject/jti/token/peer/psk/dsn 等），
  `/api/status.auth.subject` 与 `/api/revoke.jti` 也只回指纹。
- Keycloak 测试账号（`alice` / `loop-dev-only`）是**本地演示夹具**，
  任何非本地环境必须更换。

## 6. 审计字段

`AuditEvent`：`ts / seq / layer / action / decision / subject / reason_code / detail`。

常见 `reason_code`：`OK`、`NO_PEER`、`PEER_NOT_ALLOWED`、`NO_TOKEN`、
`BAD_SIGNATURE`、`TOKEN_EXPIRED`、`WRONG_ISSUER`、`WRONG_AUDIENCE`、
`SCOPE_DENIED`、`TOKEN_REVOKED`、`CAPABILITY_DENIED`、`SCHEMA_INVALID`、
`UNKNOWN_COMPONENT`、`SEQ_INVALID`。

## 7. 自我优化边界

- 凭据：`LOOP_HARNESS_LLM_KEY_ENV` 只保存环境变量名；OpenAI 兼容出口需主机名白名单，
  未配置 URL / 模型 / 白名单或读取失败一律 fail-closed。日志与错误只含状态码、主机与错误类名，
  不含 Bearer、prompt 正文或模型原始输出。
- 候选校验：只接受白名单组件，拒绝危险键、超长内容、照抄评测样本、破坏输出结构与试图关闭闸口的补丁；
  拒绝原因只回传错误码与字段位置，供优化 agent 重试。
- 不变量：自我优化不授予资源权限；`Executor` 不直连资源，插件/子 agent 仍只经 `mcp.guard` 双门；
  三闸口不可关闭。采纳先过 `AIAnswerEnvelope`，低置信度（` < 0.6`）或 `degraded=true` 强制人工闸口，
  禁止自动定稿。
- 审计：`layer=harness`，action 为 `base` / `probe` / `compose` / `adopt` / `reflect`，
  `subject` 只出 `sha256` 指纹，`detail` 只含组件名、版本摘要、指标与阈值。
- 文件权威：`harness/base/` 与 `harness/versions/` 落盘、原子写；storage SPI 只建索引，
  不把 prompt 正文写入向量库或日志。
