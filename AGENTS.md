# AGENTS.md

面向 AI Agent 的工程上下文入口。本文件只给骨架与硬性约束，细节按需下钻：

| 需要什么 | 看哪里 |
| --- | --- |
| 行为契约 / 接口 / 验收标准 | `requirements.md` |
| 已完成与待办的实施记录 | `task.md` |
| 协议（AG-UI / A2UI / MCP / HTTP） | `docs/protocol.md` |
| 安全模型与威胁边界 | `docs/security.md` |
| 启动、排错、版本固定、E2E | `docs/runbook.md` |
| 架构图与数据流 | `docs/architecture.md` |
| 前端权威指南（写 `web/` 前必读） | `docs/web-guidance.md` |
| 发布说明（英 / 中 / emoji） | `releasenotes*.md` |

## 项目概述

`loop` 是**端到端安全 PoC**，把四层能力串成一条完整交互链路：

1. **授权层**：Agent OAuth（OIDC + Authorization Code + PKCE + 显式 scope）
2. **网络层**：tailcat（`tc...` 带外地址、WireGuard PSK、serve 端 `--allow` nodekey 白名单）
3. **编排层**：A2A（AgentCard 能力发现 + Task 委派）
4. **传输层**：AG-UI 1.0（官方 runtime 事件流 + HTTP/SSE 绑定）
5. **呈现层**：A2UI 1.0（官方 core/catalog/expression + React renderer）

核心断言：资源侧必须**网络门 AND 授权门**同时通过才可访问；任一单独失效
（令牌泄露但不在白名单 / 公钥在白名单但无合法令牌）都不得越权。

- 后端：Python 3.12 + `uv` + FastAPI + uvicorn + pydantic v2 + PyJWT。
- 前端：React + TypeScript + Vite 8.3.8 + Tailwind CSS 3.4.17。
- 授权服务：Keycloak 容器（固定 tag）；离线用 `LOOP_AUTH_MODE=dev`。
- 默认无数据库、无持久化：会话、PKCE 暂存、撤销表、平台 SPI 都是进程内内存；
  可选生产后端（`LOOP_STORAGE_BACKEND=postgres|agentmem`）经存储 SPI 接入结构化状态。

### 平台化扩展

loop 已从安全 PoC 升级为「内核稳定 + 通用组件 + 领域插件」三层平台（已授权全面放宽相关硬约束）：
- `src/loop/contracts/`：四要素 `AIAnswerEnvelope`（结论/推理链/证据/置信度）+ 存储 SPI（内存默认，可选 PostgreSQL/RLS 与 agentmem）；内核契约，所有层只读。
- `src/loop/components/`：通用能力骨架（workflow 三闸口、envelope、ledger、report、inspection、knowledge、graph、rag、notify、adapters 外部系统适配器）。
- `src/loop/plugins/`：manifest 严格校验（scope 白名单、危险键、三闸口不可关、adapter kind/env 白名单）、注册/发现/加载/卸载生命周期、AgentCard 技能合并。
- `src/loop/verticals/`：可插拔样例插件包领域语义；清单在 `plugins/`，通过 `install(runtime)` 装配，仅在 `LOOP_PLUGIN_PACK=integrations` 时启用。
- `ops-screen/`：独立彩色 3D 大屏工程（Three.js + ECharts，白名单色板）；与工作台单色守卫隔离，用 `color-scheme: only dark` + 显式背景强制深色。
- 新增依赖：`openpyxl`、`python-docx`、`reportlab`（报告/Excel）、`psycopg[binary]`（可选 PG 后端）；`pillow` 为截图中值滤波用 dev 依赖并已入 `uv.lock`；官方 AG-UI/A2UI 仍为硬依赖。
- 新增端点：`/api/plugins`、`/api/assets(/import)`、`/api/inspection/templates`、`/api/knowledge/stale`、`/api/graph/query`、`/api/ai-answers/{id}`、`/api/cards.merged`。
- 双门不变量不变：插件只经 `mcp.guard` 访问资源，插件 dispatch 不直接读凭据；AI 输出走四要素 + 三闸口，降级禁止定稿。
- 生产后端：`postgres` 以 OAuth `sub` 做 RLS 行主体（`set_config('app.subject', %s, true)` + `ALTER TABLE ... FORCE ROW LEVEL SECURITY` + `(subject,id)` 复合主键，旧库自动收敛主键）；`agentmem` 经 HTTP `/v1` 用独立 Bearer 访问，错误红化、fail-closed；RLS 不替代双门，凭据只以环境变量名引用。PG DSN 必须用非 superuser、无 `BYPASSRLS` 的普通角色，否则 RLS 被静默绕过（CI 的 RLS 断言据此用独立应用角色）。
- 外部系统集成：`components/adapters.py` 统一四类（compute/monitor/ticket/notify）出口调用；配置 URL 后按 `LOOP_EGRESS_ALLOWED_HOSTS` 主机名白名单放行、独立 Bearer、超时错误红化；未配置 URL 时确定性 mock、零 socket；出口调用不获得资源权限，双门判定仍在 `mcp.guard`。
- 验收：546 用例全绿，语句与分支覆盖率均为 100%（4672 语句 / 1146 分支，0 缺失）。

