# task.md — loop 实施清单

> 由 `requirements.md` 生成的分步清单，对应 **M1（四层闭环）已全部落地**。
> 统一验收基线：`ruff check src tests scripts` 无告警、`make test` 546 passed（4672 语句 / 1146 分支，覆盖率 100%）、
> `npm --prefix web run mwg:scan` 0 findings、`make impeccable` 源码扫描 `[]`、`make build` 通过、`make demo` 6 项断言、
> `make e2e` 34 项基线断言（`LOOP_PLUGIN_PACK=integrations` 时 35 项；`LOOP_E2E_AUTH_MODE=keycloak` 时 36/37 项；大屏可达时追加 smoke）。
> 生产 PostgreSQL DSN 必须用非 superuser、无 `BYPASSRLS` 的普通角色；管理员连接只做 DDL，
> 跨主体隔离断言不得用管理员身份自证。闸口决定存储为进程内单例，多 worker 必须引入共享后端。
> 用例数历史口径：装 pglast 前为「裸跑 510 passed + 1 skipped」，装 pglast 后为 511 passed；
> pglast 现已成为 dev 依赖，当前基线 546 passed。下方 M0–M23 段落中的数字为当时里程碑记录，不回改。
> 协议 / 安全 / 运行细节不在此复述，分别见 `docs/protocol.md`、
> `docs/security.md`、`docs/runbook.md`。

## M0 — 工程骨架与配置

1. [x] `pyproject.toml`：`requires-python >=3.12`、FastAPI / uvicorn / httpx / pydantic v2 /
   PyJWT / cryptography / python-multipart；`dev` extra 为 pytest + pytest-asyncio；
   `a2a` extra 固定 `a2a-sdk[http-server]==1.3.0`（当前实现不依赖，保留为可选路径）
2. [x] `.env.example`：只列变量名与默认值；`.gitignore` 排除 `.env`、`keys/`、`bin/`、
   `artifacts/`、`.venv`、`node_modules`、`web/dist`、`.playwright-cli/`
3. [x] `src/loop/config.py`：`load_settings` 为启动唯一闸门（`_validate` 校验端口区间与冲突、
   `LOOP_HOST` 用 `ipaddress` 校验）、凭据只存环境变量名、`LOOP_WEB_ORIGIN` 由 `LOOP_WEB_PORT` 派生；
   `LOOP_HOST` 默认 `127.0.0.1`（容器内覆盖为 `0.0.0.0`），`main()` 的 API 监听与 MCP `uvicorn.Config` 均取该值
4. [x] `src/loop/errors.py`：错误码常量 + `LoopError(code, message, http_status, detail)`
5. [x] `src/loop/audit.py`：结构化审计（`ts/seq/layer/action/decision/subject/reason_code/detail`）、
   JSONL 追加 + 800 条环形缓冲、`redact()` 只输出 `prefix:sha256:8`
6. [x] `src/loop/session.py`：`SessionState` / `SessionStore` / `PendingAuth` / `PendingStore`，
   TTL 600s 的进程内实现

## M1 — 授权层（`src/loop/oauth/`）

7. [x] `pkce.py`：`verifier` / `challenge(S256)` / `state` / `nonce` 生成与长度校验
8. [x] `client.py`：授权 URL 组装、授权码换 token、revoke 调用
9. [x] `verifier.py`：JWKS 拉取 + 300s TTL 缓存 + `kid` 轮换重取；
   校验签名、`iss`、`aud`、`exp/iat`、scope、`jti` 撤销表；全部失败映射到错误码
10. [x] `dev_provider.py`：进程内 HS256 签发（`kid=loop-dev-key`，默认 300s），
    仅替换签发方，验签/scope/撤销语义不变
11. [x] `deploy/keycloak/realm-loop.json`：realm `loop`、public PKCE client `loop-agent`
    （`S256`、consent 开、redirect 8000/callback）、client scope `mcp:read` / `mcp:write`、
    演示用户 `alice`（口令不落库，启动时注入）、`accessTokenLifespan=300`
12. [x] `docker-compose.yml`：Keycloak 固定 tag、realm 导入挂载、healthcheck、仅本机端口

## M2 — 网络层（`src/loop/tailcat/`）

13. [x] `binary.py`：`resolve_path` / `locate` / `read_version`（依次试 `version`、
    `--version`、`-version`）/ `probe` / `require`，版本前缀不匹配即硬错误
14. [x] `address.py`：`tc...` 地址的读取与脱敏展示
15. [x] `tunnel.py`：`TailcatTunnel` 三态（tailcat / insecure-loopback / 未启动）、
    `build_forward_command`（真实 `forward <addr> <local>:<remote>`）、`build_serve_command`
    （serve 端 `--allow=<nodekey>`）、带外地址捕获、就绪探测、`status()`
    （`mode/ready/local_endpoint/e2e_encrypted/allow_enforced_by/address_fingerprint`）、
    幂等 `close()`
16. [x] `scripts/bootstrap.sh`：按 `LOOP_TAILCAT_REF=v0.8.0` 获取 `bin/tailcat`
    （`fetch-tailcat.sh` 双重 sha256）、生成客户端 nodekey 与 `keys/allowed_peers.txt`
    （600，gitignore）、校验 A2UI / AG-UI 官方依赖

## M3 — 编排层（`src/loop/a2a/`）

17. [x] `cards.py`：`AgentCard` / `AgentSkill` 数据类、`orchestrator_card`、`specialist_card`、
    `choose_skill(intent)` 关键词映射
18. [x] `orchestrator.py`：接收意图 → 审计 → 先发 `a2ui.create` 思考态 →
    能力校验（失败 `CAPABILITY_DENIED` + `done{ok:false}`）→ 委派 → 聚合 →
    `a2ui.create` 结果卡片 + `done{ok:true}`
19. [x] `specialist.py`：携带三头调用隧道内 MCP `tools/call`，按 skill 选择工具，
    错误映射为 `reason_code` 并回传

## M4 — A2UI 呈现层（`src/loop/a2ui/`）

20. [x] `catalog.py`：5 类组件、属性白名单、`tone` / `variant` / `inputType` 枚举、
    长度与数量上限、`describe()` 供 `/api/catalog`
21. [x] `schema.py`：pydantic `extra="forbid"` 模型；`seq` 递增、id/action 正则、
    children 引用校验、create/update/delete 语义；错误码 `SCHEMA_INVALID` /
    `UNKNOWN_COMPONENT` / `SEQ_INVALID`
22. [x] `generator.py`：`thinking()` / `result()` / `denied()` / `form()` 等确定性消息构造，
    按 surface 增量输出
23. [x] `web/src/a2ui/transport.ts`：与 catalog 同源的白名单镜像 + 客户端强校验，
    整条拒绝而非部分应用

