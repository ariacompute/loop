# Runbook

## 1. 前置条件

| 依赖 | 版本/说明 |
| --- | --- |
| Python | 3.12+，使用 `uv` 管理（本机无 pip 亦可） |
| Node | ≥20.19（Vite 8 前端；指南 CLI 需 ≥22） |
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

`make setup` 会：`uv sync`、`npm install`、获取固定版本的 `bin/tailcat`、生成客户端
nodekey 并写入 `keys/allowed_peers.txt`、校验 A2UI 1.0 / AG-UI 1.0 官方依赖。
`LOOP_TAILCAT_REF` 固定为 `v0.8.0`，由 `scripts/fetch-tailcat.sh` 同时校验官方
`checksums.txt` 与仓库内写死的 sha256；拿不到二进制时只打印可执行的降级提示、
**不阻断安装**。安全隧道在运行时仍是硬错误，`make up` 前需安装固定版本的
`bin/tailcat` 并用 bootstrap 生成的 `LOOP_AGENT_PEER_KEY`，或显式
`export LOOP_ALLOW_INSECURE_TUNNEL=1` 走不安全回环（状态标注 `e2e_encrypted=false`）。

运行期由 `tailcat/binary.py:require()` 做真实版本门禁（严格前缀匹配）。真实模式先启动
`tailcat serve --allow=<nodekey 逗号列表> --key=new 9100`——**`--allow` 在这里由 tailcat
的 WireGuard 握手真正执行**，客户端的 `tailcat forward <tc 地址> <本地>:<远端>` 不再带该参数。
serve 打印的 `tc...` 地址写到 `LOOP_TC_ADDRESS_FILE`（默认 `./keys/tailcat.addr`，600），
日志与状态只记指纹。`LOOP_TC_ADDRESS` 用于外部管理的 serve（白名单由外部进程负责）。
`LOOP_ALLOW_INSECURE_TUNNEL=1` 是显式强制降级：即使本机已有合法二进制也只启动回环代理。
`LOOP_AGENT_PEER_KEY` 必须是 `nodekey:<64 hex>`，与 `keys/allowed_peers.txt` 一致；
PSK 由真实 tailcat 生成并编码进 0600 的地址文件；`LOOP_PSK_ENV` 只在显式提供值时兼容注入子进程，缺失不再是启动前置条件。

本栈启动的 tailcat 子进程 PID 写入 `LOOP_TAILCAT_PID_FILE`（默认 `./artifacts/tailcat.pid`，0600），
每行是 `pid:<starttime>`；非 Linux 或读不到 `/proc` 时退化为纯 `pid`。`make up` 另给
backend / 前端进程树注入一次性 `LOOP_STACK_ID` 并写入 `artifacts/stack.id`，`make down`
先按精确 marker 回收本栈进程，再解析 tailcat PID 文件：按令牌 / 可执行文件路径或本栈
父子范围 / 命令行三重校验，任一不符即跳过。全局 `pkill -f vite/python -m loop.app` 已移除，
共享机器上的同名外部进程不会被误杀；过期文件或 PID 复用同样被跳过（可能留下过期文件，
属于有意的 fail-safe）。`make up` 同时等待后端 `/healthz` 与控制台首页返回 200 才退出，
E2E 与截图不必再抢跑；`LOOP_WEB_READY_ATTEMPTS`（默认 40，每次 0.5s）可调前端等待预算，
不影响后端 `/healthz` 超时；Keycloak 模式的 realm 就绪预算同理由
`LOOP_KC_READY_ATTEMPTS`（默认 120，每次 2s）调整，超时仍回落 `dev` 并打印调参提示。

低置信度或降级输出会触发三闸口：AG-UI 收到 `CUSTOM(loop:gate)` 后，
在审批弹窗中点「确认通过」会向 `POST /api/gates/{task_id}/decision` 回写决定；
拒绝、超时或跨主体回写均返回 `GATE_REQUIRED`，不会定稿。
闸口决定存储是进程内单例（构造时绑定 pid）：单 worker 之外没有共享后端，跨进程回写直接
fail-closed；多 worker 部署必须先引入共享 gate store，不得靠多实例各自的内存副本冒充审批。

## 3. 版本锁定