## 分层与目录

```
src/loop/
  config.py     环境变量集中读取与校验（启动唯一闸门，含端口冲突检查）
  audit.py      结构化审计（JSONL + 800 条环形缓冲，主体只出哈希前缀）
  errors.py     错误码常量与 LoopError
  session.py    会话 / PKCE 暂存（TTL 600s，内存）
  gates.py      人工闸口决策存储（按 run id + subject 绑定，超时 fail-closed）
  runtime.py    四层装配、layer_health()、白名单与隧道令牌、存储后端装配
  contracts/    storage.py（SPI + 内存实现）、backends.py（工厂）、postgres.py（RLS）、agentmem.py（HTTP）
  agui/         AG-UI 1.0 runtime、事件适配器与 HTTP/SSE 绑定
  app.py        宿主 API、AG-UI run、MCP catalog 代理、独立 MCP 服务、静态前端
  oauth/        pkce.py  client.py  verifier.py  dev_provider.py
  tailcat/      binary.py  address.py  tunnel.py
  a2a/          cards.py  orchestrator.py  specialist.py
  a2ui/         catalog.py  security.py  generator.py  mcp_catalog.py
                official_mcp_catalog.py  mcp_catalog.json
  mcp/          guard.py  server.py
  plugins/      manifest.py  registry.py  lifecycle.py
  harness/      engine.py  improvements.py  api.py  base/（种子配置）
migrations/     001_storage.sql、002_indexes.sql（幂等表结构与索引，RLS 策略）
web/src/        App.tsx、api/、a2ui/、components/、hooks/、lib/
tests/          56 个测试文件 / 546 用例，语句与分支覆盖率 100%。核心：test_app_routes /
                test_runtime / test_verifier(+_extra) / test_oauth_client / test_mcp_server /
                test_tailcat_* / test_address / test_specialist / test_a2ui_* / test_guard(*) /
                test_pkce(*) / test_session / test_audit / test_config / test_errors /
                test_contracts_backends / test_contracts_postgres / test_contracts_agentmem /
                test_adapters / test_config_adapters / test_integrations_pack
scripts/        bootstrap.sh、run-demo.sh、stop-demo.sh、demo.py、demo.sh、
                e2e-flow.js、e2e.sh、mwg.sh、mwg-bootstrap.sh
screenshots/    screenshot.sh、screenshot-flow.js：自动截图脚本；PNG 输出到 screenshots/en/ 与 screenshots/zh/
deploy/keycloak/ realm-loop.json
docs/           architecture / protocol / security / runbook / web-guidance
.mwgrc          modern-web-guidance 特性门控（项目级，入库）
Dockerfile、.dockerignore、docker-compose.yml、.github/workflows/{ci,release}.yml
```

依赖方向：`config` 被所有层只读；`mcp.guard` 是唯一做双门判定的地方；
业务层不得直接拼接 tailcat 命令（只经 `tailcat/tunnel.py`）；
`a2a` 只通过 AgentCard 声明委派，不绕过 `mcp.guard` 直接摸资源；
组件层只依赖 `contracts.storage` 的 Protocol，不绑定具体后端；后端 `postgres`/`agentmem`
只在 `runtime` 一处装配，RLS 只做行隔离、不替代双门。