## M5 — 资源层双门与 MCP（`src/loop/mcp/`）

24. [x] `guard.py`：`GuardResult` + `Guard.verify_request(peer_pubkey, bearer_token, required_scope)`；
    网络门先判、授权门后判；每次判定写 `guard_check` 审计
25. [x] `server.py`：JSON-RPC `tools/list` / `tools/call`（其它方法拒绝）；
    `loop.read_metrics`（`mcp:read`）、`loop.write_note`（`mcp:write`）；
    每次 call 独立过双门；`X-Loop-Tunnel-Token` 常量时间比较
26. [x] 写操作负例：`mcp:read` 令牌调用 `loop.write_note` → `SCOPE_DENIED`
27. [x] 网络门负例：`/api/peers/remove` 移除 peer 后 → `PEER_NOT_ALLOWED`

## M6 — 宿主 API 与前端控制台

28. [x] `src/loop/app.py`：`create_api_app`（13 条路由，见 `requirements.md` §4.1）、
    SSE 通道（`tick` 20s 心跳）、`create_mcp_app` 独立端口、信号处理与优雅退出
29. [x] `src/loop/runtime.py`：四层装配、`layer_health()`（auth / network / orchestration /
    a2ui / mcp）、白名单初始化、隧道令牌生成
30. [x] `web/src/api/client.ts` + `hooks/useStatus.ts`：状态、授权、撤销、白名单接口
31. [x] `web/src/a2ui/useStream.ts`：SSE 订阅、`seq` 递增校验、错误与 `done` 收尾
32. [x] `web/src/a2ui/renderer.tsx`：白名单组件递归渲染（Card / Text / Button / Input / List），
    子组件缺失降级为可见提示，零 `eval` / `innerHTML`
33. [x] `web/src/App.tsx` 与 `components/`：双页切换、顶栏四层徽章、授权与身份卡、
    编排时间线、意图编排器、双门矩阵（徽标反映最近一次判定）、脱敏事件流、审计页四象限、撤销/移除对端/登出
34. [x] 深色玻璃拟态主题（`index.css` + `tailwind.config.js`）、减少动效偏好、
    `view-transition` 渐进增强

## M7 — 验收、交付与文档

35. [x] `tests/`：529 用例、56 个测试文件、语句与分支覆盖率 **100%**；覆盖全部模块与边界路径
    （app 13 条路由 + SSE + `main()` 入口、runtime 四层装配、verifier/JWKS、oauth client、
    mcp 双门、tailcat 二进制探测与隧道、a2ui schema/generator/catalog、a2a specialist、
    config 校验、errors、audit、session、pkce）
36. [x] `scripts/demo.py`（+ `demo.sh`）：API 级真实 HTTP/SSE 冒烟，6 项断言
37. [x] `scripts/run-demo.sh` / `stop-demo.sh`：端口预检、Keycloak 可选等待、
    后端 + 前端 + 隧道启停，幂等
38. [x] `scripts/e2e-flow.js` + `e2e.sh`：Playwright 12 项断言（含双门负例 SCOPE_DENIED /
    PEER_NOT_ALLOWED 与双门徽标状态校验），缺浏览器时 SKIP，`LOOP_E2E_STRICT=1` 转硬失败
39. [x] `Makefile`：`help/setup/sync/web-install/web-guidance/tailcat/up/demo/e2e/test/build/down/clean`
40. [x] `docs/`：`architecture.md`、`protocol.md`、`security.md`、`runbook.md`、`web-guidance.md`
41. [x] `README.md` / `README_cn.md`：产品总览、四层架构、快速开始、断言清单、文档导航
42. [x] `AGENTS.md`：渐进式披露入口与硬性约定；`requirements.md` / `task.md` / 三部发布说明
43. [x] `Dockerfile` + `.dockerignore`：`node:22-bookworm-slim` 构建 `web/dist` →
    `python:3.12-slim` + uv 0.13.7 按 `uv.lock` 冻结安装；保持 `/app/src/loop` 与
    `/app/web/dist` 布局使静态挂载零改动；`ARG LOOP_VERSION/REVISION/CREATED` 注入 OCI labels；
    非 root（uid 10001）；`HEALTHCHECK` 用 `urllib` 只判 HTTP 200；预置白名单与审计目录
44. [x] `.github/workflows/ci.yml`：ruff / pytest / web build + `mwg:scan`（advisory）/ policy 四 job；
    `concurrency: ci-${{ github.ref }}`、`permissions: contents: read`、`UV_FROZEN` 与 uv/ruff 版本固定
45. [x] `.github/workflows/release.yml`：`release: published` 触发，元数据取自 release tag
    （`<version>` / `latest` / `sha-<7 位>`）；先 amd64 `load` 冒烟（`/healthz` 含 `layers`、
    首页含控制台标题）再推 DockerHub + GHCR 的 `linux/amd64,linux/arm64` 镜像
46. [x] `docs/web-guidance.md` + `scripts/mwg*.sh` + `.mwgrc`：modern-web-guidance 检索接入，
    实验特性能力检测 + 渐进增强

## M8 — 前端现代 Web 指南（modern-web-guidance）

47. [x] `.mwgrc`：`allowOriginTrials` / `allowVolatileFeatures` 双开；`web/package.json`
    锁定 `modern-web-guidance` devDependency，新增 `mwg:search` / `mwg:retrieve` /
    `mwg:scan` / `mwg:list` / `mwg:bootstrap`
48. [x] `scripts/mwg.sh` + `scripts/mwg-bootstrap.sh`：解析 Node ≥ 22（`LOOP_MWG_NODE` →
    `node` → nvm → `/usr/local/n`），强制 `DISABLE_TELEMETRY=1`，skill 落到 `.mwg/skills/`；
    `make web-guidance` 独立成目标，失败只降级、不进 `setup` 主链路
49. [x] `docs/web-guidance.md` 作为唯一权威指南；`AGENTS.md` / `requirements.md` /
    `README*.md` 全部指向它，并写明 e2e 选择器契约与特性门控策略
50. [x] `web/src/components/Toast.tsx`：原生 `popover="manual"` + `@starting-style` /
    `allow-discrete` / `overlay` 入退场，`role="status"`，无 popover 时退化为固定定位卡片
51. [x] `web/src/components/EventDetailDialog.tsx`：原生 `<dialog showModal>`，
    `closedby="any"` + 指针坐标回退，Esc / 遮罩关闭，不写 `role="dialog"` 与焦点陷阱
52. [x] `web/src/lib/view-transition.ts`：`withViewTransition` 能力检测 + `flushSync`；
    系统 `prefers-reduced-motion` 与手动开关取并集，缺失时同步切换
