# AGENTS.md

面向 AI Agent 的工程上下文入口，渐进式披露：本文件只给骨架与硬性约束，
协议细节看 `docs/protocol.md`，安全模型看 `docs/security.md`，
运行与排错看 `docs/runbook.md`。

## 项目概述

`loop` 是一个**端到端安全 PoC**，把四层能力串成一条完整交互链路：

1. **授权层**：通用 Agent OAuth（OIDC + Authorization Code + PKCE + 显式 scope）
2. **网络层**：tailcat（`tc...` 带外地址、WireGuard PSK、`--allow` 公钥白名单）
3. **编排层**：A2A（Agent Card 能力发现 + Task 委派）
4. **呈现层**：A2UI（UI as data、schema 强校验、组件白名单、零代码执行）

核心断言：资源侧必须**网络门 AND 授权门**同时通过才可访问；
任一单独失效（令牌泄露但不在白名单 / 公钥在白名单但无合法令牌）都不得越权。

- 后端：Python 3.12 + `uv` + FastAPI + uvicorn + pydantic v2 + PyJWT。
- 前端：React + TypeScript + Vite 5 + Tailwind CSS 3.4.17。
- 授权服务：Keycloak 容器（固定 tag）；离线可用 `LOOP_AUTH_MODE=dev`。
- 无数据库、无持久化；会话与撤销表为进程内内存实现。

## 分层与目录

```
src/loop/
  config.py     环境变量集中读取与校验（启动唯一闸门）
  audit.py      统一结构化审计（脱敏主体，JSONL + 环形缓冲）
  errors.py     错误码常量与 LoopError
  session.py    服务端会话 / PKCE 暂存
  runtime.py    四层组件装配
  app.py        FastAPI 组合、SSE、独立 MCP 服务
  oauth/        pkce.py  client.py  verifier.py  dev_provider.py
  tailcat/      binary.py  address.py  tunnel.py
  a2a/          cards.py  orchestrator.py  specialist.py
  a2ui/         catalog.py  schema.py  generator.py
  mcp/          guard.py  server.py
web/            React 控制台（组件白名单渲染）
tests/          pytest（含五类安全断言）
docs/           架构 / 协议 / 安全 / runbook
```

依赖方向：`config` 被所有层只读；`guard` 是唯一允许做双门判定的地方；
业务层不得直接拼接 tailcat 命令（只经 `tailcat/tunnel.py`）。

## 硬性约定

### 凭据与日志
- `.env`、`keys/`、`bin/`、`artifacts/` 一律 gitignore。
- 凭据只以**环境变量名**出现（如 `LOOP_PSK_ENV`），配置对象不保存明文。
- 日志 / 审计 / 错误消息**不得**出现 token、PSK、公钥明文；只记录
  `token:sha256:xxxxxxxx`、`peer:sha256:xxxxxxxx` 形式的哈希前缀。
- Keycloak 的 realm 导入文件不含任何口令；测试用户口令由启动脚本用环境变量注入。

### 安全语义
- 双门判定只能调用 `loop.mcp.guard.Guard.verify_request`，禁止另起分支。
- A2UI 组件与属性必须命中 `a2ui/catalog.py` 白名单；消息模型 `extra="forbid"`。
- 渲染端只把字符串当文本节点，禁止 `dangerouslySetInnerHTML` 或 `eval`。
- 令牌校验必须本地验签（JWKS + TTL 缓存 + kid 轮换），不得每请求打授权服务。

### 降级规则
- `tailcat` 二进制缺失或版本不匹配：**硬错误**，除非显式
  `LOOP_ALLOW_INSECURE_TUNNEL=1`（此时使用回环代理，并在状态里标注
  `e2e_encrypted=false`）。
- A2UI Python 包不可安装：降级为内置最小 Transport 子集，
  但「UI 即数据、强校验、白名单、零代码执行」四条硬约束不变。

### 前端约定（web guidance）
- 前端权威指南是 `docs/web-guidance.md`，内容来自
  `GoogleChrome/modern-web-guidance`；特性门控由仓库根 `.mwgrc` 决定
  （当前 Origin Trial 与不稳定特性双开）。
- 写或改 `web/` 的 HTML / CSS / 客户端逻辑前，先
  `npm --prefix web run mwg:search -- "<2-5 词用例>"` →
  `npm --prefix web run mwg:retrieve -- "<id>"`，再动手；改完跑
  `npm --prefix web run mwg:scan`。
- 实验特性必须**能力检测 + 渐进增强 + 同步回退**，不允许「不支持就白屏」；
  需要注册的 Origin Trial token 不得进入默认演示链路。
- 渲染端零代码执行不变：禁止 `dangerouslySetInnerHTML`、`eval`、`innerHTML` 拼接。
- e2e 选择器契约不可破坏（页面标题、`input[aria-label="意图输入"]`、按钮角色名与文案、
  `table tbody tr` 结构）；只允许追加 `aria-*`、`enterkeyhint` 等语义属性。
- 样式优先复用 `index.css` 的 `glass` / `chip` / `btn-*` / `field`，不引入新设计 token
  与新的重依赖。

## 常用命令

```bash
make setup    # uv sync + 前端依赖 + 构建/获取 tailcat + 生成白名单与 PSK
make web-guidance  # 自检并接入现代 Web 指南（需 Node >= 22，失败只降级）
make up       # Keycloak（可选）→ 后端（含 MCP 与隧道）→ 前端
make demo     # API 级端到端冒烟（真实 HTTP/SSE）
make e2e      # 浏览器端到端（授权→渲染→交互→撤销），无浏览器时打印 SKIP
make test     # pytest
make build    # 构建前端产物
make down     # 停止并清理
```

## 端口与环境变量

默认端口：API `8000`、前端 `5173`、MCP `9100`、tailcat 本地 `9200`。
全部可用 `LOOP_*` 覆盖，完整清单见 `.env.example`。

关键变量：`LOOP_AUTH_MODE`（keycloak|dev）、`LOOP_OAUTH_SCOPES`、
`LOOP_TAILCAT_BIN`、`LOOP_ALLOWED_PEERS_FILE`、`LOOP_PSK_ENV`、
`LOOP_AGENT_PEER_KEY`、`LOOP_ALLOW_INSECURE_TUNNEL`。