自我优化子系统（`harness/`）：`engine.py` 负责 k 路候选、三闸口与采纳；
`improvements.py` 只接受结构化补丁，禁止改写三闸口 required/enabled；
`api.py` 暴露只读状态/经验与离线优化端点。`auto_approve` 默认 `False`，
低置信度或降级产出必须显式审批才能定稿；`harness/base/` 为种子，
`harness/versions/`、`harness/library/` 是运行期状态且不入库。

## 硬性约定

### 凭据与日志
- `.env`、`keys/`、`bin/`、`artifacts/`、`.playwright-cli/` 一律 gitignore；
  `screenshots/` 下的截图脚本、en/zh 快照 PNG 与 `.gitkeep` 均入库（README 直接引用）。
- 凭据只以**环境变量名**出现（如 `LOOP_PSK_ENV`），配置对象不保存明文。
- 日志 / 审计 / 错误消息**不得**出现 token、PSK、公钥明文；只记录
  `token:sha256:xxxxxxxx`、`peer:sha256:xxxxxxxx` 形式的哈希前缀。
  `AuditLog.record()` 是唯一写入边界，递归脱敏 `detail` 敏感键；`/api/status.auth.subject`
  与 `/api/revoke.jti` 也只回指纹，禁止明文主体 / jti 出现在 API 响应里。
- Keycloak 的 realm 导入文件不含任何口令；测试用户口令由启动脚本用环境变量注入。
- 生产后端凭据同样只存环境变量名：`LOOP_PG_DSN_ENV`、`LOOP_AGENTMEM_TOKEN_ENV`；
  运行时读取值，配置对象 / 日志 / `/api/status` 不出现 DSN 或 Bearer 明文。

### 安全语义
- 双门判定只能调用 `loop.mcp.guard.Guard.verify_request(peer_pubkey, bearer_token,
  required_scope)`，返回 `GuardResult(allowed, network_gate, auth_gate, reason_code, ...)`；
  禁止在别处另起分支重写该逻辑。
- 网络门先于授权门判定，且网络门失败时不泄露令牌状态。
- 令牌校验必须本地验签：JWKS 300s TTL 缓存、`kid` 未命中强制刷新一次；
  校验签名、`iss`、`aud`、`exp`/`iat`、scope、`jti` 撤销表。
- scope 默认只申请 `mcp:read`；`mcp:write` 仅用于演示「scope 不足即拒绝」的负例。
  委派动作由 AgentCard 能力白名单约束，`a2a:invoke` 只是控制台解释性条目。
- AG-UI 1.0 是唯一运行时事件通道：`POST /api/agui/run` + 官方 client SDK；
  禁止保留 `a2ui.*` / `audit` / `tick` / `done` 自定义 SSE 事件。
- A2UI 采用官方 1.0 wire / schema / catalog / expression：后端 `a2ui-core` +
  `a2ui-agent-sdk` 生成与校验，前端 `@a2ui/web_core` + `@a2ui/react` 处理与渲染。
- 宿主边界只做 payload 上限、危险键防护、组件名检查与脱敏审计；
  单消息 ≤256KB / ≤40 组件 / ≤400 节点 / 路径 ≤12 段 / 字符串 ≤2000 字符。
- 官方 core 的 `{"@path": ...}` / `{"@call": ...}` 表达式允许使用；
  `__proto__` / `constructor` / `prototype` / `__class__` / `__dict__` 等危险键禁止。
- 渲染端只把字符串当文本节点，禁止 `dangerouslySetInnerHTML` / `eval` / `new Function` /
  `innerHTML` 拼接；官方 renderer 按节点订阅，不整表重建。

### 降级规则
- `tailcat` 二进制缺失或版本前缀不匹配：**硬错误**，除非显式
  `LOOP_ALLOW_INSECURE_TUNNEL=1`（此时使用回环代理，状态标注 `e2e_encrypted=false`）。
