# Loop 发布说明

## 本次更新：v6 评估新发现收尾（M30）

- **截图确定性（P2）**：4s 状态 / 审计轮询改为按需刷新，`/api/status` 的 token 有效期被归一化，Chromium 字体 / GPU 参数固定，PNG 做偏移量化 + 3×3 中值滤波，写盘前后各要求连续三帧一致。按真实 tailcat 姿态重生成 en/zh 共 16 张快照，跨重启 5 轮逐像素 0 差异，同轮 en/zh 逐字节一致。
- **进程回收收窄（P2）**：`make up` 为 backend / 前端进程树注入一次性 `LOOP_STACK_ID`，`make down` 只回收带标记的 PID 和校验通过的 tailcat 子进程；全局 `pkill -f vite/python -m loop.app` 已移除。
- **异常类名收口（P2）**：8 处对外异常类名泄漏统一走 `safe_exception_detail`；AG-UI HTTP/SSE、harness LLM、JWKS / 令牌校验与 MCP 审计不再暴露 Python 类名。
- **契约与工具（P3）**：CI 作业数与策略门禁命令对齐 CI，发布说明不再声称未经实测的快照重生成；`LOOP_WEB_READY_ATTEMPTS` 可调控制台等待，PID stat 测试改为断言 field 22 语义。
- **验收**：**546 用例、语句与分支覆盖率 100%**（4672 语句 / 1146 分支）；ruff、构建、`mwg:scan` 与源码 Impeccable 均干净。

## 本次更新：v5 评估新发现收尾（M29）

- **截图确定性（P2）**：抓帧时冻结时钟、跳过 4s 状态 / 审计轮询、强制日志行参与布局、等待字体；连续三帧一致才落盘。本次只按真实 tailcat 姿态重生成 `02`/`03`/`04`/`05` 四组共 8 张快照，跨重启 ≤ 10 px 判据并未稳定满足，留待下一节继续修复。资源不可达消息不再泄漏异常类名。
- **PID 回收收窄（P3）**：tailcat PID 文件记录 `pid:starttime`；`make down` 从环境变量 / `.env` / 默认值解析同一 `LOOP_TAILCAT_PID_FILE`，发信号前校验令牌、可执行文件或本栈子孙、命令行，tailcat 的过期文件与 PID 复用不再误杀外部进程；API / 前端仍残留全局 `pkill`，留待下一节修复。
- **契约与启动（P3）**：`requirements.md` §2.2 收录 PID 文件变量；`make up` 在 `/healthz` 之外等待控制台首页 200，消除 E2E / 截图竞态。
- **验收**：**546 用例、语句与分支覆盖率 100%**（4672 语句 / 1146 分支）；demo 6/6，浏览器 E2E 34/34 基线、35/35 插件包。

## 本次更新：v4 评估新发现收尾（M28）

- **失败路径契约（P2）**：tailcat 的 OS 错误（`FileNotFoundError` / `PermissionError`）统一归一化
  为 `TAILCAT_MISSING`；`POST /api/peers/remove` 同时捕获 `LoopError` 与 `OSError`，返回结构化
  503 并写 `allowlist_update/deny` 审计，二进制丢失不再是裸 500 且无审计。
- **隧道自愈（P2）**：重建失败后标记待恢复，下一次策略变更会重试，而不是隧道已 closed 仍回 200；
  成功响应新增 `rebuilt`，仍未恢复则继续 503。
- **错误码（P3）**：`/api/status.network.rebuild_error` 只记录仓库错误码，不再泄漏 Python 异常类名。
- **夹具仅 dev（P3）**：`/fixture.html` 只由 dev server 提供，不再进入 `web/dist` 与镜像；
  CI 断言生产产物中没有该夹具。
- **截图可复现（P3）**：冻结时钟、走 reduced-motion 同步回退、清理瞬态浮层、归一化指纹 / 时间 /
  task id，并只落盘稳定帧；重生成 en/zh 共 16 张快照，06 不再被模态遮罩随机覆盖。
- **进程回收收窄（P3）**：新增 `LOOP_TAILCAT_PID_FILE`，`make down` 只回收本栈记录的 PID（发信号前
  校验命令行）或自身子孙进程，不再 `pkill -x tailcat` 误伤主机上的同名进程。
- **验收**：**546 用例、语句与分支覆盖率 100%**（4661 语句 / 1146 分支）；demo 6/6，
  浏览器 E2E 34/34 基线、35/35 插件包；源码与双页面渲染扫描、ruff 与构建全绿。

## 本次更新：v3 评估报告 §7 收尾（M27）

- **真实 tailcat 生命周期（P2）**：`make down` 按进程名回收孤儿 `serve`/`forward`，
  SIGTERM 宽限期提至 9s 后再 SIGKILL 兜底；隧道不就绪时
  `/api/status.network.e2e_encrypted` 降为 false，不再在端口冲突时谎称加密链路可用。