| 组件 | 锁定值 | 说明 |
| --- | --- | --- |
| Keycloak | `quay.io/keycloak/keycloak:26.0` | `docker-compose.yml` |
| a2a-sdk | `1.3.0` | `pyproject.toml` 可选 extra `a2a` |
| FastAPI | `>=0.115` | 由 `uv.lock` 锁定实际版本 |
| pydantic | `>=2.11` | v2 |
| Vite | `8.3.8` | 前端（Rolldown；Node ≥20.19；`npm audit` 为 0） |
| TypeScript | `5` | 前端 |
| Tailwind CSS | `3.4.17` | 前端 |
| tailcat | `v0.8.0` | `LOOP_TAILCAT_REF` 默认值；`scripts/fetch-tailcat.sh` 双重 sha256 校验 |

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
# 单元 + 集成（含五类安全断言 + 生产后端 fake/MockTransport）
make test
# 期望：546 passed，语句与分支覆盖率 100%（--cov-branch --cov-fail-under=100）

# API 级端到端（真实 AG-UI HTTP/SSE）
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
- `tests/test_a2ui_expressions.py`（官方表达式与宿主安全限制）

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

`make e2e` 断言 **34 项基线**：控制台加载、授权与状态壳、AgentCard 技能、A2UI 1.0 多 surface/Tabs、
资源指标渲染、审计原生对话框、composer 预设、页脚状态、交互回传、双门 allow、
写操作 `SCOPE_DENIED` 与恢复 allow、未声明能力 `CAPABILITY_DENIED`、平台/catalog/组件 API、
`/api/cards.merged` 一致性、闸口审批未知任务与坏请求 fail-closed、匿名端点 401、
插件卸载后技能即时失效、审计脱敏、harness 状态与经验端点、浏览器触发的离线优化与运行记录、
人工版本提升与 harness 审计脱敏、移除对端后 `PEER_NOT_ALLOWED`、四象限、撤销提示、
撤销后 UI 失去授权、后端 `revoked=true`，并输出 `artifacts/e2e-console.png`。
设置 `LOOP_PLUGIN_PACK=integrations` 启动演示栈时，追加人工闸口正例（低置信度四要素定稿）为 **35 项**。
harness 优化请求使用空样本集，不会写 `EXPERIENCE.md`；生成的 `harness/versions/` 已 gitignore。

Keycloak 自动化路径（真实登录 + 同意页）：

```bash
LOOP_AUTH_MODE=keycloak make up     # 自动启动 Keycloak 26.0 容器并重置 alice 口令
LOOP_E2E_AUTH_MODE=keycloak make e2e
```

测试用户口令由 `LOOP_KC_TEST_PASSWORD` 提供，未设则随机生成并只写入
`artifacts/keycloak-e2e.env`（600，gitignore），不会打印到终端或写进仓库。
浏览器流在 `dev` 模式仍是 34/35 项；`keycloak` 模式追加真实登录/同意页与后端
auth mode 校验为 **36 项**（插件包 **37 项**）。`scripts/e2e.sh` 会先用
`/api/status.auth.mode` 校验浏览器流与后端模式一致，不一致按 `LOOP_E2E_STRICT` SKIP/硬失败。
Keycloak 模式下 `make up` 最多轮询 realm 240s（120 × 2s，`LOOP_KC_READY_ATTEMPTS` 可调）。
WSL2 冷启动（Quarkus 增强 + H2 schema 初始化 + realm 导入）实测 85–180s，默认预算已覆盖；
更慢的机器可继续抬高，或先 `docker compose up -d keycloak` 等到
`http://127.0.0.1:8081/realms/loop` 返回 200 再 `make up`。
CI 的 `e2e-keycloak` job 独立跑这条路径（默认 `e2e` 矩阵仍只跑 dev）。
`deploy/keycloak/realm-loop.json` 为 Keycloak 26 显式配置了 `oidc-sub-mapper`（访问令牌
`sub`）与 `oidc-audience-mapper`（`aud=loop-agent`）；二者缺失会分别触发
`NONCE_MISMATCH` 与 `WRONG_AUDIENCE`，属预期 fail-closed 行为。
真实 tailcat 隧道下移除白名单对端会被 serve 在握手阶段拒绝，浏览器负例断言相应为
`MCP_UNREACHABLE`；回环模式仍断言 `PEER_NOT_ALLOWED`。