- A2UI 1.0 / AG-UI 1.0 官方包是**硬依赖**，由 lockfile 固定；不再维护 wire 兼容自实现降级。
- 容器镜像不带 tailcat，因此默认就是显式不安全回环；要真实 E2E 需挂载二进制并关闭开关。

### 交付与镜像
- 镜像必须自带前端产物（`/app/web/dist`）并以非 root（uid 10001）运行；
  `HEALTHCHECK` 只判 HTTP 200，不得把 `ok=false` 当启动失败（不安全隧道下是预期值）。
- 构建上下文由 `.dockerignore` 收口：`.git`、`.venv`、`web/node_modules`、`web/dist`、
  `keys/`、`bin/`、`artifacts/`、`.mwg` 一律不进上下文；白名单与审计目录在镜像内重建。
- 监听地址只走 `LOOP_HOST`：宿主默认 `127.0.0.1`，镜像显式 `0.0.0.0`；
  禁止在代码里硬编码可被容器改写的绑定地址。
- 发布 tag 必须来自 release tag（`<version>` / `latest` / `sha-<7 位提交>`），
  不得回退 Dockerfile 的 `dev` 哨兵；`latest` 只能由最新一次发布写入（`concurrency: release`）。
- 推镜像前必须先 amd64 落地冒烟：`/healthz` 有响应且首页是控制台；
  冒烟失败时 registry 里不得出现任何 tag。
- CI 全部 job 只读、不接触 secret；发布只用 `DOCKERHUB_USERNAME` / `DOCKERHUB_TOKEN`、
  `QUAY_USERNAME` / `QUAY_TOKEN`，GHCR 用长期 PAT `ARIACOMPUTE_TOKEN`（需 `packages: write`）。

### 前端约定（web guidance）
- 前端权威指南是 `docs/web-guidance.md`，内容来自
  `GoogleChrome/modern-web-guidance`；特性门控由仓库根 `.mwgrc` 决定
  （当前 Origin Trial 与不稳定特性双开）。
- 写或改 `web/` 的 HTML / CSS / 客户端逻辑前，先
  `npm --prefix web run mwg:search -- "<2-5 词用例>"` →
  `npm --prefix web run mwg:retrieve -- "<id>"`，再动手；改完跑
  `npm --prefix web run mwg:scan`。