- **四要素卡片对比度（P2）**：`[step.source]` 由 `slate-500` 改为 `slate-400`；
  新增 `/fixture.html` 固定渲染目标（实色 `ink-700` 底色让扫描器可解析有效背景），
  CI 同时扫描控制台与 fixture；反向改回旧色实测渲染扫描报 `low-contrast` 并失败。
- **门禁不再静默跳过（P2）**：CI 设置 `LOOP_IMPECCABLE_STRICT=1`，找不到 Chromium 即 `exit 1`；
  本地默认仍跳过。`impeccable.sh` 支持一次扫描多个页面。
- **截图与脱敏（P3）**：对比度修复后重生成 en/zh 共 16 张快照；裸 8-hex 只有 `task_id`
  可视为已指纹，E2E 审计断言与实现采用同一规则，不再共享同一盲区。
- **错误契约（P3）**：`/api/peers/remove` 捕获 `LoopError` 返回结构化错误码，
  并补写 `decision=deny` 的 `allowlist_update` 审计事件。
- **验收**：**540 用例、语句与分支覆盖率 100%**（4621 语句 / 1132 分支）；
  `make demo` 6 项；浏览器 E2E 34/34 基线、35/35 插件包（Keycloak 36/37）；
  源码与双页面渲染扫描全绿，`make down` 后无残留 tailcat 进程。

## 本次更新：v2 评估报告遗留缺口闭合

- **审计明细脱敏（P1）**：`AuditLog.record()` 成为唯一写入边界，在事件进入环形缓冲与
  JSONL 前递归指纹化 `detail` 里的 subject / jti / token / peer / psk / dsn / task_id
  等敏感键；已指纹值保持稳定。MCP 工具审计、OAuth 回调、`/api/audit` 与新补的单测 / E2E
  断言都不再让明文主体落盘。
- **真实模式隧道加固**：不再把无效的 `LOOP_AGENT_PEER_KEY` 默认值塞进真实 `--allow` 白名单
  （回环演示仍可用）；`.env.example` 补齐 `LOOP_AUTH_MODE` / `LOOP_TUNNEL_TOKEN` /
  `LOOP_WEB_ORIGIN` / `LOOP_AGENT_PEER_KEY`；真实 PSK 由 tailcat 编码进 `tc...` 地址，
  `LOOP_PSK_ENV` 的值不再是启动前置条件。
- **白名单更新可恢复**：`/api/peers/remove` 把隧道重建放到工作线程，不再卡住 API 事件循环；
  `set_allowed_peers()` 先校验 nodekey，重建失败时回滚旧白名单，
  `/api/status.network.rebuild_error` 暴露失败状态。
- **前端门禁**：Canvas 三处次级文字由 `slate-500` 改为 `slate-400` 以满足 WCAG AA；
  `web/DESIGN.md` 更正为事实；`scripts/impeccable.sh` 发现任意问题（含 advisory）即 `exit 1`；
  CI 在默认 e2e 矩阵复用 dev server 与 Chromium 跑渲染扫描。
- **隐私与文档**：`/api/status.auth.subject` 与 `/api/revoke.jti` 只回指纹；需求 §6.2 补
  Quay.io、§11.4 记录 98 个 harness 用例。上一轮已固定 tailcat v0.8.0 与双重 sha256，
  由 `serve --allow` 在握手阶段真正执行白名单，并新增 Keycloak 自动化 E2E。
- **验收**：**540 用例、语句与分支覆盖率 100%**（4612 语句 / 1128 分支）；`make demo` 6 项；
  浏览器 E2E 34/34 基线、35/35 插件包（Keycloak 36/37）；源码与渲染 Impeccable 扫描、
  `mwg:scan` 0 findings、真实 PostgreSQL RLS 与 catalog 完整性断言全部通过。

## 本次更新：闸口冒用修复与契约加固

- **跨会话闸口冒用（P0）已关闭**：dev `/login` 每次签发唯一 `sub`；workflow / orchestrator
  审计中的 `task_id` 改为指纹，`/api/audit` 序列化时再脱敏一层；`GATE_PENDING` 改为先注册
  闸口再发布。双会话探针结果：冒用方 `409`、本人 `200`，审计中查不到明文 task_id。
- **存储与 CI 门禁收紧**：旧库主键升级按 `contype='p'` 动态查真实约束名；迁移失败使用
  `PG_MIGRATION_FAILED`，只回传语句序号与 SQLSTATE；删除未生效的 `LOOP_PG_SCHEMA`；
  `pglast` 进入 dev 依赖。真实 PostgreSQL CI 补默认授权、写侧 RLS 断言和临时角色口令；
  e2e 作业同时跑 34 项基线与 35 项插件包变体；`scripts/e2e.sh` 退出时恢复
  `keys/allowed_peers.txt`。
