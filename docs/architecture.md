# 架构

## 1. 分层

```mermaid
flowchart TB
  subgraph Client["浏览器 Host App (React + TS)"]
    UI["A2UI Renderer（白名单 + schema 校验）"]
    OC["OAuth PKCE 客户端"]
    AL["审计时间线（AG-UI CUSTOM）"]
  end
  subgraph Auth["授权层"]
    KC["Keycloak（OIDC / scope / 撤销）"]
    DEV["dev 签发器（离线）"]
  end
  subgraph Net["网络层"]
    TC["tailcat 隧道（tc 地址 / PSK / --allow）"]
  end
  subgraph Agents["编排层 A2A"]
    OR["Orchestrator（Agent Card + Task）"]
    SP["Specialist Agent"]
  end
  subgraph Res["资源层"]
    MCP["MCP Server（网络门 ∧ 授权门）"]
  end
  OC --> KC
  KC --> OC
  DEV -.->|dev 模式| OC
  UI -->|"意图"| OR
  OR -->|"AG-UI 1.0 SSE"| UI
  OR -->|"Task"| SP
  SP -->|"携令牌 + peer"| TC
  TC --> MCP
  MCP -->|"双门通过"| Res
  OR --> AL
  MCP --> AL
```

## 2. 组件与文件

| 组件 | 位置 | 说明 |
| --- | --- | --- |
| 配置闸门 | `src/loop/config.py` | 只读环境变量，启动即校验端口冲突与模式 |
| 审计 | `src/loop/audit.py` | 统一 `AuditEvent`，主体脱敏为哈希前缀 |
| 会话 | `src/loop/session.py` | 会话与 PKCE 暂存，内存实现 |
| 运行时 | `src/loop/runtime.py` | 装配四层组件，暴露 `layer_health()` |
| 授权 | `src/loop/oauth/` | PKCE、code 交换、JWKS 验签、撤销注册表 |
| 网络 | `src/loop/tailcat/` | 二进制断言、地址解析、隧道进程封装 |
| 编排 | `src/loop/a2a/` | Agent Card、专家智能体、编排器 |
| 传输 | `src/loop/agui/` | AG-UI 1.0 runtime、事件适配器、HTTP/SSE 绑定 |
| 呈现 | `src/loop/a2ui/` | A2UI 1.0 官方 core 校验、确定性生成器、宿主边界、MCP catalog 桥接 |
| 资源 | `src/loop/mcp/` | 双门 `guard.py`、JSON-RPC 端点、UI resource |
| API | `src/loop/app.py` | 授权回调、AG-UI run、MCP catalog 代理、独立 MCP 服务 |

依赖方向：`config` 被所有层只读；`mcp.guard` 是唯一双门判定点；
`a2a` 只依赖 `a2ui` 生成器与自身契约；`app` 负责组合，不承载业务判定。

## 3. 端到端数据流

1. `tailcat serve` 生成 `tc...` 地址，带外交付；资源侧配置 `--allow` 公钥白名单。
2. 用户经 Keycloak 同意页（PKCE S256）授权，取得 `mcp:read` scope 的令牌。
3. 前端通过 `@ag-ui/client` 向 `POST /api/agui/run` 发起 run → 编排器。
4. 编排器读取专家 Agent Card，校验 skill 是否声明 → 委派。
5. 专家智能体携 `Authorization: Bearer`、`X-Loop-Peer-Key`、`X-Loop-Tunnel-Token`
   经隧道调用 MCP 工具。
6. `Guard` 判定：`network_gate ∧ auth_gate`；通过才执行工具。
7. 编排器用 A2UI 1.0 官方 SDK 生成 main / insights / mcp-tool 多 surface 消息，
   经 AG-UI `CUSTOM(loop:a2ui)` 增量回传；同时发出 tool/state/reasoning/audit 事件。
8. 前端以 `@ag-ui/client` 订阅事件，`@a2ui/web_core` 处理官方表达式与数据绑定，
   `@a2ui/react` 渲染原生组件；MCP catalog 可读取工具结果中的 A2UI 消息。
   交互动作作为新一轮 `RunAgentInput.forwardedProps` 回传。
9. 撤销：`POST /api/revoke`（令牌）或 `POST /api/peers/remove`（公钥）。

## 4. 运行时拓扑

| 进程/端口 | 作用 |
| --- | --- |
| API `8000` | 控制台 API、AG-UI run、MCP catalog 代理、静态前端 |
| MCP `9100` | 独立资源服务（仅隧道/回环可达） |
| tailcat `9200` | 本地隧道端点，转发到 MCP |
| 前端 `5173` | Vite 开发服务器，代理 `/api` 与 `/mcp` |

单机 PoC 中隧道两端同机，`X-Loop-Tunnel-Token` 作为「来自隧道网关」的额外网络门；
真实部署应改为绑定隧道接口，不再需要该令牌。

## 5. 关键设计取舍

- **双门集中在 `guard.py`**：避免判定散落导致绕过。
- **A2UI 1.0 官方包硬依赖**：wire/catalog/表达式/渲染全部对齐官方实现，lockfile 固定版本；
  宿主只保留 payload 限制、危险键防护与审计边界。
- **A2A 使用内置最小实现**：`a2a-sdk==1.3.0` 已安装（其类型为 protobuf），
  但本 PoC 只需要 Agent Card / Task 语义；实现保持可测试与零魔法。
- **dev 授权模式**：让离线环境也能跑通「签发→验签→scope→撤销」，
  且不改变任何校验逻辑。

## 6. 平台三层（P0–P3）

```
领域插件 (verticals/customs)  →  通用组件 (components)  →  内核 (contracts + oauth/tailcat/a2a/agui/a2ui + mcp.guard)
                                       ↓
                          内存 SPI (contracts/storage) ← P4 可替换为 PG/OKF+Git/graphrag
```

| 新增包 | 职责 | 边界 |
| --- | --- | --- |
| `contracts/answer.py` | 四要素 `AIAnswerEnvelope`，低置信度强制闸口、降级禁止定稿 | 严格 schema，所有层只读 |
| `contracts/storage.py` | Knowledge/Graph/Event/Notify SPI + 内存实现 | P4 替换后端不改插件 |
| `components/workflow.py` | 任务状态机 + 三闸口 HITL（派单前/报告前/入库前，不可跳过） | 闸口只经状态机 |
| `components/{ledger,report,inspection,knowledge,graph,rag,notify,envelope}.py` | 通用流程/数据骨架 | 领域语义由插件注入 |
| `plugins/{manifest,registry,lifecycle}.py` | 清单严格校验、AgentCard 技能合并、生命周期 | scope 白名单 + 危险键 + 三闸口不可关 |
| `verticals/customs/` | 海关 F0–F7 领域语义；`install(runtime)` 装配 | 插件只经 SPI 访问资源 |

数据流增补：用户意图 → 编排器读**插件合并后的 Card** → 命中 plugin skill → `plugin_dispatch` 产出四要素
→ AG-UI `CUSTOM(loop:envelope)` + `CUSTOM(loop:a2ui)` 官方事件下发 → 工作台 `FourElementCard` 渲染 /
`ops-screen` 彩色大屏订阅态势；闸口节点发 `CUSTOM(loop:gate)` 由 `GateApproval`（原生 `<dialog>`）确认。
插件访问资源仍只经 `Guard.verify_request` 唯一双门（见 `docs/security.md`）。
