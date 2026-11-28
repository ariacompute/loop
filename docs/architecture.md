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
| 存储 SPI | `src/loop/contracts/storage.py` | Knowledge/Graph/Event/Notify Protocol + 内存实现 + `StorageBundle` |
| 后端工厂 | `src/loop/contracts/backends.py` | `build_storage` 单一切换点，装配 memory/postgres/agentmem |
| PostgreSQL/RLS | `src/loop/contracts/postgres.py` | 短事务 `SELECT set_config('app.subject', %s, true)`、CRUD、图/事件/通知、错误红化 |
| agentmem | `src/loop/contracts/agentmem.py` | HTTP `/v1` 客户端、独立 Bearer、图 RAG 投影 |
| 迁移 | `migrations/*.sql` | 幂等表结构与索引，RLS 策略 |

依赖方向：`config` 被所有层只读；`mcp.guard` 是唯一双门判定点；
`a2a` 只依赖 `a2ui` 生成器与自身契约；`app` 负责组合，不承载业务判定；
组件层只依赖存储 Protocol，具体后端只在 `runtime` 一处装配，RLS 不替代双门。

## 3. 端到端数据流

1. 本地 `tailcat serve --allow=<nodekey 列表>` 生成 `tc...` 地址，写到带外文件；未授权 nodekey 在 WireGuard 握手阶段即被拒绝（仅 `mcp.guard` 做双门判定）。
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

## 6. 平台三层与存储后端

```
领域插件 (verticals/*)  →  通用组件 (components)  →  内核 (contracts + oauth/tailcat/a2a/agui/a2ui + mcp.guard)
                                       ↓
                   存储 SPI (contracts/storage) ← build_storage 装配
                     ├─ memory（默认，进程内）
                     ├─ postgres（RLS，OAuth sub = app.subject）
                     └─ agentmem（HTTP /v1，独立 Bearer）
```

| 新增包 | 职责 | 边界 |
| --- | --- | --- |
| `contracts/answer.py` | 四要素 `AIAnswerEnvelope`，低置信度强制闸口、降级禁止定稿 | 严格 schema，所有层只读 |
| `contracts/storage.py` | Knowledge/Graph/Event/Notify SPI + 内存实现 + `StorageBundle` | 替换后端不改插件 |
| `contracts/backends.py` | `build_storage` 工厂：memory/postgres/agentmem 三选一 | 未知值或缺凭据启动即失败 |
| `contracts/postgres.py` | PostgreSQL/RLS 后端：`SELECT set_config('app.subject', %s, true)`、CRUD、图/事件/通知 | 短事务；错误红化 `PG_UNAVAILABLE` |
| `contracts/agentmem.py` | HTTP `/v1` 客户端 + Knowledge/Graph facade | 独立 Bearer；错误红化 `AGENTMEM_UNAVAILABLE` |
| `components/workflow.py` | 任务状态机 + 三闸口 HITL（派单前/报告前/入库前，不可跳过） | 闸口只经状态机 |
| `components/{ledger,report,inspection,knowledge,graph,rag,notify,envelope}.py` | 通用流程/数据骨架 | 领域语义由插件注入 |
| `plugins/{manifest,registry,lifecycle}.py` | 清单严格校验、AgentCard 技能合并、生命周期 | scope 白名单 + 危险键 + 三闸口不可关 |
| `verticals/` | 样例插件领域语义；`install(runtime)` 装配 | 插件只经 SPI 访问资源 |

### 存储后端数据流

- `runtime` 按 `LOOP_STORAGE_BACKEND` 调 `build_storage(settings, subject)` 装配 `StorageBundle`；
  AG-UI 请求期把 OAuth `sub` 注入 `current_subject`，事务内参数化 `SELECT set_config('app.subject', %s, true)` 做 RLS 行过滤。
- `postgres` 表结构与 RLS 策略在 `migrations/*.sql`（幂等，启动迁移）；只存哈希前缀与元数据，
  不写令牌/PSK/公钥明文。
