# 安全模型

## 1. 四道边界

| 边界 | 机制 | 防护目标 |
| --- | --- | --- |
| 网络 | tailcat WireGuard E2E + PSK + `--allow` 公钥白名单 + 隧道本地令牌 | 仅白名单 peer 可连；无账号、无控制面、无公网暴露 |
| 授权 | OIDC 同意页 + 显式 scope + 本地验签 + 撤销注册表 | 用户知情同意；仅最小权限；令牌可即时撤销 |
| Agent | Agent Card 显式 skill + 每个 agent 各自 token | 仅能委派已声明能力；跨 agent 权限隔离 |
| UI | schema `extra=forbid` + 组件/属性白名单 + 文本节点渲染 | agent 只能输出受控数据；零代码执行；防幻觉夹带 |

## 2. 双门语义（唯一判定点）

```python
allowed = network_gate and auth_gate
```

- `network_gate`：`X-Loop-Peer-Key` 存在且位于 `--allow` 白名单。
- `auth_gate`：令牌签名/iss/aud/exp 合法、未撤销、且包含所需 scope。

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
| 模型幻觉注入未知组件/属性 | schema 白名单 + `extra=forbid` + 渲染端只认白名单 |
| 通过 `javascript:` action 注入 | `Button.action` 正则限制为小写 token |
| 授权服务不可用导致放行 | 验签失败即拒绝，不 fail-open |
| 日志泄露凭据 | 主体统一哈希前缀脱敏；`.env`/`keys/` gitignore |
| 越权写入 | 写入工具需 `mcp:write`，默认不授予 |

## 4. 撤销

两条独立路径，均即时生效：

1. `POST /api/revoke`：撤销注册表记录 `jti`，并调用授权服务 revoke 端点 → 后续资源访问 `TOKEN_REVOKED`。
2. `POST /api/peers/remove`：从 `--allow` 白名单移除公钥并持久化 → 后续访问 `PEER_NOT_ALLOWED`。

> 注意：OIDC 的 access token 在有效期内通常无法被授权服务单方面作废，
> 因此本 PoC 用本地 `jti` 注册表补足即时撤销语义。

## 5. 凭据约束

- `.env`、`keys/`、`bin/`、`artifacts/` 不入库。
- 配置对象只保存**环境变量名**（如 `LOOP_PSK_ENV`），不保存值。
- Keycloak realm 导入文件不含口令；测试用户口令由启动脚本用环境变量注入。
- 审计/日志中的主体一律为 `token:sha256:xxxxxxxx`、`peer:sha256:xxxxxxxx`。
- Keycloak 测试账号（`alice` / `loop-dev-only`）是**本地演示夹具**，
  任何非本地环境必须更换。

## 6. 审计字段

`AuditEvent`：`ts / seq / layer / action / decision / subject / reason_code / detail`。

常见 `reason_code`：`OK`、`NO_PEER`、`PEER_NOT_ALLOWED`、`NO_TOKEN`、
`BAD_SIGNATURE`、`TOKEN_EXPIRED`、`WRONG_ISSUER`、`WRONG_AUDIENCE`、
`SCOPE_DENIED`、`TOKEN_REVOKED`、`CAPABILITY_DENIED`、`SCHEMA_INVALID`、
`UNKNOWN_COMPONENT`、`SEQ_INVALID`。
