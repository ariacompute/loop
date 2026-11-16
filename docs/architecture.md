# 架构

## 1. 分层

```mermaid
flowchart TB
  subgraph Client["浏览器 Host App (React + TS)"]
    UI["A2UI Renderer（白名单 + schema 校验）"]
    OC["OAuth PKCE 客户端"]
    AL["审计时间线（SSE）"]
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
  OR -->|SSE| UI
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
| 呈现 | `src/loop/a2ui/` | v0.9 profile：白名单 catalog、判别联合 schema、受限 JSON Pointer binding、多 surface 状态机、确定性生成器 |
| 资源 | `src/loop/mcp/` | 双门 `guard.py`、JSON-RPC 端点 |
| API | `src/loop/app.py` | 授权回调、SSE、事件回传、独立 MCP 服务 |

依赖方向：`config` 被所有层只读；`mcp.guard` 是唯一双门判定点；
`a2a` 只依赖 `a2ui` 生成器与自身契约；`app` 负责组合，不承载业务判定。

## 3. 端到端数据流

1. `tailcat serve` 生成 `tc...` 地址，带外交付；资源侧配置 `--allow` 公钥白名单。
2. 用户经 Keycloak 同意页（PKCE S256）授权，取得 `mcp:read` scope 的令牌。
3. 前端提交意图 → `POST /api/intent` → 编排器。
4. 编排器读取专家 Agent Card，校验 skill 是否声明 → 委派。
5. 专家智能体携 `Authorization: Bearer`、`X-Loop-Peer-Key`、`X-Loop-Tunnel-Token`
   经隧道调用 MCP 工具。
6. `Guard` 判定：`network_gate ∧ auth_gate`；通过才执行工具。
7. 编排器把结果转成 A2UI v0.9 消息流（`createSurface` → `updateDataModel` → `updateComponents`，
   多 surface：main + insights），经 SSE 按 `a2ui.<kind>` 增量回传。
8. 前端逐条强校验：按 surface 维护组件表与数据模型，按组件 id keyed patch，
   受限 JSON Pointer 解析绑定与条件可见性后以原生组件渲染；交互以官方 action 信封
   （含解析后的 context）经 `POST /api/events` 回传触发下一轮。
9. 撤销：`POST /api/revoke`（令牌）或 `POST /api/peers/remove`（公钥）。

## 4. 运行时拓扑

| 进程/端口 | 作用 |
| --- | --- |
| API `8000` | 控制台 API、SSE、静态前端 |
| MCP `9100` | 独立资源服务（仅隧道/回环可达） |
| tailcat `9200` | 本地隧道端点，转发到 MCP |
| 前端 `5173` | Vite 开发服务器，代理 `/api` 与 `/mcp` |

单机 PoC 中隧道两端同机，`X-Loop-Tunnel-Token` 作为「来自隧道网关」的额外网络门；
真实部署应改为绑定隧道接口，不再需要该令牌。

## 5. 关键设计取舍

- **双门集中在 `guard.py`**：避免判定散落导致绕过。
- **A2UI 自实现最小子集**：官方 Python 包可安装性不确定；四条硬约束不因降级放宽。
- **A2A 使用内置最小实现**：`a2a-sdk==1.3.0` 已安装（其类型为 protobuf），
  但本 PoC 只需要 Agent Card / Task 语义；实现保持可测试与零魔法。
- **dev 授权模式**：让离线环境也能跑通「签发→验签→scope→撤销」，
  且不改变任何校验逻辑。