- **协议与插件契约**：AgentCard 标准能力与插件能力拆成两个命名空间；`tools/list` 不再
  回显内部 `scope`；插件结果违约或 dispatch 有副作用时 fail-closed；`aud` 严格校验并显式
  配置 `LOOP_TOKEN_LEEWAY`（默认 0）；错误码集中登记并新增 A2UI 四个细分码。
- **Harness 与闸口存储**：`parallel` 模式真正并发，原先只校验不消费的 `LOOP_HARNESS_*`
  现作为请求默认值；`GateDecisionStore` 明确为进程内单例，跨进程 fail-closed；
  Keycloak 关闭 `directAccessGrantsEnabled`。
- **验收**：**529 用例、语句与分支覆盖率 100%**（4512 语句 / 1088 分支）；`make demo` 6 项、
  浏览器 E2E 34/34 基线与 35/35 插件包变体、真实 PostgreSQL 18 读写 RLS 与迁移断言全部通过。
  按决定未改：GHCR PAT、CI 托管地、web harness UI。

## 本次更新：浏览器 E2E 加固

- `make e2e` 提升到 **34 项基线断言**；启用 `LOOP_PLUGIN_PACK=integrations` 时为 **35 项**，
  追加人工闸口正例：连续确认三个强制闸口后，低置信度四要素信封才定稿。
- 新增基线断言：`CAPABILITY_DENIED` 负例、`/api/cards.merged` 一致性、闸口审批未知任务与坏请求
  fail-closed、匿名端点 `SESSION_MISSING`、插件卸载后 AgentCard 技能即时失效。
- 修复前端竞态：审批回写完成时不再误清新到达的闸口，避免运行卡在 `Orchestrating`；
  审计尾部轮询改为登录后启动，首屏控制台不再出现 401。

## 本次更新：安全契约全面落地

- **三闸口真跑到**：`a2a/orchestrator.py` 在派单前 / 入库前 / 报告前三处求值；
  低置信度或降级输出必须经 `POST /api/gates/{task_id}/decision` 显式审批才可定稿。
  Harness 默认 `auto_approve=False`，试图跳过或关闭闸口的补丁会被结构化拒绝。
- **网络与授权**：tailcat 用 argv 传 `--allow`，PSK 仅从 `LOOP_PSK_ENV` 注入白名单子进程环境，
  二进制版本前缀由 `require()` 强制校验；默认 scope 增加 `openid`，ID token 的 nonce 与 `sub`
  和本地 pending auth 绑定。
- **A2UI 与插件**：官方 core 启用 `STRICT_VALIDATION`，内置并注册官方 MCP catalog；
  插件技能按生命周期与 AgentCard 能力集过滤，`choose_skill` 不再静默兜底。
- **存储与 API**：PostgreSQL RLS 改用 `set_config('app.subject', %s, true)`、
  `ALTER TABLE ... FORCE ROW LEVEL SECURITY` 与 `(subject, id)` 复合主键（旧库迁移时自动升级主键），
  HTTP 入口统一绑定请求主体；撤销会话全链路拒绝；新增 `/api/cards.merged`，
  `/api/mcp/call` 所有方法统一走 `TOOLS` 注册表与双门。
- **交付**：CI 扩到 10 个 job（含真 PostgreSQL/RLS、catalog 校验和、ops-screen 构建与浏览器 E2E），
  镜像带上 harness 种子与 migrations，大屏读取真实 `/api/status` 指标，
  GHCR 改用长期 PAT `ARIACOMPUTE_TOKEN`（需 `packages: write`）。
- **验收**：**510 用例、语句与分支覆盖率 100%**（4413 语句 / 1062 分支，0 缺失），
  `make demo` 6 项断言、`make e2e` 34 项基线断言全绿。

## 本次更新：浏览器 E2E 覆盖 Harness 自我优化

- `make e2e` 从 24 项扩展到 **29 项浏览器断言**：在已登录会话中检查
  `/api/harness/status` 与 `/api/harness/experience`、浏览器触发离线优化、运行记录查询、
  人工版本提升，以及 `layer=harness` 审计事件与脱敏。
- 优化请求故意使用空样本集：确定性 mock 不会采纳候选，也不会改写 `EXPERIENCE.md`；
  生成的 `harness/versions/` 已加入 `.gitignore`。CI 步骤名与全部验收文档同步为 29 项断言。

## 本次更新：基于 Harness² 的 Agent 自我优化

参考 Harness²（Recursive Agent Harnessing）文章与项目主页，`loop` 现可在**冻结模型**的前提下优化 Agent 外部 harness：

- **8 类可编辑组件**：`systemprompt` / `guardrails` / `memory` / `tool_guidance` /
  `subagents` / `skills` / `scripts` / `plugins`；以文件形式版本化在 `harness/base/` 与
  `harness/versions/`，原子写、按内容摘要命名。