无浏览器或缺少系统库（如 `libnspr4.so`）时，脚本打印 **SKIP** 并以 0 退出；
需要严格模式则 `LOOP_E2E_STRICT=1 make e2e`。此情形下用 `make demo` 完成
API 级等价断言（授权 / 越权 / 撤销 / 网络门），不要误判为通过浏览器验证。

### 自动截图

自动截图复用与 `make e2e` 相同的浏览器与就绪前置条件（`make up` 需先运行）：

```bash
make screenshots                       # 同时写 PNG 到 screenshots/en/ 与 screenshots/zh/
LOOP_SHOT_LANGS=en make screenshots    # 可选：只输出英文目录（兼容单数 LOOP_SHOT_LANG）
```

`make screenshots` 调用 `screenshots/screenshot.sh`，由 `screenshots/screenshot-flow.js`
驱动 Chromium 依次捕获 8 个状态；每个状态在 `en/` 与 `zh/` 各保存一张 `.png`。
控制台 UI 目前只有英文，`zh/` 采用本地化文件名：

| # | 状态 | English | 简体中文 |
| --- | --- | --- | --- |
| 01 | 未授权控制台 | `01-unauthorized.png` | `01-未授权.png` |
| 02 | 完成 OAuth 授权 | `02-authorized.png` | `02-已授权.png` |
| 03 | A2UI 指标画布，双门 allow | `03-metrics-canvas.png` | `03-指标画布.png` |
| 04 | 写操作触发 `SCOPE_DENIED` | `04-scope-denied.png` | `04-范围拒绝.png` |
| 05 | 移除白名单对端后 `PEER_NOT_ALLOWED` | `05-peer-not-allowed.png` | `05-对端拒绝.png` |
| 06 | 授权与审计页四象限矩阵 | `06-audit-quadrants.png` | `06-审计四象限.png` |
| 07 | 撤销令牌提示 | `07-token-revoked.png` | `07-令牌已撤销.png` |
| 08 | 撤销后 UI 失权 | `08-lost-authorization.png` | `08-授权已失效.png` |

截图脚本与 en/zh PNG 快照都位于 `screenshots/` 并入库（README 直接引用）；
`make clean` 不删除这些快照。缺浏览器同样打印 **SKIP** 并以 0 退出，
`LOOP_E2E_STRICT=1 make screenshots` 可转为硬失败。

流程末尾会移除白名单对端并撤销令牌，这些是后端进程内状态；**再次截图前需
`make down && make up` 重置**（与 `make e2e` 相同）。脚本在检测到允许 peer 数为 0 时会
直接报错并提示重置，避免产出半套截图。

截图流程在页面加载时冻结时钟并以 reduced-motion 走同步视图切换回退；4s 周期状态 /
审计轮询被暂存为回调，抓帧前按需刷新并等待 JSON 请求 idle（交互后的显式刷新不受影响），
`/api/status` 的 token expiry 在响应边界归一化，因此倒计时不再随重启漂移，也无需再钉住
进度条。强制长列表行参与布局以消除约 2px 的 remembered-size 抖动，并等待字体就绪。
每次抓帧前关闭残留 dialog、隐藏 toast、归一化指纹 / task id / 时间 / seq / 消息计数文本；
Chromium 以固定字体 / GPU 参数启动，落盘前后各要求连续三帧字节一致，落盘后由
`screenshots/quantize-png.py` 以 dev 依赖 Pillow 做偏移量化 + 3×3 中值滤波消除 1–3 级栅格噪声，
超过 10 次仍不稳即 `SHOT_FAIL`。因此 `06-audit-quadrants.png` 不再被模态遮罩随机覆盖，`07-token-revoked.png`
不再出现同一姿态下的两种变体。复核可复现性时，两次运行之间必须重启栈；判据是跨重启
差异 ≤ 10 px / 图、单通道 ≤ 3，且不得出现文字或布局位移。
同一轮内 en/zh 两张必须逐字节一致（同一帧写出）；`sha256sum` 可用于快速筛查，
字节不同时再做像素级复核，不能仅凭哈希判定失败。

## 7. 生产存储后端（可选）

默认 `LOOP_STORAGE_BACKEND=memory` 无需任何外部服务。生产后端显式开启，二者互不影响双门语义。