53. [x] 性能与输入：事件行第 7 条起 `content-visibility: auto` +
    `contain-intrinsic-size: none auto 3.75rem`；倒计时改 `transform: scaleX()` +
    `role="progressbar"`；`body::before` 固定渐变层替代 `background-attachment: fixed`
54. [x] IME 安全：Composer 与 A2UI `Input` 改用原生表单隐式提交，删除拦截 Enter 的
    `keydown`（`mwg:scan` 发现的 1 处已修复，回扫 0 findings）
55. [x] 回归验证：`make build` 通过、`mwg:scan` 0 findings、`pytest` 175 passed（覆盖率 100%）、
    `make demo` 6 项断言、Chrome（CDP）实测登录 → 渲染 → 通知 → 标签切换 → 详情
    对话框，控制台无报错；`make e2e` 在缺浏览器系统库时按既有逻辑 SKIP

## M9 — 容器交付与 CI/CD 同步

56. [x] `LOOP_HOST` 贯通：`Settings.host` + `ipaddress` 校验 → `main()` 的 API 监听与
    MCP `uvicorn.Config` → `.env.example`；宿主默认仍是 `127.0.0.1`，容器内显式 `0.0.0.0`
57. [x] ruff 门禁落地前的清理：移除 3 处未使用导入（`app.py` 的 `JSONResponse`、`Settings`，
    `tailcat/tunnel.py` 的 `Sequence`），使 `ruff check` 在既有代码上零告警
58. [x] `.dockerignore`：排除 `.git`、`.venv`、`web/node_modules`、`web/dist`、`keys`、`bin`、
    `artifacts`、`.mwg`、`.playwright-cli`；保留 `README.md`（hatchling 的 readme 必需）
59. [x] 镜像构建链：依赖层用 `uv sync --frozen --no-install-project` 预热、`COPY src` 后再
    `uv sync --frozen` 装项目；`UV_HTTP_TIMEOUT=120` 容忍 registry 抖动；
    `CMD ["/app/.venv/bin/loop"]` 运行期不经 uv 解析依赖
60. [x] `ci.yml` policy job：`git ls-files` 断言 `keys/`、`bin/`、`artifacts/` 仅有 `.gitkeep`，
    `.env`（模板除外）与 `*.pem`/`*.key` 不入库；`grep` 断言 `web/src` 无
    `dangerouslySetInnerHTML`/`innerHTML`/`eval(`/`new Function`，`a2ui` 命中 `extra="forbid"`
61. [x] `release.yml`：双 registry 登录 + 凭据缺失时提前失败；`concurrency: release` 保证
    `:latest` 只被最新发布写入；`sha-<7 位提交>` 提供回溯锚点
62. [x] `docs/runbook.md` 新增 §7「容器镜像」：registry 与 tag 规则、`docker run` 示例、
    真实 tailcat 的挂载与开关回切、所需 secrets；排错章节顺延为 §8
63. [x] 文档同步：`AGENTS.md` 目录树补 `.dockerignore`、常用命令补镜像构建运行、
    硬约定新增「交付与镜像」；`requirements.md` 新增 §6「容器与发布契约」（§6–§8 顺延为 §7–§9）；
    三部发布说明补镜像仓库/tag/端口与发布门禁
64. [x] 同步验证：`uvx --from ruff==0.13.0 ruff check src tests scripts` 无告警、
    `uv run pytest -q` 175 passed（覆盖率 100%）、`cd web && npm run build` 通过、两个 workflow 可被 YAML 解析
    且 job 结构符合预期、`LOOP_HOST` 的默认/覆盖/非法值三条路径符合契约

## M10 — 测试覆盖率加固（100%）

65. [x] 全量补齐单测与集成测试：在原 6 个文件基础上新增 `test_app_routes.py`（13 条路由 + SSE +
    `main()` 入口）、`test_runtime.py`、`test_verifier_extra.py`、`test_oauth_client.py`、
    `test_mcp_server.py`、`test_tailcat_tunnel.py` / `test_tailcat_binary.py` / `test_address.py` /
    `test_specialist.py` / `test_guard_extra.py` / `test_pkce_extra.py` / `test_audit.py` /
    `test_session.py` / `test_config.py` / `test_errors.py`，套件由 45 例扩展至 **175 例**。
66. [x] `pytest --cov=loop` 语句覆盖率 **100%**（1613 条语句，0 缺失）；`ruff check` 零告警。
    清理 `config.py` 中一处**不可达**的冗余端口冲突校验（通用端口冲突循环已覆盖 `tc_port == mcp_port`
    的相等情形），未放宽任何双门 / scope / A2UI 校验。

> 说明：本地 `docker build` 只验证到「前端阶段完成、运行期依赖开始安装」——
> 本机到 PyPI 的出网过慢（`cryptography` wheel 反复超时），完整镜像构建与冒烟由
> CI/release 在网络通畅的 runner 上执行。

## M11 — 前端渲染检查（Impeccable）

67. [x] `web/package.json`：新增 `impeccable` devDependency（`^4.9.0`，`package-lock.json`
    同步更新）+ 脚本 `impeccable`（源码扫描）、`impeccable:render`（渲染扫描，读 `IMPECCABLE_URL`）
68. [x] `web/.impeccable/config.json`：启用 `detector.designSystem`，并把刻意的设计选择
    （`ai-color-palette` / `dark-glow` / `codex-grid-background` / `nested-cards` /
    `tiny-text` / `undersized-ui-text` / `line-length`）登记为忽略规则
69. [x] `web/DESIGN.md`：loop 前端设计系统文档（token、品牌、高密度排版理由、对比度修复记录）
70. [x] `scripts/impeccable.sh`：自动定位 Chromium（优先 Playwright 缓存 → 系统 Chrome）后
    跑源码 / 渲染扫描；无浏览器时渲染扫描优雅跳过
