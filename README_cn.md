# loop（中文说明）

**Agent OAuth + tailcat + A2A + A2UI — 端到端安全 PoC。**

`loop` 把四层能力串成一条可观察的交互闭环，并验证唯一的安全不变量：

> 资源只有在**网络门**（peer 公钥位于 tailcat `--allow` 白名单）**且**
> **授权门**（令牌合法、未撤销、具备所需 scope）同时通过时才可访问。

| 层 | 技术 | 职责 |
| --- | --- | --- |
| 授权层 | OIDC / Keycloak + PKCE | 用户同意、显式 scope、可撤销令牌 |
| 网络层 | [tailcat](https://github.com/tailscale/tailcat) | `tc...` 带外地址、WireGuard PSK、`--allow` 公钥白名单 |
| 编排层 | A2A（Agent Card / Task） | 能力发现与委派 |
| 呈现层 | A2UI 最小子集 | UI 即数据、schema 校验、组件白名单、零代码执行 |

```
Browser (React + TS)
  └─ A2UI renderer  ←SSE──  API (FastAPI)
                              └─ Orchestrator (A2A) → Specialist
                                                        └─ tunnel (tailcat) → MCP server
                                                                                └─ Guard: network ∧ auth
```

## 快速开始

```bash
make setup     # uv sync、前端依赖、白名单/PSK、构建或探测 tailcat
make up        # Keycloak（可选）→ 后端（API + MCP + 隧道）→ 前端
make demo      # API 级端到端冒烟（真实 HTTP/SSE）
make test      # pytest：175 个用例（覆盖率 100%），含双门安全断言
make e2e       # 浏览器流程：同意 → 流式渲染 → 双门负例 → 撤销
make down
```

控制台：<http://127.0.0.1:5173>

### 离线模式

没有 Keycloak 或没有 tailcat 二进制时仍可完整演示：

```bash
export LOOP_AUTH_MODE=dev              # 进程内 HS256 签发，验签/scope/撤销均为真实判定
export LOOP_ALLOW_INSECURE_TUNNEL=1    # 使用回环代理，状态显示 e2e_encrypted=false
make demo
```

降级始终是**显式**的：出现在 `/api/status` 与控制台网络面板中；
双门、scope、撤销等安全语义**不会**被放宽。

## 断言清单

| 场景 | 期望 |
| --- | --- |
| 合法 peer + 合法 `mcp:read` 令牌 | 放行 |
| 合法 peer + 无令牌 | 拒绝 `NO_TOKEN` |
| 合法 peer + 无 `mcp:write` 令牌调用写入 | 拒绝 `SCOPE_DENIED` |
| 令牌已撤销 | 拒绝 `TOKEN_REVOKED` |
| peer 移出白名单 | 拒绝 `PEER_NOT_ALLOWED` |
| 未知组件 / 额外字段 / 非法属性 | A2UI schema 拒绝 |
| Agent Card 未声明该 skill | 拒绝 `CAPABILITY_DENIED` |

## 浏览器 E2E

`make e2e` 用真实 Chromium 跑通整条控制台流程，并通过 UI 端到端验证安全模型。
它需要先启动整套服务（`make up`）并一次性安装浏览器：

```bash
playwright-cli install-browser     # 首次：下载 Chromium
make up                          # 后端（API + MCP + 隧道）+ Vite 开发服务器
make e2e                         # 同意 → 流式渲染 → 双门负例 → 撤销
```

若缺少浏览器或必要的系统库，脚本会打印 **SKIP** 并以 0 退出；设置 `LOOP_E2E_STRICT=1`
可将其转为硬失败。失败时写入 `artifacts/e2e-console.png`。离线环境变量
（`LOOP_AUTH_MODE=dev`、`LOOP_ALLOW_INSECURE_TUNNEL=1`）同样适用于浏览器流程——
只替换签发方与网络底座，双门、scope 与撤销判定不变。

12 项断言覆盖：控制台加载、授权完成、指标流式渲染（含指标行）、双门徽标 allow、
流式的「重新采集」交互、写操作 `SCOPE_DENIED`、恢复 allow、移除对端后 `PEER_NOT_ALLOWED`、
审计四象限、撤销提示、UI 失去授权、后端 `auth.revoked=true` 且含 `mcp:read`。

## 控制台

深色玻璃拟态控制台包含两个页面，顶栏状态灯直接映射四层健康与双门结果：

| 页面 | 内容 |
| --- | --- |
| 链路控制台 | 授权范围与令牌倒计时、隧道/白名单信息、AgentCard 能力、编排时间线、意图输入、A2UI 渲染画布、双门矩阵、脱敏事件流 |
| 授权与审计 | 逐条 scope「能做什么 / 不能做什么」、撤销与会话控制、四象限双校验用例、只读审计时间线 |

渲染端零 `eval`、零 `dangerouslySetInnerHTML`：只把字符串当文本节点，组件与属性命中
白名单才渲染，未知组件或额外字段在应用消息前即被拒绝。

## 目录

```
src/loop/     后端（oauth / tailcat / a2a / a2ui / mcp）
web/          前端控制台（React + TS + Vite + Tailwind）
tests/        pytest
docs/         架构 / 协议 / 安全 / runbook / web-guidance
scripts/      bootstrap / run-demo / stop-demo / demo / e2e / impeccable
```

## 文档

- [docs/architecture.md](docs/architecture.md) — 分层设计与数据流
- [docs/protocol.md](docs/protocol.md) — A2UI 传输子集、SSE 事件、Agent Card
- [docs/security.md](docs/security.md) — 四层边界、威胁模型、审计字段
- [docs/runbook.md](docs/runbook.md) — 版本固定、端口、排错
- [docs/web-guidance.md](docs/web-guidance.md) — 前端权威指南（来自
  [GoogleChrome/modern-web-guidance](https://github.com/GoogleChrome/modern-web-guidance)），
  先 `make web-guidance` 接入，再用 `npm --prefix web run mwg:search -- "<用例>"` 检索

## 前端渲染检查

loop 采用 [Impeccable](https://www.impeccable.style) 作为前端渲染检查器，与 modern-web-guidance 互补。
`web/DESIGN.md` 与 `web/.impeccable/config.json` 把控制台刻意的高密度、深色、品牌青/紫设计系统
登记为契约，使检查只报真实缺陷，而非把刻意的美学当问题。

- `make impeccable` — 源码扫描（无需浏览器）
- `make impeccable URL=http://localhost:5174` — 同时跑实时渲染扫描
  （需 dev server 与 Chromium；自动复用 Playwright 缓存）
- `npm --prefix web run impeccable` / `impeccable:render` — 更底层的脚本

初次渲染扫描报告 50 条问题：6 处真实的 `low-contrast` 缺陷（`text-slate-500` → `text-slate-400`）
已修复，其余 44 处由 `web/.impeccable/config.json` 中的设计系统契约认可。

## 许可证

MIT © 2026 Aria Compute