| 后端 | 取值 | 依赖 | 凭据变量（只存变量名） |
| --- | --- | --- | --- |
| 内存（默认） | `memory` | 无 | — |
| PostgreSQL/RLS | `postgres` | PostgreSQL 14+ | `LOOP_PG_DSN_ENV` |
| agentmem | `agentmem` | agentmem HTTP `/v1` | `LOOP_AGENTMEM_TOKEN_ENV` |

未知 backend 或缺少对应凭据环境变量名时**启动即失败**（`CONFIG_INVALID`），不会静默降级。

### 本地起后端

```bash
make backends-up    # docker compose --profile backends up -d postgres agentmem
make backends-down  # 停止并清理
```

`docker-compose.yml` 的 `backends` profile 内含 `postgres`（带 `loop-pgdata` 卷）与 `agentmem`
服务。连接信息通过 `.env` 注入：

```bash
LOOP_STORAGE_BACKEND=postgres       # 或 agentmem
LOOP_PG_DSN_ENV=LOOP_PG_DSN         # 该变量的值才是真实 DSN，不写入仓库
LOOP_PG_MIGRATIONS_DIR=./migrations
LOOP_AGENTMEM_BASE_URL=http://127.0.0.1:8080
LOOP_AGENTMEM_TOKEN_ENV=LOOP_AGENTMEM_TOKEN   # 该变量的值是独立 Bearer，非用户令牌
LOOP_AGENTMEM_TIMEOUT=5.0
LOOP_AGENTMEM_TOP_K=20              # ≤100
```

### 迁移与 RLS

- PostgreSQL 迁移脚本在 `migrations/001_storage.sql`（表 + RLS 策略）与 `002_indexes.sql`
  （索引），**幂等**（`CREATE TABLE IF NOT EXISTS` / `INSERT ... ON CONFLICT DO NOTHING`），
  按文件名顺序在后端装配时执行。
- RLS 主体来自 OAuth `sub`：AG-UI 请求期写入 `current_subject`，事务内参数化执行
  `SELECT set_config('app.subject', %s, true)`，策略用 `current_setting('app.subject', true)` 过滤。
- RLS 只做行隔离，**双门判定仍在 `mcp.guard`**；不要把 RLS 当作第二套授权逻辑。
- **连接 DSN 必须用非 superuser、无 `BYPASSRLS` 的普通角色**：这类特权角色会绕过全部
  RLS 策略（`FORCE ROW LEVEL SECURITY` 也拦不住 superuser），行隔离会静默失效。CI 的
  PostgreSQL job 用 `POSTGRES_USER` 仅做迁移/DDL，另建 `loop_app` 普通角色跑数据面
  隔离断言，并在断言前检查 `rolsuper OR rolbypassrls` 为假，避免测试变成假阳性。

### 排错

- `PG_UNAVAILABLE`：检查 `LOOP_PG_DSN_ENV` 指向的环境变量是否已设置且可达、迁移是否成功；
  错误消息已红化，不会打印 DSN。
- `AGENTMEM_UNAVAILABLE`：检查 `LOOP_AGENTMEM_BASE_URL` 与 `LOOP_AGENTMEM_TOKEN_ENV` 指向的
  Bearer；401/404/5xx/超时/坏 JSON 都会映射为此码，不透传后端 stderr。
- 后端不可用一律 fail-closed，不会回退到内存；需要离线请显式设 `LOOP_STORAGE_BACKEND=memory`。
- `/api/status` 与 `layer_health()["contracts"]["storage"]` 只暴露 `storage.backend` 摘要，
  不含 DSN / Bearer 明文。

## 8. 外部系统集成（可选）

默认不开 socket：四类外部系统（compute / monitor / ticket / notify）的 URL 未配置时，
`AdapterHub.dispatch()` 返回确定性 mock，不读 Bearer。要接真实系统时：

```bash
LOOP_EGRESS_ALLOWED_HOSTS=compute.example.com,monitor.example.com  # 必需：裸主机名
LOOP_ADAPTER_TIMEOUT=5.0
LOOP_INT_COMPUTE_URL=https://compute.example.com/api
LOOP_INT_COMPUTE_TOKEN=<compute bearer>        # 仅运行时读取，不写进仓库
LOOP_INT_MONITOR_URL=https://monitor.example.com/v1
LOOP_INT_MONITOR_TOKEN=<monitor bearer>
# ticket / notify 同理
LOOP_PLUGIN_PACK=integrations                    # 可选：安装样例插件包技能
```

