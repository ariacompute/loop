<div align="center">
<a name="readme-top"></a>

# loop

**Agent OAuth + tailcat + A2A + AG-UI + A2UI — 端到端 Agent 安全框架与可插拔平台。**

[English](./README.md) · **简体中文** · [发布页][releases] · [Issue][issues]

[![][badge-release]][releases] [![][badge-ci]][ci] [![][badge-license]][license]
<br/>
[![][badge-stars]][stars] [![][badge-forks]][forks] [![][badge-docker]][docker]
</div>

<details>
<summary><kbd>Table of contents</kbd></summary>

#### TOC

**上手**

- [🏗️ 架构](#-架构)
- [✨ 功能](#-功能)
- [📸 快照](#-快照)

**构建与发布**

- [⌨️ 开发](#-开发)
- [🧪 测试](#-测试)
- [📦 发布](#-发布)

**治理**

- [📝 许可证](#-许可证)
- [🤝 工程约定](#-工程约定)

</details>

`loop` 把五层能力——授权层（Agent OAuth）、网络层（tailcat）、编排层（A2A）、
传输层（AG-UI 1.0）、呈现层（A2UI 1.0）——串成一条可观察的交互闭环，并验证唯一的安全不变量：

> 资源只有在**网络门**（客户端 nodekey 位于 `tailcat serve --allow` 白名单，在
> WireGuard 握手阶段即拒绝）**且****授权门**（令牌合法、未撤销、具备所需 scope，
> 由 `mcp.guard` 判定）同时通过时才可访问。

## 🏗️ 架构

**技术栈** —— 从浏览器工作台与独立运维大屏，到 AG-UI / A2UI / A2A / MCP 协议层、
内核契约、组件与插件平台、唯一双门边界、可切换存储后端及交付工具链，共七层：

![loop 技术栈架构图](arch_cn.png)

**数据流** —— 从意图输入开始，经 OAuth/OIDC 授权、AgentCard 能力发现、委派执行、
四要素信封与三道强制闸口、`Guard.verify_request(...)`、MCP 资源调用，最终到
AG-UI SSE / A2UI 渲染与 Harness 回流，共七步：

![loop 数据流图](dataflow_cn.png)

另提供 [英文版架构图](arch.png) 与 [英文版数据流图](dataflow.png)。

<div align="right">

[![][back-to-top]](#readme-top)

</div>

## ✨ 功能

| 层 | 技术 | 职责 |
| --- | --- | --- |
| 授权层 | OIDC / Keycloak + PKCE/DPoP-ready | 用户同意、显式 scope、可撤销令牌 |
| 网络层 | [tailcat](https://github.com/tailscale/tailcat) v0.8.0 | `tc...` 带外地址、WireGuard PSK、serve 端 `--allow` nodekey 白名单 |
| 编排层 | A2A（Agent Card / Task） | 能力发现与委派 |
| 传输层 | AG-UI 1.0（官方 runtime + HTTP/SSE） | 标准 run/tool/state/reasoning/custom 事件流 |
| 呈现层 | A2UI 1.0（官方 core / catalog / React renderer） | UI 即数据、官方表达式、组件白名单、无 DOM 注入 |

- **Agent 自我优化（Harness²）**——模型权重冻结，只改 8 类可编辑 harness 组件：
  任务内 INV/DOM 双路提案、依证据探测与合成，跨任务沉淀经验库。默认使用确定性离线 mock，
  真实模型需显式配置且受主机白名单约束。见 `/api/harness/*` 与 `harness/base/`。
- **双门访问控制**——网络门（客户端 nodekey 位于 tailcat `serve --allow` 白名单）与授权门
  （令牌合法、未撤销、具备所需 scope）必须**同时**通过；任一失效即拒绝。因此
  令牌泄露但不在白名单、或公钥在白名单却无合法令牌，都无法越权访问资源。
- **本地令牌验签**——JWKS 300s TTL 缓存，`kid` 未命中强制刷新一次；签名、`iss`、
  `aud`、`exp`/`iat`、scope 与 `jti` 撤销表全部在校验范围内，通过后才放行。
- **按 scope 委派**——默认只申请 `mcp:read`；`mcp:write` 仅用于演示「scope 不足即拒绝」
  的负例。能力由 Agent Card 的能力白名单约束。
- **A2UI，零代码执行**——组件与属性在进入状态前按官方组件/属性白名单校验；未知类型、
  额外字段、悬空子节点引用、危险键与超限 payload 都会以可见原因拒绝。官方 core 负责
  表达式求值，渲染器从不求值字符串（无 `eval` / `dangerouslySetInnerHTML`）。
- **显式、可观察的降级**——缺少 tailcat 二进制或 Keycloak 时，退回进程内 dev 签发方
  与不安全回环隧道，但仅在显式开启时生效（`LOOP_AUTH_MODE=dev`、
  `LOOP_ALLOW_INSECURE_TUNNEL=1`）。降级出现在 `/api/status` 中，安全语义**不会**被放宽。

`loop` 同时提供「**稳定内核 + 通用组件 + 领域插件**」三层平台：
`src/loop/contracts/`（四要素信封 + 内存存储 SPI）、`src/loop/components/`（13 项通用能力）、
`src/loop/plugins/`（清单校验、生命周期、AgentCard 技能合并）与 `ops-screen/`
（独立彩色 3D 大屏）。垂直领域通过插件定制，内核安全语义从不被修改。

- **四要素贯穿**——所有 AI 输出包含结论、推理链、证据、置信度；低置信度（`<0.6`）
  或降级产出强制进入人工闸口，且禁止定稿。
- **三道强制闸口**——派单前、报告前、入库前，由 workflow 状态机保证，插件不可关闭。
- **插件绝不绕过双门**——所有资源访问仍只经唯一 `Guard.verify_request(...)`；
  插件技能在 Agent Card 中声明（`plugin_of`），未声明技能返回 `CAPABILITY_DENIED`。
- **独立运维大屏**——`make screen-build` 构建 `ops-screen/`；彩色色板通过
  `color-scheme: only dark` 隔离，不污染工作台单色设计令牌。
- **可切换存储后端**——`memory`（默认、离线）、`postgres`（以 OAuth `sub` 做行级隔离）与
  `agentmem`（HTTP `/v1` 提供 Knowledge + RAG），由 `LOOP_STORAGE_BACKEND` 选择。插件在
  各模式下使用同一套 SPI；双门判定永不委托给数据库或外部服务。
- **外部系统集成**——compute / monitor / ticket / notify 四类适配器，带主机名出口白名单与
  独立 Bearer 凭据；未配置 URL 时返回确定性 mock、零 socket，配置后 fail-closed 且错误红化。
  用 `LOOP_PLUGIN_PACK=integrations` 启用样例插件包；出站调用不赋予资源权限，双门判定仍在 `mcp.guard`。

<div align="right">

[![][back-to-top]](#readme-top)

</div>

## 📸 快照

控制台 —— 四层状态、实时双门判定与 A2UI 画布同屏呈现：

![loop 控制台 —— 指标画布](screenshots/en/03-metrics-canvas.png)

<details>
<summary><kbd>全部 8 个状态 · English / 简体中文</kbd></summary>

| # | 状态 | English | 简体中文 |
| --- | --- | --- | --- |
| 01 | 未授权控制台 | [PNG](screenshots/en/01-unauthorized.png) | [PNG](screenshots/zh/01-未授权.png) |
| 02 | 已完成授权 | [PNG](screenshots/en/02-authorized.png) | [PNG](screenshots/zh/02-已授权.png) |
| 03 | 指标画布（双门 allow） | [PNG](screenshots/en/03-metrics-canvas.png) | [PNG](screenshots/zh/03-指标画布.png) |
| 04 | scope 不足（`SCOPE_DENIED`） | [PNG](screenshots/en/04-scope-denied.png) | [PNG](screenshots/zh/04-范围拒绝.png) |
| 05 | 移除对端（`PEER_NOT_ALLOWED`） | [PNG](screenshots/en/05-peer-not-allowed.png) | [PNG](screenshots/zh/05-对端拒绝.png) |
| 06 | 审计四象限 | [PNG](screenshots/en/06-audit-quadrants.png) | [PNG](screenshots/zh/06-审计四象限.png) |
| 07 | 令牌已撤销 | [PNG](screenshots/en/07-token-revoked.png) | [PNG](screenshots/zh/07-令牌已撤销.png) |
| 08 | 撤销后失权 | [PNG](screenshots/en/08-lost-authorization.png) | [PNG](screenshots/zh/08-授权已失效.png) |

</details>

截图由 `screenshots/screenshot.sh`（`make screenshots`，Playwright + Chromium）对着运行实例生成。

<div align="right">

[![][back-to-top]](#readme-top)

</div>

## ⌨️ 开发

前置依赖：Python 3.12 + [uv](https://docs.astral.sh/uv/)、Node ≥20.19，以及可选的
[Keycloak](https://www.keycloak.org/) 容器（固定 tag）。

```bash
make setup         # uv sync、前端依赖（控制台 + 大屏）、白名单/PSK、tailcat 探测
make up            # Keycloak（可选）→ 后端（API + MCP + 隧道）→ 控制台前端
make backends-up   # 可选 PostgreSQL + agentmem 服务（compose profile）
make build         # 控制台：tsc --noEmit && vite build
make screen-build  # 运维大屏：tsc --noEmit && vite build（独立 3D 工程）
make down          # 停止后端、前端与 Keycloak，清理 artifacts/ 下的 PID 文件
```

再次启动前，或端口 8000 / 5173 已被占用时，先运行 `make down`：它会停止后端与 Vite
开发服务器（若已启动 Keycloak 则一并停止容器），并清理 `artifacts/` 下的 PID 文件。

没有 Keycloak 或没有 tailcat 二进制时仍可完整演示：

```bash
export LOOP_AUTH_MODE=dev            # 进程内 HS256 签发，验签/scope/撤销均为真实判定
export LOOP_ALLOW_INSECURE_TUNNEL=1  # 使用回环代理，状态显示 e2e_encrypted=false
make up                              # 后端（API :8000 + MCP :9100 + 隧道）+ Vite 开发服务器（:5173）
```

控制台：<http://127.0.0.1:5173>。降级始终是**显式**的：出现在 `/api/status` 与控制台的
网络面板中；双门、scope、撤销等安全语义**不会**被放宽。

<div align="right">

[![][back-to-top]](#readme-top)

</div>

## 🧪 测试

```bash
make test         # pytest：546 个用例、语句与分支覆盖率 100%，含 AG-UI 1.0、A2UI 1.0、存储后端、平台插件、harness 自我优化与双门安全断言
make demo         # API 级端到端冒烟（真实 AG-UI HTTP/SSE，6 项断言）
make e2e          # 浏览器流程：同意 → A2UI 1.0 多 surface 渲染 → 平台 API → 闸口/能力负例 → 插件卸载 → 双门负例 → 撤销（34 项基线；启用 LOOP_PLUGIN_PACK=integrations 时 35 项；LOOP_E2E_AUTH_MODE=keycloak 走真实登录/同意页为 36/37 项；大屏可达时追加 smoke）
make screenshots  # 自动截图：8 个控制台状态写入 screenshots/en/ 与 screenshots/zh/（PNG）
make impeccable   # 前端渲染检查（源码扫描；可选实时渲染扫描）
```

`make e2e` 用真实 Chromium 跑通整条控制台流程，并通过 UI 端到端验证安全模型。若缺少
浏览器或必要的系统库，脚本会打印 **SKIP** 并以 0 退出；设置 `LOOP_E2E_STRICT=1` 可将其
转为硬失败。失败时写入 `artifacts/e2e-console.png`。离线环境变量（`LOOP_AUTH_MODE=dev`、
`LOOP_ALLOW_INSECURE_TUNNEL=1`）同样适用于浏览器流程——只替换签发方与网络底座，双门、
scope 与撤销判定不变。若 `LOOP_E2E_SCREEN_URL` 指向正在运行的运维大屏（默认
`http://127.0.0.1:4173`），脚本还会 smoke 检查其标题、核心指标与模式切换；否则跳过该步骤。

### 断言清单

| 场景 | 期望 |
| --- | --- |
| 合法 peer + 合法 `mcp:read` 令牌 | 放行 |
| 合法 peer + 无令牌 | 拒绝 `NO_TOKEN` |
| 合法 peer + 无 `mcp:write` 令牌调用写入 | 拒绝 `SCOPE_DENIED` |
| 令牌已撤销 | 拒绝 `TOKEN_REVOKED` |
| peer 移出白名单 | 拒绝 `PEER_NOT_ALLOWED` |
| 未知组件 / 额外字段 / 危险键 / 超限 payload | A2UI 1.0 官方 core + 宿主安全层拒绝 |
| Agent Card 未声明该 skill | 拒绝 `CAPABILITY_DENIED` |

### 前端渲染检查

loop 采用 [Impeccable](https://www.impeccable.style) 作为前端渲染检查器，与 modern-web-guidance
互补。`web/DESIGN.md` 与 `web/.impeccable/config.json` 把控制台刻意的高密度、深色、品牌青/紫
设计系统登记为契约，使检查只报真实缺陷，而非把刻意的美学当问题。

- `make impeccable` — 源码扫描（无需浏览器）
- `make impeccable URL=http://localhost:5174` — 同时跑实时渲染扫描
  （需 dev server 与 Chromium；自动复用 Playwright 缓存）
- `make impeccable URL="http://localhost:5174 http://localhost:5174/fixture.html"` —
  扫描多个页面；fixture 固定渲染四要素卡片（控制台只在 AI 结论出现后才渲染它）。
  它仅由 dev server 提供，不进入 `web/dist` 与生产镜像
- `npm --prefix web run impeccable` / `impeccable:render` — 更底层的脚本
- 任意 finding（含 advisory）都会让 `make impeccable` 以 1 退出；CI 设置
  `LOOP_IMPECCABLE_STRICT=1`，找不到 Chromium 直接失败而不是跳过；默认 e2e 矩阵
  复用已启动的 dev server 与 Chromium 同时扫描控制台与 fixture。

<div align="right">

[![][back-to-top]](#readme-top)

</div>

## 📦 发布

loop 以单个容器镜像交付。本地构建即可体验生产打包：

```bash
docker build -t loop:dev .             # Node 22 构建前端 → python 3.12 + uv frozen
docker run --rm -p 8000:8000 loop:dev  # 容器内 LOOP_HOST=0.0.0.0；隧道为不安全回环
```

<div align="right">

[![][back-to-top]](#readme-top)

</div>

## 📝 许可证

MIT.

<div align="right">

[![][back-to-top]](#readme-top)

</div>

## 🤝 工程约定

本仓库遵循 Harness Engineering：

- [`AGENTS.md`](AGENTS.md)：Agent 工程上下文入口与目录索引
- [`requirements.md`](requirements.md)：需求规格（功能边界 / 异常 / 验收，人审后编码）
- [`task.md`](task.md)：实施清单

更详细的参考在 [`docs/`](docs) 下：

- [docs/architecture.md](docs/architecture.md) — 分层设计与数据流
- [docs/protocol.md](docs/protocol.md) — AG-UI 1.0、A2UI 1.0、MCP Apps、Agent Card
- [docs/security.md](docs/security.md) — 四层边界、威胁模型、审计字段
- [docs/runbook.md](docs/runbook.md) — 版本固定、端口、排错
- [docs/web-guidance.md](docs/web-guidance.md) — 前端权威指南（来自
  [GoogleChrome/modern-web-guidance](https://github.com/GoogleChrome/modern-web-guidance)）

<div align="right">

[![][back-to-top]](#readme-top)

</div>

---

<div align="center">

Copyright © 2026 [ariacompute][org]. <br/>
This project is [MIT](./LICENSE) licensed.

</div>

<!-- LINK GROUP -->

[org]: https://github.com/ariacompute
[releases]: https://github.com/ariacompute/loop/releases
[issues]: https://github.com/ariacompute/loop/issues
[ci]: https://github.com/ariacompute/loop/actions/workflows/ci.yml
[stars]: https://github.com/ariacompute/loop/stargazers
[forks]: https://github.com/ariacompute/loop/network/members
[license]: ./LICENSE
[docker]: https://github.com/ariacompute/loop/blob/main/Dockerfile
[badge-release]: https://img.shields.io/github/v/release/ariacompute/loop?labelColor=black&style=flat-square
[badge-ci]: https://img.shields.io/github/actions/workflow/status/ariacompute/loop/ci.yml?labelColor=black&style=flat-square
[badge-license]: https://img.shields.io/github/license/ariacompute/loop?labelColor=black&style=flat-square
[badge-stars]: https://img.shields.io/github/stars/ariacompute/loop?labelColor=black&style=flat-square
[badge-forks]: https://img.shields.io/github/forks/ariacompute/loop?labelColor=black&style=flat-square
[badge-docker]: https://img.shields.io/badge/Docker-image-151515?labelColor=black&style=flat-square&logo=docker
[back-to-top]: https://img.shields.io/badge/-BACK_TO_TOP-151515?style=flat-square