- **两层递归**：任务内 `base → INV/DOM 双路提案 → Probe → Compose → 择优 → Reflect`，
  支持 `k=1..5` 与并行/串行模式；跨任务经验写入 `harness/library/EXPERIENCE.md`，
  经存储 SPI 建索引、按需检索，绝不静默继承。
- **依证据采纳**：同时检查 precision/recall/F1、有效样本比例与回退幅度；低置信度或降级
  由四要素信封闸口拦截。双门与三闸口不变量不变。
- **模型 Provider SPI**：默认确定性 mock、零 socket；可选 OpenAI 兼容适配器带主机名白名单、
  凭据只按环境变量名引用，错误红化且 fail-closed。
- **新增端点**：`/api/harness/status`、`/versions`、`/versions/{version}`、`/experience`、
  `/runs/{run_id}`、`POST /optimize`、`POST /versions/{version}/promote`。
- **验收**：**510 用例、语句与分支覆盖率 100%**（4413 条语句 / 1062 个分支，0 缺失），
  新增校验、拒绝、闸口与出口负例全部覆盖。

## 本次更新（平台化）

`loop` 从端到端安全 PoC 升级为「**稳定内核 + 通用组件 + 领域插件**」三层平台。
双门不变量与 AG-UI / A2UI 官方协议栈保持不变，垂直领域改为通过插件定制，不再修改内核。

- **四要素契约**：`AIAnswerEnvelope`（结论 / 推理链 / 证据 / 置信度）成为全平台 AI 输出
  单一形态；低置信度（`<0.6`）或 `degraded=true` 强制人工闸口并禁止定稿。
- **13 项通用组件**：`src/loop/components/` —— 三闸口 HITL、台账、报告（Word/PDF）、
  巡检、知识、图谱、RAG、通知、四要素组装。
- **插件框架**：`src/loop/plugins/` —— 严格清单校验（scope 白名单 / 危险键 / 闸口不可关）、
  注册/发现/加载/隔离/卸载生命周期、AgentCard 技能合并（`plugin_of`）。所有资源访问仍只经
  唯一 `Guard.verify_request(...)`，未声明技能返回 `CAPABILITY_DENIED`。
- **样例插件包**：`plugins/` + `src/loop/verticals/` 演示领域定制（经 `install(runtime)` 装配），
  内存存储 + mock 外部系统适配器。
- **可选存储后端**：`LOOP_STORAGE_BACKEND=memory|postgres|agentmem`。PostgreSQL/RLS 以 OAuth
  `sub` 作为行主体（`set_config('app.subject', %s, true)`）；agentmem 经 HTTP `/v1/knowledge` + `/v1/query`
  访问，使用独立 Bearer。凭据只以环境变量名引用，错误红化且 fail-closed，双门判定仍在
  `mcp.guard`。
- **外部系统集成**：compute / monitor / ticket / notify 四类适配器，带主机名出口白名单与独立
  Bearer；未配置 URL 时确定性 mock、零 socket，配置后 fail-closed 且错误红化。样例插件包由
  `LOOP_PLUGIN_PACK=integrations` 显式启用；出站调用不赋予资源权限。
- **独立 3D 运维大屏**：`ops-screen/`（Three.js + ECharts）以 `color-scheme: only dark`
  隔离彩色色板；控制台新增 `FourElementCard` 与 `GateApproval`（原生 `<dialog>`）。
- **新增端点**：`/api/plugins`、`/api/assets(/import)`、`/api/inspection/templates`、
  `/api/knowledge/stale`、`/api/graph/query`、`/api/ai-answers/{id}`、`/api/cards`（合并 AgentCard）。
- **验收基线**：**510 用例、语句与分支覆盖率 100%**（4413 条语句 / 1062 个分支，0 缺失）；`make demo` 6 项断言；
  `web/` 与 `ops-screen/` 构建均通过。
- **覆盖率门禁**：`make test` 与 CI 通过 `--cov-branch --cov-fail-under=100` 强制语句 + 分支双 100%，
  补齐的均为负例与边界分支。
- **浏览器 E2E**：断言从 13 项增至 **29 项**，新增状态徽标/层健康、AgentCard 技能、流程时间线、
  审计详情原生对话框、composer 预设、页脚隧道模式、catalog/合并卡片/平台组件 API 与审计脱敏；
  `LOOP_E2E_SCREEN_URL` 可达时追加大屏 smoke，并把 ops-screen 源加入 CORS 白名单。

## 本次更新（AG-UI 1.0 + A2UI 1.0）

- 传输层全量切换到 **AG-UI 1.0 官方 runtime**：`RunAgentInput`、run/steps/text/tool/state/
  reasoning/activity/subagent/custom 事件族与官方 client SDK；旧的 `a2ui.*` / `audit` /
  `tick` / `done` 自定义 SSE 事件及 `/api/intent`、`/api/events`、`/api/stream/{id}` 已删除。