- 配了任一 `LOOP_INT_*_URL` 却没设 `LOOP_EGRESS_ALLOWED_HOSTS` 会**启动即失败**（fail-closed）。
- 主机名白名单未命中 → `EGRESS_DENIED`；非法 URL / 空 Bearer → `ADAPTER_CONFIG_INVALID`；
  401/404/5xx、超时、坏 JSON → `ADAPTER_UNAVAILABLE`，错误消息不回显 URL / token。
- 样例插件包仅在 `LOOP_PLUGIN_PACK=integrations` 时安装；默认插件注册数不变，e2e 选择器不受影响。
- 排错：先看 `/api/status` 的 `layers.adapters`（只有 kind 数与白名单主机数，无凭据）；
  用 `httpx.MockTransport` 的离线测试覆盖成功与全部异常路径。

## 9. 容器镜像

镜像由 `release.yml` 在 GitHub Release 发布（`published`）时构建，多架构
（`linux/amd64` + `linux/arm64`），同时推送到三处：

| Registry | 镜像 | tag |
| --- | --- | --- |
| DockerHub | `docker.io/<DOCKERHUB_USERNAME>/loop` | `<version>` / `latest` / `sha-<7 位提交>` |
| Quay.io | `quay.io/<QUAY_NAMESPACE>/loop` | `<version>` / `latest` / `sha-<7 位提交>` |
| GHCR | `ghcr.io/ariacompute/loop` | `<version>` / `latest` / `sha-<7 位提交>` |

`<QUAY_NAMESPACE>` 由 `QUAY_USERNAME` 归一化得到：去掉首尾空白、去掉 Quay 机器人账号的
`<namespace>+<robot>` 后缀、转小写。登录仍用原始 `QUAY_USERNAME`；若把带 `+` 的登录名
直接拼进镜像 tag，buildx 会报 `invalid reference format`。

`<version>` 取自 release tag 去掉 `v` 前缀，不会回退 Dockerfile 的 `dev` 哨兵。
发布前会先在 runner 上以 amd64 起容器做冒烟（`/healthz` 有响应且首页是控制台），
冒烟失败则不推送任何 tag。

```bash
docker run --rm -p 8000:8000 ghcr.io/ariacompute/loop:latest
# 控制台 http://127.0.0.1:8000 ，API 同端口，MCP 在容器内 9100
```

镜像内已构建前端产物（`/app/web/dist`），因此不再需要 `npm run dev`。

### 安全姿态（务必先读）

镜像**不含 tailcat 二进制**（固定 ref 为 `v0.8.0`，下载与校验留给宿主机），所以镜像
显式设置 `LOOP_ALLOW_INSECURE_TUNNEL=1`：隧道退化为进程内回环代理，
`/api/status` 的 `e2e_encrypted=false`。默认 `LOOP_AUTH_MODE=dev` 便于离线演示。

需要真实 WireGuard E2E 时：

```bash
docker run --rm -p 8000:8000 \
  -v "$PWD/bin/tailcat:/app/bin/tailcat:ro" \
  -e LOOP_ALLOW_INSECURE_TUNNEL=0 \
  -e LOOP_AUTH_MODE=keycloak -e LOOP_KC_URL=http://<keycloak>:8081 \
  -e LOOP_TAILCAT_PSK \
  -v "$PWD/keys/allowed_peers.txt:/app/keys/allowed_peers.txt:ro" \
  ghcr.io/ariacompute/loop:latest
```

白名单与审计产物在镜像内位于 `/app/keys/allowed_peers.txt`（预置
`peer-loop-agent-dev`）与 `/app/artifacts/audit.jsonl`，需要持久化审计时挂载
`/app/artifacts`。

### 本地构建

```bash
docker build -t loop:dev .
docker run --rm -p 8000:8000 loop:dev
```

`.dockerignore` 已排除 `.git`、`.venv`、`web/node_modules`、`keys/`、`bin/`、
`artifacts/`，镜像内自行重建白名单与审计目录。

### 流水线所需 secrets

| 名称 | 用途 |
| --- | --- |
| `DOCKERHUB_USERNAME` / `DOCKERHUB_TOKEN` | 推送 DockerHub，token 需 write 权限 |
| `QUAY_USERNAME` / `QUAY_TOKEN` | 推送 Quay.io，token 需 write 权限；登录名可为 `<namespace>+<robot>` |
| `ARIACOMPUTE_TOKEN` | 推送 GHCR 的 GitHub PAT，需 `packages: write` |