71. [x] `Makefile`：新增 `impeccable` 目标（含帮助行），复用 `scripts/impeccable.sh`
72. [x] 对比度修复与验证：深色背景上全部 `text-slate-500`(#64748b) → `text-slate-400`(#94A3B8)，
    覆盖 14 个文件（满足 WCAG AA 4.5:1，消除 6 处 `low-contrast` advisory）；初扫 50 条 →
    复扫源码 `[]`、渲染 0 findings

## M12 — A2UI v0.9 loop profile 重构（服务端 + 前端）

73. [x] 服务端协议：`catalog.py` 扩展至 13 类组件（新增 Table/Progress/Badge/Tabs/Form/Column/TextField/Divider）与平铺 props 白名单；`binding.py` 新增受限 JSON Pointer 解析、绑定求值、条件可见性与数据模型 upsert（禁原型链危险键）；`schema.py` 改为判别联合消息（createSurface/updateComponents/updateDataModel/deleteSurface/action）+ 多 surface + keyed patch，全部 `extra="forbid"`；`generator.py` 输出 main + insights 双 surface 消息流与数据绑定示例；`errors.py` 新增 `SEQ_INVALID`/`SURFACE_INVALID`/`BINDING_INVALID`
74. [x] 编排与宿主：`orchestrator.py` 事件名改为 `a2ui.<kind>` 并发送 v0.9 消息流；`app.py` `/api/catalog` 暴露 version/operations、`/api/events` 接受官方 action 信封（兼容旧格式）
75. [x] 前端：新增 `binding.ts`（与后端语义一致、零 eval）；`transport.ts` 镜像 v0.9 类型/白名单、多 surface keyed patch 与整条拒绝；`useStream.ts` 订阅新事件、管理 surface/dataModel/seq、支持官方 action 回传与两向绑定；`renderer.tsx` 扩展全组件集（数据绑定、条件可见性、IME 安全表单）；`Canvas.tsx`/`App.tsx` 适配多 surface
76. [x] 测试与契约：重写 4 个 A2UI 测试文件、新增 `test_a2ui_binding.py`、更新 `test_flow.py`/`test_app_routes.py`；pytest 72→192 passed；`docs/protocol.md`/`requirements.md`/`AGENTS.md`/`task.md` 同步 v0.9；`scripts/demo.py` 断言多 surface、`e2e-flow.js` 新增 1 项 v0.9 渲染断言（13 项）

## M13 — AG-UI 1.0 + A2UI 1.0 官方包迁移（本次）

77. [x] 版本锁定：`pyproject.toml` / `uv.lock` 固定 `ag-ui-protocol==1.0.0`、
    `a2ui-core==0.6.0`、`a2ui-agent-sdk==0.11.0`；`web/package.json` /
    `web/package-lock.json` 固定 `@ag-ui/client==1.0.4`、`@a2ui/web_core==0.15.0`、
    `@a2ui/react==0.15.0`、`@a2ui/catalog-mcp==0.0.3`。
78. [x] AG-UI runtime：新增 `src/loop/agui/{events,runtime,server}.py`，实现完整事件族
    （run/steps/text/tool/state/reasoning/activity/subagent/custom）；`POST /api/agui/run`
    以官方 `EventEncoder` 输出 HTTP/SSE；删除 `StreamChannel` / `_sse()` /
    `/api/intent` / `/api/events` / `/api/stream/{id}` 与所有 `a2ui.*` 自定义事件。
79. [x] A2UI 1.0 官方化：删除 `src/loop/a2ui/{schema,binding}.py` 与前端
    `transport.ts` / `binding.ts` / `renderer.tsx`；生成器改用官方 builder；
    `security.py` 保留 payload 上限、危险键与组件名检查；官方 core 负责表达式求值。
80. [x] MCP Apps：MCP `loop.read_metrics` 结果内嵌 A2UI 1.0 消息；新增
    `a2ui/mcp_catalog.py` 与 `POST /api/mcp/call` 浏览器代理；浏览器不持有 peer key，
    所有工具调用仍经 `mcp.guard.Guard.verify_request` 双门判定。
81. [x] 前端：新增 `agui/{client,events}.ts`、`a2ui/{catalog,A2UISurface}.tsx`；
    `useStream.ts` 改由 `@ag-ui/client` 驱动，`Canvas.tsx` 使用官方 React renderer；
    保留 e2e 选择器与深色仪表盘设计契约。
82. [x] 测试与脚本：pytest 157 passed；`scripts/demo.py` 改为 AG-UI 事件解析并通过 6 项冒烟；
    `e2e-flow.js` 更新为 A2UI 1.0 官方 catalog 断言；`bootstrap.sh` 改为硬依赖校验。
83. [x] 文档：`requirements.md` / `AGENTS.md` / `docs/{protocol,security,architecture,runbook,web-guidance}.md`
    与发布说明同步 AG-UI 1.0 + A2UI 1.0。

## M14 — AG-UI/A2UI 1.0 迁移后的覆盖率回填（本次）

84. [x] `test_specialist.py` 补 `httpx.HTTPError` 分支与自持有客户端的 `aclose()`；
    `test_a2ui_generator.py` 补空指标兜底与 `close()` 的 `deleteSurface` 消息；
    `test_mcp_apps_catalog.py` 补 JSON 字符串内嵌 UI 消息与畸形 JSON 忽略路径。
85. [x] `test_a2ui_expressions.py` 补宿主边界：指针深度、节点/列表上限、非 JSON 值、
    消息形状、字节与组件数量上限，以及官方 core 对未知操作的拒绝。
86. [x] `test_agui_runtime.py` 补 no-op `state({})`/`reasoning_end()`、文本与意图提取变体、
    `ok=false` 拒绝路径与消费者提前关闭时的 `task.cancel()`；
    `test_agui_server.py` 补畸形请求体 → `AGUI_INPUT_INVALID`。
87. [x] `test_app_routes.py` 补 `/api/mcp/call` 的会话缺失、非法方法、双门放行与
    `PEER_NOT_ALLOWED` 拒绝路径。
88. [x] 验证：`uv run pytest -q --cov=loop` 173 passed、1749 语句 0 缺失（**100%**）；
    `uvx --from ruff==0.13.0 ruff check src tests scripts` 零告警。
    未放宽任何双门、scope 或 A2UI 校验；`AGENTS.md` / `requirements.md` / `README*.md` /
    `docs/runbook.md` 的测试计数与覆盖率同步更新。

## M15 — 自动截图（本次）

89. [x] `screenshots/screenshot.sh` + `screenshots/screenshot-flow.js`：playwright-cli 驱动
    Chromium 自动走完控制台 8 个状态（未授权、已授权、指标画布、`SCOPE_DENIED`、
    `PEER_NOT_ALLOWED`、审计四象限、撤销、失权），每次同步写 PNG 到 `screenshots/en/`
    与 `screenshots/zh/`（zh 用本地化文件名）；`LOOP_SHOT_LANGS` 可收窄目录，
    缺浏览器 SKIP，`LOOP_E2E_STRICT=1` 转硬失败
90. [x] `Makefile` 新增 `screenshots` 目标与帮助行；`screenshots/{en,zh}/.gitkeep` 与生成的
    PNG 快照入库供 README 引用，`make clean` 不删除这些快照
91. [x] 文档同步：`AGENTS.md` / `requirements.md` / `docs/runbook.md` / `README*.md`
    与发布说明补充自动截图用法与产物路径

## M16 — 平台化扩展

> 用户确认：实现三层平台；硬约束「全面放宽」；验收维持 100% 语句覆盖。

- [x] 内核契约：`src/loop/contracts/answer.py` 四要素 `AIAnswerEnvelope`（含置信度/降级闸口）、
      `storage.py` 内存 SPI；新增 `PLUGIN_*`/`GATE_*`/`ENVELOPE_*` 等错误码
- [x] 通用组件：`src/loop/components/` 三闸口 workflow + envelope/ledger/report/inspection/
      knowledge/graph/rag/notify（13 项通用能力骨架）
- [x] 插件框架：`src/loop/plugins/` manifest 严格校验（scope/危险键/三闸口）、生命周期、
      Registry 与 AgentCard 技能合并；`a2a/cards.py` 增 `plugin_of`，`choose_skill` 支持插件技能
- [x] 接线：config（`LOOP_PLUGINS_DIR`/`LOOP_SCREEN_PORT`）、runtime 装配 + `layer_health` 三新维度、
      app 新端点 + `app_platform` 助手、agui `envelope`/`gate` 辅助、a2ui `four_element` surface；
      code-explorer 复核无双门绕过、无凭据外泄、无 import cycle，并补上插件技能实际路由
- [x] 样例插件包：`plugins/`（manifest + agent-card）、
      `src/loop/verticals/`（领域语义 + `install(runtime)`）
- [x] 前端：`web/` 增 `FourElementCard`、`GateApproval`（原生 `<dialog>`）、AG-UI envelope/gate 事件处理；
      独立彩色 3D 大屏 `ops-screen/`（Three.js + ECharts，`color-scheme: only dark` 隔离）
- [x] 依赖与文档：新增 `openpyxl`/`python-docx`/`reportlab`；`.env.example`、`Makefile`、
      `AGENTS.md`、`requirements.md`、`docs/architecture.md`、`.gitignore` 同步
- [x] 验收：全量 pytest 语句覆盖率 100%；`web/` 与 `ops-screen/` 构建通过；mwg legacy-scan 0 findings

## M17 — 生产存储后端接入（本次）

> 参考 agentmem，为 loop 增加双轨生产后端；内存默认、生产显式开启，双门语义与凭据约束不变。

- [x] 存储 SPI 扩展：`contracts/storage.py` 的 `KnowledgeStore`/`GraphStore`/`EventSource`/`Notifier`
      Protocol 增 `cite`/`citation_count`/`stale`/`all` 可选能力，新增 `StorageBundle` 与
      请求主体 `current_subject` ContextVar；新增 `BackendKind` 常量
- [x] 后端工厂：`contracts/backends.py` 的 `build_storage(settings, subject, ...)` 单一切换点，
      `memory|postgres|agentmem` 三选一；未知值或缺凭据环境变量名启动即 `CONFIG_INVALID`
- [x] PostgreSQL/RLS：`contracts/postgres.py`（短事务 `SET LOCAL app.subject = %s`、CRUD/graph/events/notify、
      错误红化 `PG_UNAVAILABLE`）；`migrations/001_storage.sql` + `002_indexes.sql` 幂等表/索引/RLS 策略
- [x] agentmem HTTP 后端：`contracts/agentmem.py` 的 `AgentMemClient` + Knowledge/Graph facade，
      独立 Bearer（`LOOP_AGENTMEM_TOKEN_ENV`）、`/v1/knowledge` + `/v1/query`、图结果投影为 `Edge`、
      401/404/5xx/超时/坏 JSON 统一 `AGENTMEM_UNAVAILABLE`、fail-closed
- [x] 接线：runtime 用 `build_storage` 装配并暴露 `storage_backend`、`layer_health` 增 `storage.backend`；
      AG-UI 运行期请求级注入/复位 `current_subject`（OAuth `sub`）；`/api/status` 增脱敏存储摘要；
      knowledge/graph 组件改为只依赖 Protocol
- [x] 依赖与交付：`pyproject.toml`/`uv.lock` 增 `psycopg[binary]`；`.env.example`、`docker-compose.yml`
      （`backends` profile）、`Makefile`（`backends-up`）、`migrations/` 同步
- [x] 测试：新增 `test_contracts_backends`/`test_contracts_postgres`（fake conn/cursor）/
      `test_contracts_agentmem`（`httpx.MockTransport`）、`test_config_storage`；
      扩 `test_runtime`/`test_agui_runtime`/`test_app_routes`；全量 **361 用例、100% 语句覆盖（3203 语句）**
- [x] code-explorer 复核：后端切换不绕过双门、不泄露凭据、不破坏 e2e 选择器与默认内存路径

## M18 — 外部系统集成接入（本次）

> 参考本地方案文档接入 compute / monitor / ticket / notify 四类外部系统；默认离线、显式开启、
> 代码与 tracked 文档统一中性命名；双门不变量与 e2e 选择器契约不变。

- [x] 适配器框架：`components/adapters.py` 四类 `ADAPTER_KINDS` + `AdapterHub`，可注入 `httpx` transport、
      超时、出口白名单（主机名精确匹配）、错误红化与确定性 mock 降级；新增 `ADAPTER_*`/`EGRESS_DENIED` 错误码
- [x] 配置与清单：`LOOP_PLUGIN_PACK` / `LOOP_EGRESS_ALLOWED_HOSTS` / `LOOP_ADAPTER_TIMEOUT` 与
      每类 `LOOP_INT_*_{URL,TOKEN}`；`config._validate` 校验配 URL 必须有白名单；`AdapterSpec` 校验 kind/env/fallback
- [x] 样例包中性化重命名：垂直包、插件目录、主题文件、测试与 manifest/skill/env/docstring
      全量改为中性标识（`verticals/integrations/`、`plugins/ext-integrations/`、`opsTech.ts`）；
      清单补齐 compute 第四类适配器
- [x] 接线：`runtime.build` 装配 `AdapterHub`（挂 `Runtime.adapters`）、按 `LOOP_PLUGIN_PACK=integrations`
      显式安装插件；`layer_health()["adapters"]` 只暴露 kind 数与白名单主机数，不含 URL/Bearer
- [x] 安全复核：出口调用不获资源权限、双门判定仍只在 `mcp.guard`；默认不配 URL 时零 socket、不读 token；
      code-explorer 全量复核无遗留标识符、import/manifest/plugin_of/主题引用一致、无凭据泄露
- [x] 测试与交付：`test_adapters.py`（MockTransport 覆盖四类成功 + 401/404/5xx + 超时 + 坏 JSON +
      出口拒绝 + mock 零 socket）、`test_config_adapters.py`、manifest 校验用例；
      全量 **361 用例、100% 语句覆盖（3203 语句）**；`.env.example` 与全部 tracked 文档同步中性表述

## M19 — 覆盖率门禁升级至语句 + 分支 100%（本次）

> 语句覆盖已是 100%，本轮补齐剩余 24 个分支对应的负例 / 边界用例，并把验收口径提升为语句 + 分支双 100%。

- [x] `specialist`：无 tunnel token 不写头、非对象 JSON 返回空 payload；`A2UI`：过滤非 v1 / 非对象消息
- [x] `agui`：重复 reasoning/text 复用已开启消息流；forwarded_props 非映射、非 user 消息与空白消息回落默认意图
- [x] `app.main` 参数化端口等待成功 / 超时两条路径；`inspection` 同值快照无 diff；`workflow` 无 note resume
- [x] `answer` 无 `errors()` 的异常映射；`storage` 引用不存在文档不计引用；`mcp.server` 无 audit 仍执行门与工具
- [x] `oauth` 无 nonce 授权 URL 与无内置 client 的 close；`plugins` 已发现状态 load 与重复 discover
- [x] `runtime` peer 已在白名单时不重复追加；`tailcat` 非零退出忽略输出；`integrations` 无可选部件安装与无答案注册表 dispatch
- [x] `make test` / CI 改用 `--cov-branch --cov-fail-under=100`；全量 **510 用例、4413 语句 + 1062 分支全覆盖**；
      `AGENTS.md` / `README*` / `requirements.md` / `docs/runbook.md` / `releasenotes*` 同步

## M20 — 浏览器 E2E 扩展与加固（本次）

> 原 13 项浏览器断言扩展到 29 项，覆盖状态壳、审计对话框、平台 API 与脱敏；同时修掉脆弱选择器和大屏跨域噪声。

- [x] `e2e-flow.js`：用 exact-text 等待替换 `Authorized` 子串匹配；四象限表限定到所属 section；
      新增状态徽标/层健康/AgentCard 技能/流程时间线、审计详情原生对话框、composer 预设、页脚隧道模式断言
- [x] 浏览器内平台 API 断言：`/api/catalog` 声明 `loop:envelope` / `loop:gate`、`/api/cards` 合并技能、
      `/api/plugins` 与 status 中存储/插件/适配器层摘要、组件端点数组与信封 404、审计 API 无原始令牌
- [x] `e2e.sh`：`LOOP_E2E_SCREEN_URL` 可达时追加大屏 smoke（标题、核心指标、模式切换），
      浏览器在 smoke 后才关闭；不可达时仅提示，不阻断主流程
- [x] 修复：`/api/catalog` 补齐 envelope/gate 自定义事件声明；CORS 放行 ops-screen 源，
      大屏 favicon 用内联空图标；单测补 catalog 事件与 CORS 断言
- [x] `README.md` / `README_cn.md` 严格对齐：章节、表格、代码块与链接结构一致，补齐协议版本、
      DPoP-ready、A2UI 校验边界与大屏 smoke 说明
- [x] CI 修复：`test_static_frontend_branches` 显式构造有/无 `web/dist` 两条路径，
      不再依赖开发者本机是否跑过 `make build`；`ci.yml` E2E 步骤名当时同步为 29 assertions（M23 提升至 34 baseline）
- [x] 验收：浏览器 E2E **29 项全绿、页面与大屏控制台 0 error**；`make test` 510 passed、
      语句与分支 100%；ruff 零告警；`bash -n` / `node --check` 通过

## M21 — 基于 Harness² 的 agent 自我优化（本次）

> 参考微信实践文章与 harness2.github.io，按「完整两层递归 + 通用可插拔 Harness + Provider SPI + 文件权威/SPI 索引」落地。
> 双门与三闸口不变量不变，默认离线零网络。

- [x] 核对接入点：`code-explorer` 梳理 `app.py` / `config.py` / `audit.py` / `contracts/storage.py` / `errors.py` /
      `tests/conftest.py` / `.env.example` 与文档结构，确认只做加法
- [x] `src/loop/harness/components.py`：8 类组件常量、`Harness` 不可变快照（clone/diff/apply/digest）、
      `HarnessPatch` 与内容校验；`versions.py`：文件原子写、版本目录、current 指针、经验文件与安全命名
- [x] `llm.py`：`LLMProvider` 协议、确定性 `MockProvider`、`OpenAICompatibleProvider`（主机白名单/独立 Bearer/
      错误红化）、`build_provider` 工厂；`executor.py`：`Executor` 协议、`MockExecutor`、证据结构与指标/阈值守卫
- [x] `improvements.py`：INV/DOM 双路提案、五类机械校验与一次反馈重试、冲突裁决、反思；
      `library.py`：`EXPERIENCE.md` 读写、按需检索、storage SPI 索引；`engine.py`：任务级递归、k/mode/rounds、
      四要素采纳闸口、全阶段脱敏审计
- [x] 接线：`config.py` 新增 18 个 `LOOP_HARNESS_*` 配置与 fail-closed 校验；`errors.py` 新增 6 个错误码；
      `runtime.py` 默认装配 mock 引擎；`app.py` 挂载 7 个 `/api/harness/*` 端点；`.env.example` 同步
- [x] 测试：新增 9 个 `test_harness_*.py`，覆盖成功/拒绝/降级/超时/白名单/闸口/审计/索引分支；
      `make test` **510 passed、4413 语句 + 1062 分支 100%**
- [x] 文档与发布：`requirements.md`、`task.md`、`docs/{architecture,protocol,security,runbook}.md`、
      `README*` 与三种 `releasenotes*` 同步

## M22 — 浏览器 E2E 扩展到 Harness 自我优化（本次）

> 原 24 项浏览器断言再补 5 项，合计 29 项；覆盖新增 harness 子系统的只读端点、离线优化、运行记录、人工提升与审计脱敏。

- [x] `scripts/e2e-flow.js`：在平台 API 与审计断言后追加 harness 段——状态/经验端点数组、浏览器触发
      `POST /api/harness/optimize`、`GET /api/harness/runs/{id}` 单轮与版本链、`POST .../promote`、
      `layer=harness` 审计事件及脱敏检查
- [x] 优化请求使用空样本集：mock 评估无增益、不会写经验库，E2E 可重复运行；
      `harness/versions/` 加入 `.gitignore`，避免生成版本污染工作区
- [x] `scripts/e2e.sh` 头部流程说明与 `.github/workflows/ci.yml` 步骤名当时同步为 29 assertions（M23 提升至 34 baseline）
- [x] `requirements.md` / `README*` / `AGENTS.md` / `task.md` / 三种 `releasenotes*` 验收基线同步；
      `make test` 仍为 510 passed、语句与分支 100%

## M23 — 浏览器 E2E 扩展到闸口、插件生命周期与契约负例（本次）

> 在既有 29 项断言上追加 5 项基线与 1 项可选正例，并修复人工审批回写时误清新闸口的竞态。

- [x] `scripts/e2e-flow.js`：新增 `CAPABILITY_DENIED` 负例、`/api/cards.merged` 与 `/api/cards` 一致性、
      闸口审批未知任务/坏请求 fail-closed、匿名端点 `SESSION_MISSING`、插件卸载后 AgentCard 技能即时失效
- [x] 插件包启用时追加低置信度人工闸口正例：连续确认三个强制闸口后四要素信封定稿；
      默认演示不启用插件包，因此该分支保持可选，不改变基线断言数
- [x] `web/src/a2ui/useStream.ts` + `web/src/App.tsx`：`clearGate` 按 `task_id + gate` 条件清理，
      避免审批请求返回时覆盖后到的闸口事件；原生 `<dialog>` 的 `returnValue` 语义保持不变；
      未授权时不再拉取审计尾部，消除首屏 401 控制台错误
- [x] `mwg:scan` 0 findings、`make build` 通过；默认栈 E2E **34 项全绿**、
      `LOOP_PLUGIN_PACK=integrations` 栈 E2E **35 项全绿**
- [x] `AGENTS.md` / `requirements.md` / `docs/runbook.md` / `README*` / `task.md` / CI 步骤名同步

## M24 — 第四轮评估 §7 问题 1–30 修复（本次）

- [x] P0：dev `/login` 按会话签发唯一 `sub`；workflow / orchestrator 审计的 `task_id` 指纹化；
      `/api/audit` 序列化再脱敏一层；`GATE_PENDING` 改为先注册闸口再发布（#1–#4）
- [x] CI：`e2e` 作业按 `plugin_pack` 双矩阵跑 34/35 项；postgres 作业补默认权限、写侧 RLS 断言、
      动态角色口令与自定义 legacy PK 名场景（#5、#6、#17–#19）
- [x] 契约：迁移错误码细分 `PG_MIGRATION_FAILED`；删除未生效的 `LOOP_PG_SCHEMA`；
      pglast 入 dev 依赖并常驻本地测试；capabilities 双命名空间拆分；`tools/list` 不外泄 scope；
      闸口词表补英文绕过形态；插件结果与 dispatch 纯性 fail-closed；`aud` 严格校验与显式
      `LOOP_TOKEN_LEEWAY`；错误码登记 + A2UI 四个细分码；harness 真并行并消费 5 个配置项；
      gate store 绑定进程 pid（#7–#14、#16、#25–#27、#29）
- [x] 工程：`scripts/e2e.sh` 备份并恢复 `keys/allowed_peers.txt`；Keycloak realm 关闭
      `directAccessGrantsEnabled`（#23、#24）
- [x] 文档：`requirements.md` / `task.md` 同步生产 DSN 与 RLS 不变量、错误码表与当前用例基线（#20、#21、#30）
- [ ] 按用户决定跳过：#15（GHCR 保留 `ARIACOMPUTE_TOKEN`，不改 `release.yml`）、
      #22（CI 托管地问题忽略）、#28（`web/` harness UI 暂不做）

## 未做 / 后续可选

- [ ] `mcp:write` 的完整写入演示（现仅用于 scope 负例）
- [ ] 审计轮转、外部采集与速率限制
- [ ] 镜像的 arm64 平台未在原生机器上跑过（CI 靠 QEMU 构建），发布前建议手拉
      `--platform=linux/arm64` 做一次 `/healthz` 冒烟
- [ ] `DOCKERHUB_USERNAME` / `DOCKERHUB_TOKEN` 需在仓库 Settings 中配置后首次发布才算打通
      （仓库内不保存任何凭据）
- [ ] 前端新特性的多引擎回归：`closedby` 回退、无 `popover`、无 View Transitions
      三条降级分支目前只有 Chrome 实测，需补 WebKit / Firefox 手工或矩阵化验证
- [ ] 需要注册的 Origin Trial 特性（`.mwgrc` 已放开检索）尚未纳入默认演示链路，
      接入时须先确认无 token 也能跑通 `make demo` 与 `make e2e`
- [x] `make impeccable` 源码扫描由独立 `impeccable` CI job 承担；渲染扫描复用 `e2e` job 的
      dev server + Chromium（默认插件矩阵），findings 非空即失败

## M25 — 评估报告残留缺口闭合（本次）

- [x] tailcat 固定 `v0.8.0`：`scripts/fetch-tailcat.sh` 校验官方 checksums.txt 与写死
      sha256；`bootstrap.sh` 生成 `client-default` nodekey 并作为唯一 peer 身份
- [x] `--allow` 由本地仿真改为真实 `tailcat serve --allow=<nodekey>` 握手门禁；
      客户端命令改为 `forward <tc 地址> <本地>:<远端>`；带外地址文件 600；
      peer 移除会重建 serve；`mcp.guard` 仍是唯一双门判定点
- [x] Keycloak 自动化 E2E：`run-demo.sh` 稳定测试用户口令（只写 gitignored
      `artifacts/keycloak-e2e.env`，不打印）；`e2e-flow.js` 支持真实登录/同意页；
      `e2e.sh` 校验 auth mode；CI 新增 `e2e-keycloak` job（总 11 job）
- [x] 测试基线提升至 540 passed / 4612 语句 / 1128 分支，覆盖率仍 100%；
      dev E2E 34/35 项不变，Keycloak 模式 36/37 项
- [x] `docs/runbook.md` / `docs/security.md` / `docs/architecture.md` /
      `requirements.md` / `AGENTS.md` / `README*` / `.env.example` 同步口径

## M26 — v2 评估报告建议修复顺序闭合（本次）

- [x] C1(P1)：`AuditLog.record()` 统一递归脱敏 `detail`；补齐单测、MCP/app 断言与
      E2E 审计 detail 断言（断言计数不变）
- [x] N2(P2)：真实模式不再追加无效的 `LOOP_AGENT_PEER_KEY` 默认值；`.env.example`
      补齐 `LOOP_AUTH_MODE` / `LOOP_TUNNEL_TOKEN` / `LOOP_WEB_ORIGIN` / `LOOP_AGENT_PEER_KEY`
- [x] N1(P2)：`/api/peers/remove` 的隧道重建经 `asyncio.to_thread` 移出事件循环；
      `set_allowed_peers()` 先校验 nodekey，失败时恢复旧白名单并暴露 `rebuild_error`
- [x] C2(P2)：Canvas 三处次级文字改 `slate-400`；`DESIGN.md` changelog 更正；
      `scripts/impeccable.sh` findings 非空即 `exit 1`，渲染扫描进 CI e2e 默认矩阵
- [x] N4(P3)：真实 tailcat 不再要求 `LOOP_PSK_ENV` 的值，仅保留可选兼容注入
- [x] C3(P3)：`/api/status.auth.subject` 与 `/api/revoke.jti` 指纹化；§6.2 registry
      补 Quay.io、§11.4 harness 用例数 98；全仓基线同步为 540 / 4612 / 1128
- [x] N3(P3)：三语 `releasenotes*` 顶部同步本轮与上一轮发布内容

## M27 — v3 评估报告 §7 收尾顺序闭合（本次）

- [x] F1(P2)：`stop-demo.sh` 按进程名回收真实 tailcat `serve`/`forward`，SIGTERM 宽限期
      提至 9s 并有 SIGKILL 兜底；`tunnel.status()` 在 `ready=false` 时把 `e2e_encrypted`
      降为 false，避免“声称加密实则不通”
- [x] F2(P2)：`FourElementCard` 的 `[step.source]` 改 `slate-400`；新增 `/fixture.html`
      固定渲染该卡片（实色 `ink-700` 背景让渲染门禁可解析有效底色），CI 双页面扫描；
      反向注入 `slate-500` 实测渲染扫描报 `low-contrast` 并 `exit 1`
- [x] F3(P2)：`LOOP_IMPECCABLE_STRICT=1` 在 CI 打开，找不到 Chromium 即失败，
      本地默认仍跳过；`impeccable.sh` 支持多个渲染 URL
- [x] F4(P3)：重生成 `screenshots/en` 与 `screenshots/zh` 共 16 张快照，
      与对比度修复后的控制台一致
- [x] F5(P3)：裸 8-hex 跳过仅保留给 `task_id`，其余 15 个敏感键只接受带前缀指纹；
      `e2e-flow.js` 断言同步收紧，测试与实现不再共享同一盲区
- [x] F6(P3)：`/api/peers/remove` 捕获 `LoopError` → `HTTPException` 结构化错误码，
      并在 `except` 分支补写 `decision=deny` 的 `allowlist_update` 审计
- [x] 基线更新为 540 passed / 4621 语句 / 1132 分支，覆盖率仍 100%；
      E2E 34/35/36/37 项断言口径不变

## M28 — v4 评估新发现收敛（P2-A/B、P3-A~E）

- [x] P2-A：`tunnel.start()` 把 OS 错误归一化为 `TAILCAT_MISSING`；`app.py` 的
      `/api/peers/remove` 同时捕获 `LoopError` 与 `OSError`，返回结构化 503 并写
      `allowlist_update/deny` 审计；真实缺二进制探针通过
- [x] P2-B：`_rebuild_pending` 让失败后的下一次策略变更重试重建并自愈；成功响应
      带 `rebuilt`；重建仍失败时保持 503，不再静默回 200
- [x] P3-A：`rebuild_error` 只记录仓库错误码，不再泄漏 Python 异常类名
- [x] P3-B：CI 头部注释改为 eleven jobs 并补列 `e2e-keycloak`
- [x] P3-C：`fixture.html` 仅 dev server 提供，生产构建与镜像不再包含；CI 断言
      `dist/fixture.html` 不存在
- [x] P3-D：截图冻结时钟、reduced-motion、浮层清理、动态文本归一化与稳定帧等待；
      重生成 16 张 en/zh 快照；两次独立运行只剩抗锯齿级像素噪声，06 不再被模态覆盖
- [x] P3-E：新增 `LOOP_TAILCAT_PID_FILE`，`make down` 按本栈 PID + 父子范围回收，
      并在发信号前校验命令行；不再 `pkill -x tailcat`，无关同名进程实测存活
- [x] 基线更新为 546 passed / 4661 语句 / 1146 分支，覆盖率仍 100%；
      E2E 34/35/36/37 项断言口径不变

## M29 — v5 评估新发现收敛（P2-1、P3-1~4）

- [x] P2-1：`screenshot-flow.js` 跳过 4s 状态 / 审计轮询、强制 `.log-row` 参与布局、等待字体，
      落盘前连续三帧一致且落盘后复核；归一化消息计数；本次按真实 tailcat 姿态只重生成
      `02`/`03`/`04`/`05` 四组共 8 张快照，跨重启 ≤ 10 px 判据未稳定满足，留待 M30 收敛；
      `specialist.py` 的资源不可达消息不再泄漏异常类名（`ReadError` / `ReadTimeout`）
- [x] P3-1 / P3-2：PID 文件写 `pid:<starttime>`；`make down` 解析环境变量 / `.env` / 默认值，
      按令牌、可执行文件或本栈父子范围、命令行三重校验后才回收，过期文件与 PID 复用不再
      误杀外部进程
- [x] P3-3：`requirements.md` §2.2 收录 `LOOP_TAILCAT_PID_FILE`，`.env.example` 与
      `docs/runbook.md` 同步解析优先级和 fail-safe 语义
- [x] P3-4：`run-demo.sh` 后端健康后轮询控制台首页（40 × 0.5s），超时 fail，
      E2E / 截图不再与 Vite 抢跑
- [x] 基线仍为 546 passed / 4672 语句 / 1146 分支，覆盖率 100%；
      E2E 34/35/36/37 项断言口径不变

## M30 — v6 评估缺陷 F1–F8 收尾

- [x] F1：`screenshot-flow.js` 按需 flush 4s 状态 / 审计轮询并在 `/api/status` 边界归一化
      token expiry；写盘前后各三帧一致；固定 Chromium 渲染参数并用
      `screenshots/quantize-png.py` 做偏移量化 + 3×3 中值滤波消除 1–3 级栅格噪声；16 张 en/zh
      快照已在真实 tailcat 姿态下重生成，跨重启 5 轮逐像素 0 差异、同轮 en/zh 逐字节一致
- [x] F2：`run-demo.sh` 注入一次性 `LOOP_STACK_ID`，`stop-demo.sh` 只回收标记进程与
      校验通过的 tailcat 子进程，移除全局 `pkill -f vite/python -m loop.app`
- [x] F3：`errors.py` 新增 `safe_exception_detail`，8 处 HTTP/SSE/审计异常类名出口全部收口
- [x] F4/F5：`requirements.md` 与 `AGENTS.md` 对齐 11 个 CI job（含 `e2e-keycloak`），
      策略门禁命令补 `.gitkeep` 白名单
- [x] F6：三语发布说明不再声称未实测的 16 张快照重生成；本轮声明以实际重生成与实测为准
- [x] F7：`LOOP_WEB_READY_ATTEMPTS` 可调控制台就绪预算，默认 40 × 0.5s
- [x] F8：`tests/test_tailcat_tunnel.py` 合成 stat 改为真实字段布局并断言 field 22 语义
- [x] `run-demo.sh` 的 Keycloak realm 等待改为 `LOOP_KC_READY_ATTEMPTS`（默认 120 × 2s，
      与 `LOOP_WEB_READY_ATTEMPTS` 同样做正整数校验），超时回落 `dev` 时打印当前预算与
      WSL2 冷启动提示；`.env.example` / `docs/runbook.md` / `requirements.md` 同步
- [x] 基线保持 546 passed / 4672 语句 / 1146 分支，覆盖率 100%；ruff / build /
      `mwg:scan` / 源码 Impeccable 全绿