- 呈现层升级到 **A2UI 1.0 官方 core / catalog / expression / React renderer**；后端使用
  `a2ui-core` / `a2ui-agent-sdk`，前端使用 `@a2ui/web_core` / `@a2ui/react`。
  自建 `seq`、镜像白名单、受限 binding、transport/renderer 全部移除。
- 官方 `@path` / `@call` 表达式由 core 求值；宿主只保留 payload 上限、危险键、组件名检查与脱敏审计。
- 支持 **MCP Apps + A2UI catalog**：工具结果/resource 中的 A2UI 消息由前端渲染；
  浏览器 MCP 调用经 `/api/mcp/call` 代理，所有访问仍只由 `mcp.guard` 双门判定。
- 测试基线更新为 **510 passed、语句与分支覆盖率 100%**（4413 条语句 / 1062 个分支，0 缺失，含后续平台化）；
  `make demo` 6 项、`make e2e` 29 项断言通过新协议。

## 一、总览

`loop` 是一个**端到端安全 PoC**，把四层能力串成一条可观察的交互闭环：
**用户同意 → 私有安全接入 → 多智能体协作 → 动态界面呈现**。它要证明的只有一条不变量：

> 资源只有在**网络门**（peer 公钥位于 tailcat `--allow` 白名单）**且**
> **授权门**（令牌合法、未撤销、具备所需 scope）同时通过时才可访问。

任一单独失效都是拒绝：令牌泄露但不在白名单、公钥在白名单但没有合法令牌，都读不到任何东西。

- 后端：Python 3.12 + `uv` + FastAPI + uvicorn + pydantic v2 + PyJWT。
- 前端：React + TypeScript + Vite 8.3.8 + Tailwind CSS 3.4.17。
- 授权服务：Keycloak 容器（固定 tag），离线可切 `LOOP_AUTH_MODE=dev`。
- 无数据库、无持久化：会话、PKCE 暂存与撤销表都是进程内内存实现。

---

## 二、四层能力

### 2.1 授权层

- OIDC Authorization Code + **PKCE（S256）**，带 `state` 与 `nonce`，只申请显式 scope。
- `loop-agent` public client 开启同意页；演示 realm 默认授予 `mcp:read`，
  `mcp:write` 仅在显式追加时才出现。
- **本地验签**：JWKS 300 秒 TTL 缓存，`kid` 未命中强制刷新一次；签名、`iss`、`aud`、
  `exp`/`iat`、scope、`jti` 撤销全部在本地判定，不逐请求打授权服务。
- `dev` 模式用进程内 HS256 密钥签发，但验签、scope、撤销的判定完全一致——
  它只替换签发方，不放宽任何安全语义。
- 撤销立即生效：本地 `jti` 拒绝表 + Keycloak revoke 端点。

### 2.2 网络层

- tailcat 是唯一网络底座：`tc...` 带外地址、WireGuard PSK、`--allow` 公钥白名单。
- CLI 只经 `src/loop/tailcat/` 单一适配点调用，上游变更被隔离；二进制缺失或版本
  不匹配 `LOOP_TAILCAT_VERSION_PREFIX` 时为**硬错误**。
- 只允许显式降级：`LOOP_ALLOW_INSECURE_TUNNEL=1` 切换到进程内回环代理，
  并在 `/api/status` 与控制台标注 `e2e_encrypted=false`。
- PSK 只以**环境变量名**出现，值不进入配置对象、日志、审计与错误消息。

### 2.3 编排层

- AgentCard 是唯一能力凭据：名称、端点、能力、所需 scope 与已声明 skill。
- 编排器只能委派 Card 显式声明的 skill；越界返回 `CAPABILITY_DENIED`，
  并以 `done{ok:false}` 收尾。
- 委派过程可见：先建立 `main` surface 再下发思考态，专家结果按 id 原地 patch；
  另有 `insights` surface 承载委派摘要与原始载荷。
- 专家 Agent 经隧道调用 MCP，固定携带 `Authorization`、`X-Loop-Peer-Key`、
  `X-Loop-Tunnel-Token` 三个头。

### 2.4 呈现层

- A2UI **1.0 官方栈**：wire / catalog / 数据绑定 / 表达式全部来自 `a2ui-core`、
  `a2ui-agent-sdk` 与 `@a2ui/web_core` / `@a2ui/react`；旧的 `seq`、镜像白名单、
  受限 binding 与自实现 renderer 已移除。
- 官方 `@path` / `@call` 表达式由 core 求值；宿主只做 payload 上限、危险键、
  组件名与审计边界检查，渲染端仍无 DOM 注入。
- 官方 BasicCatalog 定义组件与表达式白名单，MCP catalog 负责工具结果 UI；loop 的宿主边界
  只做 payload 上限、危险键、组件名检查与脱敏审计，不再自建镜像白名单或绑定引擎。
- `{"@path"}` / `{"@call"}` 表达式由官方 core 求值与绑定；前端交给 `@a2ui/react`
  按组件订阅渲染，不再维护前端白名单镜像或 `seq` 校验。