- 渲染质量与可访问性检查另由 [Impeccable](https://www.impeccable.style) 承担：
  `make impeccable` 跑源码扫描（期望 `[]`），`make impeccable URL=<dev>` 跑渲染扫描
  （期望 0 findings，需 dev server + Chromium）；findings 非空（含 advisory）时脚本 `exit 1`，
  CI 的 `e2e` 作业复用 dev server / Chromium 跑默认矩阵渲染扫描。`web/DESIGN.md` 与 `web/.impeccable/config.json`
  是设计系统契约：loop 刻意的高密度深色仪表盘、品牌青/紫、辉光、画布网格、嵌套卡片与
  10–11px 功能标签均登记为意图，检查只报真实缺陷，不得为消除告警而破坏设计契约。
- 实验特性必须**能力检测 + 渐进增强 + 同步回退**，不允许「不支持就白屏」；
  需要注册的 Origin Trial token 不得进入默认演示链路。
- e2e 选择器契约不可破坏（页面标题、`input[aria-label="意图输入"]`、按钮角色名与文案、
  `table tbody tr` 结构）；只允许追加 `aria-*`、`enterkeyhint` 等语义属性。
- 样式优先复用 `index.css` 的 `glass` / `chip` / `btn-*` / `field`，不引入新设计 token
  与新的重依赖。
- 工具链：主链路（Vite 8）需 **Node ≥ 20.19**，指南 CLI 需 **Node ≥ 22**；`scripts/mwg.sh` 自动解析
  （`LOOP_MWG_NODE` → `node` → nvm → `/usr/local/n`），解析失败只降级提示，
  绝不阻断 `make setup` / `make build`。所有入口强制 `DISABLE_TELEMETRY=1`。
- 已采纳的原生能力（改这些地方时不要退回手写实现）：`<dialog>` 事件详情、
  `popover="manual"` 全局通知、`startViewTransition` 视图切换、
  `content-visibility` 长列表延迟渲染（仅首屏之外条目）、表单隐式提交（IME 安全）、
  `scaleX` 进度条。每一处都必须保留不支持时的同步回退分支。
- 不新增条件之外的 polyfill：确需时先能力检测，再动态 `import()`。

## 常用命令

```bash
make setup         # uv sync + npm install + tailcat + 白名单/PSK + A2UI 探测
make web-guidance  # 自检并接入现代 Web 指南（需 Node >= 22，失败只降级）
make impeccable   # Impeccable 前端渲染检查：源码扫描；可传 URL 跑渲染扫描
make up            # Keycloak（可选）→ 隧道 → 后端（API + MCP）→ 前端
make backends-up   # 可选生产后端：docker compose 起 postgres + agentmem（profile backends）
make demo          # API 级冒烟：6 项断言（真实 AG-UI HTTP/SSE）
make e2e           # 浏览器 E2E：34 项基线断言（双门负例 + 平台 API + 审计脱敏 + 闸口负例 + 插件卸载）；插件包启用时 35 项，Keycloak 模式 36/37 项（真实登录+同意）；大屏可达时追加 smoke；无浏览器 SKIP
make screenshots   # 自动截图：Chromium 走完控制台状态，写 PNG 到 screenshots/en 与 screenshots/zh
make test          # pytest，期望 546 passed，语句与分支覆盖率 100%
make build         # tsc --noEmit && vite build
make down          # 停止并清理进程/容器
make clean         # down + 删除 web/dist、.mwg、审计产物（保留 screenshots 快照）

# 镜像（本地验证 / 发布同一条 Dockerfile）
docker build -t loop:dev .                 # Node 22 构建前端 → python 3.12 + uv frozen
docker run --rm -p 8000:8000 loop:dev      # 容器内 LOOP_HOST=0.0.0.0；隧道为不安全回环
```

CI 与发布不新增 make 目标：`.github/workflows/ci.yml` 直接复用上表的 ruff / pytest /
`make build` 口径，`release.yml` 只在 GitHub Release 发布时构建镜像。

## 端口与环境变量

默认端口：API `8000`、前端 `5173`、MCP `9100`、tailcat 本地 `9200`、
Keycloak `8081`。全部可用 `LOOP_*` 覆盖，完整清单见 `.env.example`；
`LOOP_HOST` 默认 `127.0.0.1`（容器内显式设 `0.0.0.0`）。

关键变量：`LOOP_AUTH_MODE`（keycloak|dev）、`LOOP_OAUTH_SCOPES`、
`LOOP_TAILCAT_BIN`、`LOOP_TAILCAT_REF`（固定 `v0.8.0`）、`LOOP_TAILCAT_VERSION_PREFIX`、
`LOOP_ALLOWED_PEERS_FILE`、`LOOP_TC_ADDRESS_FILE`、`LOOP_PSK_ENV`、`LOOP_AGENT_PEER_KEY`、
`LOOP_TUNNEL_TOKEN`、`LOOP_ALLOW_INSECURE_TUNNEL`、`LOOP_WEB_ORIGIN`、`LOOP_E2E_AUTH_MODE`。
存储后端：`LOOP_STORAGE_BACKEND`（memory|postgres|agentmem，默认 memory）、
`LOOP_PG_DSN_ENV`、`LOOP_PG_SCHEMA`、`LOOP_PG_MIGRATIONS_DIR`、
`LOOP_AGENTMEM_BASE_URL`、`LOOP_AGENTMEM_TOKEN_ENV`、`LOOP_AGENTMEM_TIMEOUT`、`LOOP_AGENTMEM_TOP_K`。
未知 backend 或缺少对应凭据环境变量启动即拒绝。
外部系统与插件：`LOOP_PLUGIN_PACK`（空|integrations）、`LOOP_EGRESS_ALLOWED_HOSTS`、
`LOOP_ADAPTER_TIMEOUT`、每类的 `LOOP_INT_{COMPUTE,MONITOR,TICKET,NOTIFY}_{URL,TOKEN}`。
配置 URL 但缺出口白名单启动即拒绝；凭据值只在运行时读取，不入配置对象/日志。

## 验收与门禁

| 门禁 | 命令 | 期望 |
| --- | --- | --- |
| 静态检查 | `uvx --from ruff==0.13.0 ruff check src tests scripts` | 无告警 |
| 单元 + 集成 | `make test` | 546 passed，语句与分支覆盖率 100%（AG-UI + A2UI 1.0 + 生产后端基线） |
| 指南接入 | `make web-guidance` | 依赖与 Node 就绪；缺失时只降级 |
| 指南回扫 | `npm --prefix web run mwg:scan` | 0 findings |
| 构建 | `make build` | 类型检查 + 打包通过 |
| API 冒烟 | `make demo` | 6 项断言 |
| 浏览器 E2E | `make e2e` | 34 项基线断言（A2UI 1.0 多 surface/Tabs、审计详情对话框、平台 API、双门负例、闸口审批负例、匿名拒绝、`cards.merged`、插件卸载即时失效）；`LOOP_PLUGIN_PACK=integrations` 时 35 项；`LOOP_E2E_AUTH_MODE=keycloak` 时 36 项（真实登录+同意+后端模式校验，插件包 37 项）；`LOOP_E2E_SCREEN_URL` 可达时追加大屏 smoke；无浏览器 SKIP，`LOOP_E2E_STRICT=1` 转硬失败 |
| 自动截图 | `make screenshots` | 在 `screenshots/en/` 与 `screenshots/zh/` 各生成 8 张 PNG（未授权 → 失权全链路）；无浏览器 SKIP，`LOOP_SHOT_LANGS` 可收窄输出目录 |
| 镜像 | `docker build -t loop:dev .` 后起容器打 `/healthz` 与 `/` | 200 且首页为控制台 |

CI（`.github/workflows/ci.yml`）十一个并行 job：`lint`（ruff）、`backend`（pytest）、
`coverage`（XML/HTML 覆盖率报告）、`postgres`（真 PG 迁移 + RLS 跨主体隔离 + pglast 语法）、
`catalog-integrity`（vendored `mcp_catalog.json` 与 npm 官方包 sha256 比对）、
`web`（`npm ci` + build + 上传 `web/dist` + `mwg:scan` advisory）、`ops-screen`
（独立大屏 typecheck + build）、`e2e`（浏览器流，缺浏览器按策略 SKIP/STRICT 失败）、
`e2e-keycloak`（真 Keycloak 登录/同意 + 36/37 项断言）、
`impeccable`（源码扫描，findings 非空即失败）、`policy`（凭据/本地状态不入库、`web/src` 零代码执行、
A2UI 1.0 / AG-UI 1.0 官方依赖锚点）。
发布（`release.yml`）由 `release: published` 触发：先 amd64 `load` 冒烟 `/healthz`
与控制台首页，通过后再推 DockerHub（`<user>/loop`）、Quay.io（`<quay-namespace>/loop`，
由登录名去掉 `+<robot>` 后缀、去空白、转小写得到）与 GHCR
（`ghcr.io/ariacompute/loop`）的 `linux/amd64,linux/arm64` 镜像。

## 改动守则

- 安全断言失败时只能修实现，**禁止**放宽双门、scope 或 A2UI 校验。
- 新增组件 / 属性必须同时改 `src/loop/a2ui/catalog.py`、`web/src/a2ui/catalog.tsx`
  与内置官方 catalog（如涉及 MCP catalog），并补 `tests/test_a2ui_catalog.py` /
  `tests/test_a2ui_generator.py`。
- 改 `web/` 前后各跑一次 `mwg:scan` 与 `make impeccable`（源码扫描应为 `[]`）；改完必须 `make build` 与 `make test`。
- 不新增运行期依赖而不更新 `uv.lock` / `package-lock.json`；
  CI 使用 `--frozen` / `npm ci`，锁文件是唯一事实来源。
- 不把密钥、`tc...` 地址、用户 PII 写进示例、测试夹具或文档。
