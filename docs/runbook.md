# Runbook

## 1. 前置条件

| 依赖 | 版本/说明 |
| --- | --- |
| Python | 3.12+，使用 `uv` 管理（本机无 pip 亦可） |
| Node | 20+（前端） |
| Docker | 可选；Keycloak 模式需要，Compose v2 |
| Go | 可选；从源码构建 tailcat 时需要 |

## 2. 一键流程

```bash
make setup
make up
make demo
make test
make down
```

`make setup` 会：`uv sync`、`npm install`、创建 `keys/allowed_peers.txt` 与
`keys/tailcat.psk`、尝试构建 `bin/tailcat`、探测 A2UI Python 包。

## 3. 版本锁定

| 组件 | 锁定值 | 说明 |
| --- | --- | --- |
| Keycloak | `quay.io/keycloak/keycloak:26.0` | `docker-compose.yml` |
| a2a-sdk | `1.3.0` | `pyproject.toml` 可选 extra `a2a` |
| FastAPI | `>=0.115` | 由 `uv.lock` 锁定实际版本 |
| pydantic | `>=2.11` | v2 |
| Vite | `5` | 前端 |
| TypeScript | `5` | 前端 |
| Tailwind CSS | `3.4.17` | 前端 |
| tailcat | `LOOP_TAILCAT_REF`（tag/commit） | 必须固定；默认占位 `pin-in-runbook` |

> `bin/tailcat` 缺失或版本前缀不匹配时，运行时**硬错误**并提示修复方式。
> 仅当显式 `LOOP_ALLOW_INSECURE_TUNNEL=1` 才使用回环代理，状态中会标注
> `e2e_encrypted=false`。

## 4. 端口

| 用途 | 默认 | 变量 |
| --- | --- | --- |
| API / 控制台后端 | 8000 | `LOOP_API_PORT` |
| 前端开发服务器 | 5173 | `LOOP_WEB_PORT` |
| MCP 资源服务 | 9100 | `LOOP_MCP_PORT` |
| tailcat 本地端点 | 9200 | `LOOP_TC_PORT` |
| Keycloak | 8081 | — |

## 5. 验收命令与期望

```bash
# 单元 + 集成（含五类安全断言）
uv run pytest -q
# 期望：45 passed

# API 级端到端（真实 HTTP/SSE）
make demo
# 期望：授权 / 编排 / 越权拦截 / 撤销 / 网络门 / 健康 全部 ✓
```

对应断言位置：

- `tests/test_guard.py::test_allow_both`
- `tests/test_guard.py::test_deny_missing_token`
- `tests/test_guard.py::test_deny_scope`
- `tests/test_guard.py::test_deny_revoked`
- `tests/test_guard.py::test_deny_peer_not_allowed`
- `tests/test_flow.py`（完整链路、能力拒绝、HTTP 双门）
- `tests/test_a2ui_schema.py`（schema 拒绝路径）

## 6. 前端与浏览器 E2E

### 开发模式

```bash
make up                      # 后端 8000 + vite 5173
# 或只起前端（后端已在运行时）：
cd web && LOOP_API_PORT=8000 npm run dev
```

vite 把 `/api`、`/login`、`/callback`、`/healthz` 代理到后端，因此浏览器视角是同源，
`loop_session` Cookie 可直接生效。后端 `LOOP_WEB_ORIGIN` 由 `LOOP_WEB_PORT` 派生，
**两者必须一致**；`run-demo.sh` 在端口被占用时会直接失败，避免 vite 静默换端口后
OAuth 回调跳到别的应用。

### 页面自检

| 检查点 | 期望 |
| --- | --- |
| 顶栏 auth/tunnel/orchestra/a2ui | 四枚徽章与 `/api/status` 的 `layers` 一致 |
| 未授权状态 | 顶部黄色提示条，「发起授权」可用，编排按钮禁用 |
| 发起编排 | 画布先出现 `Card(root)` + 状态 `Text` + `Input`，随后增量出现 `metrics-card` |
| 双门矩阵 | peer / token / scope 三灯同时为绿才显示 `allow` |
| 撤销授权 | 出现「令牌已撤销」提示，授权卡回到「当前会话没有可用令牌」 |
| 移除白名单对端 | 网络门转红，此后资源请求为 `PEER_NOT_ALLOWED` |

### 浏览器端到端

```bash
make setup                          # 安装后端/前端依赖
playwright-cli install-browser      # 首次：安装 chromium
make e2e                            # 授权 → 渲染 → 交互回传 → 撤销
```

`make e2e` 断言 8 项（控制台加载、授权完成、资源指标渲染、交互回传、四象限、
撤销提示、撤销后 UI 失去授权、后端 `revoked=true`），并输出
`artifacts/e2e-console.png`。

无浏览器或缺少系统库（如 `libnspr4.so`）时，脚本打印 **SKIP** 并以 0 退出；
需要严格模式则 `LOOP_E2E_STRICT=1 make e2e`。此情形下用 `make demo` 完成
API 级等价断言（授权 / 越权 / 撤销 / 网络门），不要误判为通过浏览器验证。

## 7. 排错

### Keycloak 起不来
- 检查 `docker info`、镜像是否可拉取（`quay.io`）。
- `docker compose logs keycloak`；健康检查打 `/health/ready`（管理端口 9000）。
- 拉取过慢：可先 `docker pull quay.io/keycloak/keycloak:26.0`，或直接
  `export LOOP_AUTH_MODE=dev` 走离线模式。

### 登录后仍然 401
- 确认 `LOOP_OAUTH_REDIRECT_URI` 与 Keycloak client 的 redirect URI 完全一致。
- 确认浏览器保存了 `loop_session` Cookie（HttpOnly）。
- 用 `curl -s http://127.0.0.1:8000/api/status` 查看 `auth.mode` 与 `authenticated`。

### 资源访问 503 / 隧道未就绪
- 查看 `artifacts/api.log` 中隧道启动日志。
- 没有 tailcat 二进制：`bash scripts/bootstrap.sh`，或显式
  `export LOOP_ALLOW_INSECURE_TUNNEL=1`。
- 端口冲突：检查 9100/9200 是否被占用。

### 访问被拒（预期行为）
- `NO_TOKEN`：请求未带 `Authorization`。
- `SCOPE_DENIED`：令牌不含该工具所需 scope（例如写入需 `mcp:write`）。
- `TOKEN_REVOKED`：已在 `/api/revoke` 撤销。
- `PEER_NOT_ALLOWED`：peer 不在 `--allow` 白名单，或 `X-Loop-Tunnel-Token` 不匹配。

### A2UI Python 包
- 探测结论在 `artifacts/a2ui-probe.txt`；
  不可安装时使用内置最小 Transport 子集，属预期降级。

### 公共 DERP best-effort
- tailcat 优先直连 UDP，失败才走中继；中继抖动会表现为首次连接变慢。
- 可自建 DERP（`LOOP_TAILCAT_FORWARD_ARGS` 可覆盖转发命令模板）。