- 每个 surface 的状态由官方 core 按组件 id 增量维护，不再整表重建；
  零代码执行不变：字符串只当文本节点渲染，无 `eval`、无 `dangerouslySetInnerHTML`、
  无 HTML 字符串拼接。

---

## 三、安全不变量

- 双门只有一处实现：`loop.mcp.guard.Guard.verify_request(peer, token, scope)`；
  每次判定都写 `guard_check` 审计，放行与拒绝同样留痕。
- 全部失败路径 Fail-Closed：缺 peer、peer 不在白名单、缺令牌、签名错误、令牌过期、
  `iss`/`aud` 错误、scope 不足、令牌已撤销。
- 网络门先于授权门判定，不在白名单的 peer 无法探测令牌是否有效。
- 写路径由 scope 拒绝：`loop.write_note` 需要 `mcp:write`，默认演示不授予。
- 日志与审计只暴露 `token:sha256:xxxxxxxx` / `peer:sha256:xxxxxxxx` 指纹。

---

## 四、控制台

深色玻璃拟态控制台，顶栏状态灯直接映射四层健康与双门结果：

- **链路控制台**：四层徽章、同意范围、令牌倒计时、隧道模式与白名单规模、
  AgentCard 能力、编排时间线、意图编排器、A2UI 渲染画布、双门矩阵（徽标实时反映最近一次判定 allow/deny）、脱敏事件流。
- **授权与审计**：逐条 scope「能做什么 / 不能做什么」、撤销与会话控制、
  四象限双校验用例、只读审计时间线，以及逐条事件的详情查看。
- A2UI surface 渐进流入、组件按 `id` 做 keyed patch 增量更新；画布显示每个 surface 的
  标识与绑定数据状态。遵循减少动效偏好，`view-transition` 作为渐进增强。
- 交互改用平台原生能力：通知是原生 `popover`（进入 top layer、真有入退场过渡、
  `role="status"`），事件详情用原生 `<dialog>`（焦点由浏览器限制，`Esc` 与遮罩可关），
  主视图切换跑在 `startViewTransition` 里。
- 长事件列表对屏幕外条目延迟渲染（`content-visibility`），意图输入走真实 `<form>`
  隐式提交，输入法合成期的回车不再误发送。
- 可访问性：深色玻璃上的次级静音文字由 `slate-500` 提升为 `slate-400`，
  以在 Impeccable 渲染扫描后满足 WCAG AA 4.5:1 对比度。

---

## 五、前端 Web 指南