CI（`ci.yml`）不接触任何 secret，十一个 job 分别是 ruff 静态检查、pytest、
覆盖率报告、真 PostgreSQL 迁移/RLS 断言、vendored catalog sha256 比对、
前端构建 + `mwg:scan`（仅提示）、独立大屏构建、Playwright E2E（dev）、
Playwright E2E（Keycloak 登录+同意）、Impeccable 源码扫描 + e2e 作业默认矩阵对控制台与
四要素卡片 fixture 的渲染扫描与仓库策略检查（凭据不入库、前端零代码执行、
A2UI 1.0 / AG-UI 1.0 官方依赖锚点）。CI 置 `LOOP_IMPECCABLE_STRICT=1`：找不到 Chromium
即失败，不再静默跳过渲染门禁。

## 10. 排错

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
- `PEER_NOT_ALLOWED`：peer 不在 `tailcat serve --allow` nodekey 白名单，或与 `X-Loop-Tunnel-Token` 不匹配。隧道层与 `mcp.guard` 共用同一份白名单，真实隧道下未授权客户端在 WireGuard 握手阶段即被拒绝。

### A2UI / AG-UI 官方包
- `artifacts/a2ui-probe.txt` 记录硬依赖校验结果，不再表示降级可用性；
- 后端版本由 `uv.lock` 固定：`ag-ui-protocol==1.0.0`、`a2ui-core==0.6.0`、
  `a2ui-agent-sdk==0.11.0`；版本不匹配先 `uv sync`；
- 前端版本由 `web/package-lock.json` 固定：`@ag-ui/client`、`@a2ui/web_core`、
  `@a2ui/react`、`@a2ui/catalog-mcp`；版本不匹配先 `npm --prefix web ci`。

### npm audit
- 前端固定 Vite `8.3.8`（Rolldown）+ `@vitejs/plugin-react` `6.3.0`，
  `npm --prefix web audit` 为 **0 vulnerabilities**；升级时需同步锁文件与插件版本。
- `make setup` 用 `--no-audit --no-fund --loglevel=error` 避免把低于 22 的 Node 上
  `modern-web-guidance`（可选 CLI）的 `EBADENGINE` 混进主链路日志；
  需要复核时单独执行 `npm --prefix web audit`。

### 公共 DERP best-effort
- tailcat 优先直连 UDP，失败才走中继；中继抖动会表现为首次连接变慢。
- 可自建 DERP（`LOOP_TAILCAT_FORWARD_ARGS` 可覆盖转发命令模板）。

## 11. Harness 自我优化

默认 `LOOP_HARNESS_ENABLED=1`、`LOOP_HARNESS_LLM_PROVIDER=mock`，启动零 socket。
`harness/base/` 是种子组件，`harness/versions/` 保存采纳版本，`harness/library/EXPERIENCE.md` 是经验权威源。

```bash
# 离线触发一轮（需先 GET /login 获取会话 cookie）
curl -b cookies.txt -X POST http://127.0.0.1:8000/api/harness/optimize \
  -H 'Content-Type: application/json' \
  -d '{"task_id":"t1","category":"ops","samples":[{"id":"a","expected":"problem"}]}'

curl http://127.0.0.1:8000/api/harness/status
curl http://127.0.0.1:8000/api/harness/experience?category=ops
```

接真实模型时设置 `LOOP_HARNESS_LLM_PROVIDER=openai`、`LOOP_HARNESS_LLM_BASE_URL`、
`LOOP_HARNESS_LLM_MODEL`、`LOOP_HARNESS_LLM_ALLOWED_HOSTS=<主机名>`，
并把 Bearer 写入 `LOOP_HARNESS_LLM_KEY_ENV` 指向的环境变量；仓库只保存变量名。

排错：候选被拒看 `HARNESS_PATCH_REJECTED` 与审计 `reason_code`；`HARNESS_RUN_NOT_FOUND`
表示 run_id 不在当前进程；`GATE_REQUIRED` 表示采纳置信度不足，需 `auto_approve` 或人工提升版本；
`EGRESS_DENIED` 表示模型出口主机名未白名单。任何失败都保留原 harness，不会降级定稿。