- `agentmem` 用独立 Bearer 调 `POST /v1/knowledge`、`GET /v1/knowledge`、`POST /v1/query`；
  Graph 无独立 REST，用 RAG 结果投影为 `Edge(relation="related_to")`，接口不变；错误红化、fail-closed。
- 三后端共用同一 SPI；默认 `memory` 路径零外部依赖，双门判定始终在 `mcp.guard`。

平台数据流增补：用户意图 → 编排器读**插件合并后的 Card** → 命中 plugin skill → `plugin_dispatch` 产出四要素
→ AG-UI `CUSTOM(loop:envelope)` + `CUSTOM(loop:a2ui)` 官方事件下发 → 工作台 `FourElementCard` 渲染 /
`ops-screen` 彩色大屏订阅态势；闸口节点发 `CUSTOM(loop:gate)` 由 `GateApproval`（原生 `<dialog>`）确认。

三闸口在 `a2a/orchestrator.py` 的派单前/入库前/报告前三处调用 `Workflow.evaluate_gate`，
审计落 `gate:before_*`。低置信度或降级信封触发 `loop:gate`（携带 `task_id`），
浏览器通过 `POST /api/gates/{task_id}/decision` 回写显式决定；
`src/loop/gates.py` 按 run id + OAuth `sub` 绑定决定，超时/无决定一律 `GATE_REQUIRED`，
禁止定稿或提前发 `loop:envelope`。HTTP 入口中间件绑定 `request_subject`，
使 RLS 在所有存储调用上看到同一请求主体。
插件访问资源仍只经 `Guard.verify_request` 唯一双门（见 `docs/security.md`）。

## 7. 外部系统集成（adapter）

```
runtime.build → AdapterHub(egress 白名单, timeout, specs: kind→env 名)
                   ├─ URL 未配置 → 确定性 mock（零 socket、不读 token）
                   └─ URL 已配置 → 主机白名单校验 → 独立 Bearer + httpx(可注入 transport)
                                      → 外部系统（compute / monitor / ticket / notify）
                                      → 失败/超时/坏 JSON → 红化 LoopError（fail-closed）
LOOP_PLUGIN_PACK=integrations → verticals/integrations.install(runtime)（可选装配样包技能）
```

- 框架在 `components/adapters.py`（四类 kind + 出口白名单 + 错误红化 + mock 降级）；领域语义与
  kind→env 名映射在 `verticals/integrations/adapters.py`（清单 `plugins/ext-integrations/`）。
- 出口调用是**出站**能力：不获得资源权限、不替代双门；`layer_health()["adapters"]` 只给 kind 数与
  白名单主机数，不暴露 URL / Bearer。默认未配置 URL 时零网络、零额外开销。
- `ops-screen/` 的 `theme/opsTech.ts` 是独立彩色白名单色板，与工作台单色守卫隔离（见 §6）。

## 8. 自我优化子系统（Harness²）

```
API /api/harness/*  → HarnessEngine.optimize
                       ├─ HarnessStore：base / versions / library（文件权威，原子写）
                       ├─ Executor SPI：base / INV probe / DOM probe / composed probe
                       ├─ Improver：INV + DOM 隔离提案 → Probe 证据 → Compose 择优合并 → Reflect
                       ├─ LLMProvider SPI：默认 Mock（零 socket）；可选 OpenAI 兼容（白名单 + 独立 Bearer）
                       ├─ ExperienceIndexer：KnowledgeStore / GraphStore / EventSource（只建索引）
                       └─ AuditLog：base / probe / compose / adopt / reflect（主体只出哈希）
```

- 模型冻结，只改 8 类 harness 组件；每个任务从 base harness 出发，改进经验进 library 而非直接继承到执行器。
- 采纳需主指标 F1 超过阈值、有效样本比例达标且 precision/recall 无回退；低置信度或降级先过人工闸口。
- 双门不变量：`Executor` 不持有资源权限，插件/子 Agent 仍只经 `mcp.guard`；三闸口不可关闭。
- 目录：`harness/base/` 种子、`harness/versions/<version>/` 版本、`harness/library/EXPERIENCE.md` 经验。