`web/` 的权威指南是
[`GoogleChrome/modern-web-guidance`](https://github.com/GoogleChrome/modern-web-guidance)：

- 形态：**Agent Skill + 本地 CLI**，离线 embedding + BM25 检索，不需要网络与 API Key；
  所有入口强制 `DISABLE_TELEMETRY=1`。
- 接入：仓库根 `.mwgrc` 是唯一特性开关（Origin Trial 与不稳定单引擎特性双开）；
  `modern-web-guidance` 以锁定版本进入 devDependency，提供 `mwg:search` /
  `mwg:retrieve` / `mwg:scan` / `mwg:list`；`scripts/mwg-bootstrap.sh` 把随包 skill
  链到 `.mwg/skills/`，由 `make web-guidance` 一键完成。
- 运行时：指南 CLI 需要 Node ≥ 22，而主链路只需 Node 20；`scripts/mwg.sh` 依次解析
  `LOOP_MWG_NODE` / `node` / nvm / `/usr/local/n`，解析失败只降级提示，
  **不阻断** `make setup` 与 `make build`。
- 策略：Baseline 优先。实验特性只有在**能力检测 + 渐进增强 + 与旧行为等价的同步回退**
  三者齐备时才允许采纳；需要注册 Origin Trial token 的 API 不进默认演示链路。
- 规范：`docs/web-guidance.md`（工作流、回退清单、禁止事项、e2e 选择器契约）；
  `AGENTS.md` 只放指针与硬性约定，避免多处重复描述。

本版采纳：原生 `dialog` / `popover`、同文档视图过渡、屏幕外条目 `content-visibility`
延迟渲染、IME 安全的表单隐式提交、`scaleX` 合成层倒计时进度条（`role="progressbar"`）、
标准滚动条属性、`text-wrap: balance/pretty`、`prefers-reduced-motion` 基线，
以及 A2UI 1.0 官方 core 的表达式求值与官方 React renderer 的按组件订阅渲染（零 eval）。

前端渲染检查另由 [Impeccable](https://www.impeccable.style)（`npx impeccable detect`）
承担：它同时扫描源码与真实渲染页面，识别对比度、溢出、触控目标过小与品牌漂移。
`web/DESIGN.md` 与 `web/.impeccable/config.json` 把控制台刻意的高密度深色、品牌青/紫、
辉光、画布网格、嵌套卡片与 10–11px 功能标签登记为设计系统契约，使检查只报真实缺陷。
运行方式：`make impeccable`（源码扫描，无需浏览器）或
`make impeccable URL=http://localhost:5173`（渲染扫描，需 dev server + Chromium，
自动复用 Playwright 缓存）。

---

## 六、工程与交付

- `make setup / web-guidance / up / demo / test / build / e2e / screenshots / down / clean`，全部幂等可重复执行；
  `web-guidance` 刻意不进 `setup`，registry 受限或只有 Node 20 时不会卡住主链路。
- `make up` 拉起 Keycloak（可选）、隧道、API/MCP 服务与 Vite 开发服务器；
  端口被占用时直接失败，避免 vite 静默换端口导致 OAuth 回调跳错应用。
- `make demo` 走真实 HTTP/SSE：同意、委派、双门、A2UI 1.0 多 surface 渲染
  （`main` / `insights` / `mcp-tool`）、撤销、白名单移除全链路。
- `make e2e` 驱动真实浏览器：同意、A2UI 1.0 官方 catalog 多 surface 与 Tabs 流式渲染、
  交互回传、两种双门负例与撤销后拒绝；`LOOP_PLUGIN_PACK=integrations` 追加人工闸口正例（35 项）；
  无浏览器时打印 SKIP，`LOOP_E2E_STRICT=1` 可转为硬失败。
- `make screenshots` 复走该流程并把 8 个状态同时写成 PNG 到 `screenshots/en/` 与
  `screenshots/zh/`（未授权 → 已授权 → 指标画布 → 两种双门拒绝 → 审计四象限 → 撤销 → 失权）。
  截图脚本位于 `screenshots/`；控制台界面仅英文，`zh/` 使用本地化文件名；
  `LOOP_SHOT_LANGS` 可收窄输出目录；en/zh PNG 快照入库供 README 表格引用，`make clean` 不会删除。
- 容器镜像：多阶段构建（Node 22 构建 `web/dist` → python 3.12 按 `uv.lock` 执行
  `uv sync --frozen`），非 root（uid 10001），健康检查只判 HTTP 200。
  `/app/src/loop` 与 `/app/web/dist` 保持 `app.py` 推导静态目录所需的相对位置，
  因此控制台由 API 直接托管，无需额外配置。
- 监听地址：`LOOP_HOST` 在宿主机默认 `127.0.0.1`，镜像内为 `0.0.0.0`，
  端口映射可用且不放宽本机姿态。对外端口：8000（API + 控制台）、
  9100（MCP，默认不对外映射）。
镜像仓库与 tag —— 版本号取自 release tag，绝不回退 Dockerfile 默认值：

| Registry | 镜像 | tag |
| --- | --- | --- |
| DockerHub | `docker.io/<DOCKERHUB_USERNAME>/loop` | `<version>` / `latest` / `sha-<commit>` |
| GHCR | `ghcr.io/ariacompute/loop` | `<version>` / `latest` / `sha-<commit>` |

- 镜像**有意不含 tailcat**，因此运行显式不安全回环并标注 `e2e_encrypted=false`；
  把真实二进制挂到 `/app/bin/tailcat` 并清掉 `LOOP_ALLOW_INSECURE_TUNNEL` 即恢复
  WireGuard E2E。授权层同理默认 `dev` 以便离线演示，接 Keycloak 时覆盖
  `LOOP_AUTH_MODE` / `LOOP_KC_URL`。

```bash
docker run --rm -p 8000:8000 ghcr.io/ariacompute/loop:latest

# 真实 WireGuard E2E：挂载二进制并把降级开关关回去
docker run --rm -p 8000:8000 \
  -v "$PWD/bin/tailcat:/app/bin/tailcat:ro" \
  -e LOOP_ALLOW_INSECURE_TUNNEL=0 \
  ghcr.io/ariacompute/loop:latest
```

- CI 十道并行门禁：`ruff check`、后端 pytest、覆盖率报告、真 PostgreSQL/RLS 与 pglast
  迁移语法、catalog 校验和、web 构建（附 `mwg:scan` 仅提示）、ops-screen 构建、
  浏览器 E2E（`plugin_pack` 双矩阵）、Impeccable 源码扫描，以及 policy job——凭据入库、
  `web/src` 出现注入面、官方 A2UI 1.0 / AG-UI 1.0 依赖锚点缺失都会直接失败。CI 不接触任何 secret。
- 发布顺序：`release: published` → amd64 `load` 构建 → 容器冒烟（`/healthz` 含 `layers`、
  `/` 渲染控制台标题）→ 才推 `linux/amd64,linux/arm64`。`concurrency: release`
  保证 `:latest` 不被迟到的旧版本覆盖。所需配置：`DOCKERHUB_USERNAME`、
  `DOCKERHUB_TOKEN`、`QUAY_USERNAME` / `QUAY_TOKEN`，GHCR 用长期 PAT
  `ARIACOMPUTE_TOKEN`（需 `packages: write`）。

---

## 七、验收

| 门禁 | 命令 | 期望 |
| --- | --- | --- |
| 静态检查 | `ruff check src tests scripts` | 无告警 |
| 单元 + 集成 | `make test` | 529 passed，语句与分支覆盖率 100%（4512 语句 / 1088 分支；AG-UI 1.0 + A2UI 1.0 + 平台 + 存储后端） |
| 指南接入 | `make web-guidance` | 依赖与运行时就绪、skill 已链接；无 Node ≥ 22 时降级 |
| 指南回扫 | `npm --prefix web run mwg:scan` | 0 findings |
| 渲染检查 | `make impeccable`（源码）/ `make impeccable URL=<dev>`（渲染） | 源码 `[]`、渲染 0 findings |
| 构建 | `make build` && `make screen-build` | 控制台 + 运维大屏类型检查与打包均通过 |
| API 冒烟 | `make demo` | 6 项断言 |
| 浏览器 E2E | `make e2e` | 34 项基线断言（状态壳、审计对话框、平台 API、A2UI 1.0 多 surface/Tabs、双门与能力负例、闸口负例、插件生命周期；启用样例插件包 35 项；可选大屏 smoke） |
| 策略门禁 | `git ls-files -- keys bin artifacts`、`grep -rnE 'dangerouslySetInnerHTML\|innerHTML\|eval\(\|new Function' web/src`、`grep -rq 'a2ui.core' src/loop/a2ui`、`grep -rq 'ag_ui' src/loop/agui` | 无越界文件、无注入面、官方协议锚点存在 |
| 镜像 | `docker build -t loop:dev .` 后打 `/healthz` 与 `/` | 200 且含 `layers`；控制台由镜像内产物提供 |
| 发布 | `release.yml`（`release: published`） | 冒烟通过后才出现任何新 tag |

`make demo` 断言：同意授权、编排 + 双门 + A2UI 1.0 多 surface 渲染、写操作 scope 拒绝、
撤销、白名单移除、健康检查。`make e2e` 断言：控制台加载、同意授权、指标流式渲染
（含指标行）、A2UI 1.0 官方 catalog 多 surface 与 Tabs、双门徽标 allow、
交互回传、写操作 `SCOPE_DENIED`、恢复 allow、移除对端后 `PEER_NOT_ALLOWED`、
四象限、撤销提示、撤销后 UI 失权、`auth.revoked=true`。

Python 测试套件现为 **529 用例、语句与分支覆盖率 100%**（4512 条语句 / 1088 个分支，0 缺失）：
AG-UI 事件/运行时、官方表达式、MCP Apps catalog、宿主边界、契约/组件/插件与
样例插件包断言齐备，双门安全断言一条未松。

另有一次浏览器实测（Chrome 157 经 CDP）覆盖：同意授权、发起编排、通知浮层弹出与
自动关闭、审计页 `aria-current`、原生详情对话框打开与 `Esc` 关闭，控制台无报错。

---

## 八、已知限制

这是 PoC，不是生产部署：

- 会话与撤销表在内存中，重启即遗忘。
- 单机演示：回环代理或本机 tailcat，隔离强度弱于真实跨机部署。
- tailcat 引用仍是占位值（`pin-in-runbook`），需在 runbook 记录实测版本后替换。
- Keycloak 全链路为人工验证；自动化 E2E 跑在 `dev` 模式。
- 无速率限制、审计轮转与外部日志采集。
- 镜像只是演示姿态：不带 tailcat（`e2e_encrypted=false`）、默认 `dev` 授权、
  MCP 端口不对外映射；arm64 层由 QEMU 构建，未在原生 arm64 机器上冒烟。
- 前端指南 CLI 需要 Node ≥ 22；只有 Node 20 的机器上检索与回扫不可用，
  此时只受 `docs/web-guidance.md` 的书面规则约束。
- `closedby`、无 `popover`、无 View Transitions 三条回退分支目前只在 Chrome 实测，
  WebKit / Firefox 仍需人工回归。
- 前端渲染检查（Impeccable）的渲染扫描需要本机 Chromium；无浏览器时自动降级为仅源码扫描，
  Playwright 缓存或系统 Chrome 会被自动探测复用。
- A2UI / AG-UI 均为版本固定的 1.0 官方包；旧的 v0.9 自实现 wire 内核与渲染器已移除，
  arm64 镜像仍未在原生机器上冒烟。
- 默认 `memory` 后端仍使用进程内适配器；可选的 `postgres` 与 `agentmem` 后端需要外部服务。
  agentmem 的图谱能力是本地 RAG 投影，不是独立的图谱 API。
- `ops-screen/` 彩色 3D 大屏为独立构建，不进入容器镜像，使用独立端口
  （`LOOP_SCREEN_PORT`，默认 4173）。
