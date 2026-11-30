# 🚀 Loop 发布说明

## 🧭 本次更新：v6 评估新发现收尾（M30）

- 🖼️ **截图确定性（P2）**：4s 轮询按需刷新、状态有效期归一化、Chromium 渲染参数固定、PNG 偏移量化 + 3×3 中值滤波、写盘前后各三帧一致；真实 tailcat 姿态重生成 16 张 en/zh 快照，跨重启 5 轮 0 像素差异、同轮 en/zh 逐字节一致 🖼️
- 🧹 **进程回收收窄（P2）**：`LOOP_STACK_ID` 精确标记 backend / 前端进程树，`make down` 只回收本栈 PID 与校验通过的 tailcat，全局 `pkill` 已移除 🧹
- 🔒 **异常类名收口（P2）**：8 处泄漏统一走 `safe_exception_detail`，HTTP / SSE / 审计不再暴露 Python 类名 🔒
- 📜 **契约与工具（P3）**：CI 作业数与门禁命令对齐，发布说明不再虚报快照重生成，`LOOP_WEB_READY_ATTEMPTS` 可调等待，PID stat 测试锁真实字段语义 📜
- 🎯 **验收**：**546 用例、100% 语句与分支覆盖**（4672 语句 / 1146 分支）；ruff、构建、指南回扫与源码渲染扫描全绿 🎯

## 🧭 本次更新：v5 评估新发现收尾（M29）

- 🖼️ **截图确定性（P2）**：冻结时钟、跳过 4s 轮询、强制日志行布局、等待字体、三帧一致才落盘；资源不可达消息不再泄漏异常类名；本次只重生成 `02`/`03`/`04`/`05` 四组共 8 张，跨重启 ≤ 10 px 判据未稳定满足 🖼️
- 🧹 **PID 回收收窄（P3）**：tailcat PID 文件记录 `pid:starttime` 并校验身份，tailcat 不再误杀外部进程；API / 前端仍有全局 `pkill`，下一节修复 🧹
- 📜 **契约与启动（P3）**：`requirements.md` 收录 PID 文件变量；`make up` 等待控制台首页就绪，E2E / 截图不再抢跑 📜
- 🎯 **验收**：**546 用例、语句与分支覆盖率 100%**（4672 语句 / 1146 分支）；demo 6/6、E2E 34/34 + 35/35 🥳

## 🧭 本次更新：v4 评估新发现收尾（M28）

- 🧾 **失败路径契约（P2）**：tailcat 的 OS 错误统一归一化为 `TAILCAT_MISSING`；`/api/peers/remove` 同时捕获 `LoopError` 与 `OSError`，返回结构化 503 + `allowlist_update/deny` 审计，不再裸 500 🧾
- 🔄 **隧道自愈（P2）**：失败后下一次策略变更会重试重建；成功响应带 `rebuilt`，仍失败继续 503，不再静默回 200 🔄
- 🏷️ **错误码（P3）**：`rebuild_error` 只记仓库错误码，不再泄漏 Python 异常类名 🏷️
- 🧪 **夹具仅 dev（P3）**：`/fixture.html` 不进生产构建与镜像，CI 断言 `dist/fixture.html` 不存在 🧪
- 🖼️ **截图可复现（P3）**：冻结时钟、reduced-motion、清浮层、归一化动态文本与稳定帧；16 张 en/zh 快照重生成，06 不再被模态盖住 🖼️
- 🧹 **进程回收收窄（P3）**：`LOOP_TAILCAT_PID_FILE` + 命令行校验，只回收本栈 tailcat，不再 `pkill -x` 误伤同名进程 🧹
- 🎯 **验收**：**546 用例、语句与分支覆盖率 100%**（4661 语句 / 1146 分支）；demo 6/6、E2E 34/34 + 35/35、源码与双页面渲染扫描、ruff 与构建全绿 🥳

## 🧭 本次更新：v3 评估报告 §7 收尾（M27）

- 🧹 **真实 tailcat 生命周期（P2）**：`make down` 按进程名回收孤儿 `serve`/`forward` 🧹，SIGTERM 宽限期 9s 后 SIGKILL 兜底；隧道不就绪时 `e2e_encrypted=false`，不再谎称加密链路可用 🚫
- 🎨 **四要素卡片对比度（P2）**：`[step.source]` 改 `slate-400` 🌈；新增 `/fixture.html` 固定渲染目标，CI 双页面扫描 🔍；反向改回旧色实测 `low-contrast` 失败 ✅
- 🚦 **门禁不再静默跳过（P2）**：CI 设 `LOOP_IMPECCABLE_STRICT=1`，找不到 Chromium 直接 `exit 1`；`impeccable.sh` 支持多个 URL 🧪
- 🖼️ **截图与脱敏（P3）**：重生成 16 张 en/zh 快照 🖼️；裸 8-hex 只对 `task_id` 有效，E2E 断言同步收紧 🔐
- 🧾 **错误契约（P3）**：`/api/peers/remove` 捕获 `LoopError` 返回结构化错误码，并补 `decision=deny` 审计 🧾
- 🎯 **验收**：**540 用例、语句与分支覆盖率 100%**（4621 语句 / 1132 分支）；`make demo` 6 项、E2E 34/34 + 35/35（Keycloak 36/37）、源码与双页面渲染扫描全绿 🥳

## 🧭 本次更新：v2 评估报告遗留缺口闭合

- 🔐 **审计明细脱敏（P1）**：`AuditLog.record()` 成为唯一写入边界，写环形缓冲 / JSONL 前递归指纹化 `detail` 的 subject / jti / token / peer / psk / dsn / task_id 🧼；已指纹值保持稳定，单测 + E2E 都不再放过明文主体 ✅
- 🛠️ **真实模式隧道加固**：默认短名 `LOOP_AGENT_PEER_KEY` 不再混进真实 `--allow` 白名单 🚦；`.env.example` 补齐四个变量 📝；真实 PSK 藏在 tailcat 的 `tc...` 地址里，`LOOP_PSK_ENV` 的值不再是启动硬条件 🔑
- 🔄 **白名单更新可恢复**：`/api/peers/remove` 用工作线程重建隧道，事件循环不卡 ⚡；nodekey 先校验、失败自动回滚旧策略，`rebuild_error` 暴露状态 🩹
- 🎨 **前端门禁**：Canvas 三处次级文字 `slate-500` → `slate-400` 达到 WCAG AA 🌈；`DESIGN.md` 更正事实；`impeccable.sh` 见 finding 就 `exit 1` 🚫；CI 默认 e2e 矩阵复用 dev server + Chromium 跑渲染扫描 🧪
- 🧾 **隐私与文档**：`/api/status.auth.subject` 与 `/api/revoke.jti` 只回指纹；§6.2 补 Quay.io、§11.4 记录 98 个 harness 用例。上一轮已固定 tailcat v0.8.0 双 sha256、`serve --allow` 真实握手门禁与 Keycloak E2E 🤝
- 🎯 **验收**：**540 用例、语句与分支覆盖率 100%**（4612 语句 / 1128 分支）；`make demo` 6 项、E2E 34/34 基线 + 35/35 插件包（Keycloak 36/37）；Impeccable 源码 / 渲染、`mwg:scan`、真 PG RLS 与 catalog 完整性全绿 🥳

## 🛡️ 本次更新：闸口冒用修复与契约加固

- 🔐 **跨会话闸口冒用（P0）关闭**：dev `/login` 每次签发唯一 `sub`；workflow / orchestrator
  审计里的 `task_id` 指纹化，`/api/audit` 序列化时再脱敏一层；`GATE_PENDING` 改为先注册
  闸口再发布 🧷。双会话探针：冒用方 `409`、本人 `200`，审计看不到明文 task_id ✅
- 🗄️ **存储与 CI 门禁收紧**：旧库主键按 `contype='p'` 动态找真名；迁移失败走
  `PG_MIGRATION_FAILED`（只带语句序号 + SQLSTATE）；删掉没生效的 `LOOP_PG_SCHEMA`；
  `pglast` 进 dev 依赖 🧪。真 PG CI 补默认授权、写侧 RLS 断言、临时角色口令；
  e2e 双矩阵跑 34 / 35 项；`scripts/e2e.sh` 退出恢复 `keys/allowed_peers.txt` 🔁
- 🧩 **协议与插件契约**：AgentCard 标准能力 / 插件能力分家；`tools/list` 不再漏内部
  `scope` 👀；插件结果违约或 dispatch 有副作用直接 fail-closed 🚫；`aud` 严格校验 +
  显式 `LOOP_TOKEN_LEEWAY`（默认 0）🔑；错误码集中登记并新增 A2UI 四个细分码 🏷️
- ⚙️ **Harness 与闸口**：`parallel` 真并发，先前只校验不消费的 `LOOP_HARNESS_*` 现在
  作为请求默认值；`GateDecisionStore` 明确进程内单例、跨进程 fail-closed 🚦；
  Keycloak 关闭 `directAccessGrantsEnabled` 🔒
- 🎯 **验收**：**529 用例、语句与分支覆盖率 100%**（4512 语句 / 1088 分支）；
  `make demo` 6 项、E2E 34/34 基线 + 35/35 插件包、真 PostgreSQL 18 读写 RLS 与迁移断言全绿 🥳
  按决定未改：GHCR PAT、CI 托管地、web harness UI 🙈

## 🎭 本次更新：浏览器 E2E 加固

- `make e2e` 升到 **34 项基线断言**；启用 `LOOP_PLUGIN_PACK=integrations` 时 **35 项** 🧭：
  追加人工闸口正例，连续确认三个强制闸口后低置信度四要素信封才定稿 ✅
- 新增 `CAPABILITY_DENIED`、`/api/cards.merged` 一致性、闸口审批 fail-closed、
  匿名 `SESSION_MISSING`、插件卸载后技能即时失效等负例 🔍
- 修复审批回写误清新闸口的竞态，运行不再卡在 `Orchestrating` 🏃；审计轮询等登录后再启动，首屏无 401 🧹

## 🛡️ 本次更新：安全契约全面落地

- 🚦 **三闸口真跑到**：派单前 / 入库前 / 报告前三处都求值；低置信度或降级输出必须
  经 `POST /api/gates/{task_id}/decision` 显式审批才定稿；Harness 默认 `auto_approve=False`，
  想跳过/关闭闸口的补丁直接结构化拒绝 🚫
- 🔐 **网络与授权**：tailcat argv 传 `--allow`，PSK 只从 `LOOP_PSK_ENV` 注入白名单子进程环境，
  二进制版本前缀 `require()` 把关；默认 scope 加 `openid`，ID token 的 nonce / `sub`
  与本地 pending auth 绑定 🧷
- 🧩 **A2UI 与插件**：官方 core 启用 `STRICT_VALIDATION`，内置并注册官方 MCP catalog；
  插件技能按生命周期与能力集过滤，`choose_skill` 不再静默兜底 🧬
- 🗄️ **存储与 API**：RLS 改成 `set_config('app.subject', %s, true)` + `ALTER TABLE ... FORCE ROW LEVEL SECURITY`
  + `(subject, id)` 复合主键（旧库自动升级），HTTP 入口统一绑定主体；撤销会话全链路拒绝；
  新增 `/api/cards.merged`，`/api/mcp/call` 所有方法统一走 `TOOLS` 与双门 ✅
- 🚀 **交付**：CI 10 个 job（含真 PG/RLS、catalog 校验和、ops-screen 与浏览器 E2E），
  镜像带 harness 种子与 migrations，大屏读真实 `/api/status`，
  GHCR 用长期 PAT `ARIACOMPUTE_TOKEN`（需 `packages: write`）🔑
- 🎯 **验收**：**510 用例、语句与分支覆盖率 100%**（4413 语句 / 1062 分支，0 缺失），
  `make demo` 6 项、`make e2e` 34 项基线断言全绿 🥳

## 🧪 本次更新：E2E 覆盖 Harness 自我优化

- `make e2e` 从 24 项扩到 **29 项浏览器断言** 🧭：登录会话内验证 harness 状态/经验端点、
  浏览器触发离线优化、运行记录查询、人工版本提升与 `layer=harness` 脱敏审计 🔐
- 优化请求用空样本集，确定性 mock 不会采纳候选、不改写 `EXPERIENCE.md`；
  `harness/versions/` 加入 `.gitignore`，CI 步骤名与验收文档同步 29 项 ✅

## 🧬 本次更新：Harness² Agent 自我优化

- 🧊 **冻结模型，只改 harness**：8 类可编辑组件（systemprompt / guardrails / memory /
  tool_guidance / subagents / skills / scripts / plugins）版本化落盘 `harness/base/` 与
  `harness/versions/`，原子写 + 内容摘要 📁
- 🔁 **两层递归**：任务内 base → INV/DOM 双路提案 → Probe → Compose → 择优 → Reflect，
  支持 k=1..5 与并行/串行；跨任务经验写入 `EXPERIENCE.md` 并经存储 SPI 建索引，按需复用 📚
- 📊 **依证据采纳**：F1 + 阈值 + 有效样本比例 + 回退守卫；低置信度/降级由四要素闸口拦截，
  双门与三闸口不变量不变 🚦
- 🤖 **Provider SPI**：默认确定性 mock、零 socket；可选 OpenAI 兼容出口带主机白名单，
  凭据只按环境变量名引用，失败 fail-closed 🔐
- 🆕 **新端点**：`/api/harness/*`（status / versions / experience / runs / optimize / promote）🧭
- ✅ **验收**：**510 用例、语句与分支覆盖率 100%**（4413 语句 / 1062 分支，0 缺失）🎯

## 🧩 本次更新：平台化（契约 / 组件 / 插件）

- `loop` 从端到端安全 PoC 升级成「**稳定内核 + 通用组件 + 领域插件**」三层平台 🏗️；
  双门不变量与 AG-UI/A2UI 官方协议栈不变 🔐
- 🧬 **四要素契约**：`AIAnswerEnvelope`（结论/推理链/证据/置信度）成为全平台 AI 输出单一形态；
  低置信度（`<0.6`）或 `degraded=true` 强制人工闸口并禁止定稿 🚦
- 🧱 **13 项通用组件**：三闸口 HITL、台账、报告（Word/PDF）、巡检、知识、图谱、RAG、通知、四要素组装 🗂️
- 🔌 **插件框架**：严格清单校验（scope 白名单/危险键/闸口不可关）+ 注册/发现/加载/隔离/卸载生命周期 +
  AgentCard 技能合并（`plugin_of`）；资源访问仍只走唯一 `Guard.verify_request(...)`，未知技能 `CAPABILITY_DENIED` 🚫
- 🧩 **样例插件包**：`plugins/` + `src/loop/verticals/` 演示领域定制（经 `install(runtime)` 装配），
  内存存储 + mock 适配器 📦
- 🗄️ **可选存储后端**：`LOOP_STORAGE_BACKEND=memory|postgres|agentmem`。PostgreSQL/RLS 用 OAuth
  `sub` 做行主体（`set_config('app.subject', %s, true)`）；agentmem 经 HTTP `/v1/knowledge` + `/v1/query` 访问，
  使用独立 Bearer；凭据只按环境变量名引用，错误红化且 fail-closed，双门判定仍只在 `mcp.guard` 🔐
- 🔌 **外部系统集成**：compute / monitor / ticket / notify 四类适配器，主机名出口白名单 + 独立 Bearer；
  未配 URL 则确定性 mock、零 socket，配置后 fail-closed 且错误红化。样例包由 `LOOP_PLUGIN_PACK=integrations`
  显式启用；出站调用不赋予资源权限 🚦
- 🖥️ **独立彩色 3D 大屏**：`ops-screen/`（Three.js + ECharts），`color-scheme: only dark` 隔离色板；
  控制台新增 `FourElementCard` 与 `GateApproval`（原生 `<dialog>`）🎨
- 🆕 新端点：`/api/plugins`、`/api/assets(/import)`、`/api/inspection/templates`、
  `/api/knowledge/stale`、`/api/graph/query`、`/api/ai-answers/{id}`、`/api/cards`（合并卡片）🧭
- ✅ 验收：**510 用例、语句与分支覆盖率 100%**（4413 条语句 / 1062 个分支，0 缺失），`make demo` 6 项断言，
  `web/` 与 `ops-screen/` 构建均通过 🎯
- 🧪 覆盖率门禁：`make test` 与 CI 用 `--cov-branch --cov-fail-under=100` 强制语句 + 分支双 100%，负例与边界分支全补齐 🔒
- 🎭 浏览器 E2E 扩到 **29 项**：状态壳、审计详情原生对话框、composer 预设、catalog/卡片/组件 API 与审计脱敏；大屏可达时追加 smoke，并把 ops-screen 源加入 CORS 🖥️

## ✨ 本次更新：AG-UI 1.0 + A2UI 1.0

- 🔄 传输层换成 **AG-UI 1.0 官方 runtime** 🧩：run / step / tool / state / reasoning / activity / subagent / custom 事件族全上，旧自定义 SSE 事件全部退役 🗑️
- 🎨 呈现层换成 **A2UI 1.0 官方 core / catalog / expression / React renderer** 🧱：自建 `seq`、镜像白名单、受限 binding、transport/renderer 全部移除
- 🧮 官方 `@path` / `@call` 表达式由 core 求值，宿主只管 payload 上限、危险键、组件名与审计边界 🛡️
- 🔌 接入 **MCP Apps + A2UI catalog** 🧰：工具结果/resource 里的 A2UI 消息可渲染，浏览器 MCP 调用由 `/api/mcp/call` 代理，双门判定仍只在 `mcp.guard` 🔐
- ✅ 基线更新：pytest **510 passed、语句与分支覆盖率 100%**（4413 条语句 / 1062 个分支，0 缺失，含后续平台化），`make demo` 6 项、`make e2e` 29 项断言通过新协议 🎯

> 一句话：**用户点头 → 私密隧道 → 多智能体接力 → 界面自动长出来**，
> 而资源侧只认一句话——两张门票同时有效才开门。🎫🎫

---

## 🧭 一、它到底证明了什么

- 🛡️ **双门不变量**：网络门（peer 在 `--allow` 白名单）**且** 授权门（合法、未撤销、scope 够）
  同时通过，才放行。
- 🚫 **单腿必挂**：令牌泄露但不在白名单 → 拒；公钥在白名单但没令牌 → 拒。
- 🧾 **拒绝也有据**：每次判定都写 `guard_check` 审计，放行和拒绝一样留痕。

---

## 🔐 二、授权层

- 🔑 **PKCE 全流程**：Authorization Code + S256，`state` 与 `nonce` 一个不少，只申请显式 scope。
- 🏢 **两种模式一套语义**：Keycloak 容器，或离线 `LOOP_AUTH_MODE=dev`；验签、scope、撤销判定完全一致。
- ⚡ **本地验签**：JWKS 缓存 300 秒，`kid` 换了就强制刷新；签名、`iss`、`aud`、`exp`、scope、`jti` 全在本地判。
- 🧯 **撤销即刻生效**：本地 `jti` 拒绝表 + Keycloak revoke，撤销后同一令牌立刻失效。
- 🙈 **只记指纹**：日志里只有 `token:sha256:xxxxxxxx`，没有明文令牌。

---

## 🕳️ 三、网络层

- 🌐 **tailcat 唯一底座**：`tc...` 带外地址、WireGuard PSK、`--allow` 公钥白名单。
- 🧩 **单一适配点**：所有 CLI 调用收在 `src/loop/tailcat/`，上游怎么改都炸不到业务层。
- ⛔ **版本不合就硬错**：缺二进制或版本前缀不匹配直接失败，绝不静默降级。
- 🚧 **降级必须显式**：只有 `LOOP_ALLOW_INSECURE_TUNNEL=1` 才走回环代理，
  并老实标注 `e2e_encrypted=false`。

---

## 🤝 四、编排层

- 🪪 **AgentCard 是唯一能力凭据**：端点、能力、所需 scope、已声明 skill，白纸黑字。
- 🎯 **只派 Card 上写过的活**：没声明就 `CAPABILITY_DENIED`，并以 `done{ok:false}` 收尾。
- 👀 **过程可见**：先建 `main` surface 再推思考态，专家结果按 id 原地 patch；
  另有 `insights` surface 装委派摘要和原始载荷，不是憋到最后才吐。
- 📮 **三头齐发**：专家经隧道调 MCP，固定带 `Authorization`、`X-Loop-Peer-Key`、`X-Loop-Tunnel-Token`。

---

## 🎨 五、呈现层

- 🧱 **UI 是数据不是代码**：A2UI **1.0 官方栈**，wire / catalog / 表达式全部来自
  `a2ui-core` 与 `@a2ui/web_core` / `@a2ui/react` 🧩；旧 `seq` / 镜像白名单 / 受限 binding 已退役 🗑️
- 🗂️ **多 surface + 官方表达式**：`@path` / `@call` 由官方 core 求值 🧮；宿主只管
  payload 上限、危险键、组件名与审计边界，渲染端没有 DOM 注入 🚫
- 🧾 **官方 catalog 白名单**：组件与表达式由 BasicCatalog / MCP catalog 定义，
  宿主只做 payload 上限、危险键、组件名检查与脱敏审计，不再自建镜像白名单 🏷️
- 🧮 **官方 core 求值**：`{"@path"}` / `{"@call"}` 表达式与数据绑定由官方 core 负责，
  前端交给 `@a2ui/react` 按组件订阅渲染，不再维护白名单镜像或 `seq` 校验。
- ⚡ **增量渲染**：surface 状态由官方 core 按组件 id 增量维护，不再整表重建；
  零代码执行不变：字符串只当文本节点，没有 `eval`、没有 `dangerouslySetInnerHTML` 🚫

---

## 🖥️ 六、控制台

- 🌌 **深色玻璃拟态**：顶栏四层状态灯，一个眼神看清哪层在喘气。
- 🧵 **链路控制台**：scope 徽章、令牌倒计时、隧道模式、AgentCard、编排时间线、
  意图输入、A2UI 画布、双门矩阵（徽标实时反映最近一次判定 allow/deny）、脱敏事件流。
- 🧮 **授权与审计**：每条 scope 能做什么 / 不能做什么、撤销与移除对端、
  四象限用例、只读审计时间线。
- ✨ **渐进渲染**：surface 一条条淡入，组件按 `id` 做 keyed patch，画布标出 surface 与绑定状态，尊重「减少动效」偏好。
- 🪟 **原生浮层当家**：通知是 `popover`（进 top layer、真入退场、`role="status"`），
  事件详情是原生 `<dialog>`（焦点浏览器管、`Esc`/遮罩可关），切页跑 `startViewTransition`。
- 🚀 **屏幕外先不算**：长列表用 `content-visibility` 延迟渲染，倒计时改 `scaleX` 合成层。
- ⌨️ **输入法友好**：意图输入走真实 `<form>`，中文选词时敲回车不会把半截话发出去。
- ♿ **对比度达标**：深色玻璃上的次级静音文字由 `slate-500` 升到 `slate-400`，
  过了 WCAG AA 4.5:1（Impeccable 渲染扫描前的最后一块短板）。

---

## 🧠 七、前端 Web 指南

- 📚 **指南即规范**：`web/` 的权威指南是
  [GoogleChrome/modern-web-guidance](https://github.com/GoogleChrome/modern-web-guidance)，
  落地成 `docs/web-guidance.md`，`AGENTS.md` 只留指针和硬约束。
- 🔌 **离线可查**：Agent Skill + 本地 CLI，embedding + BM25 全离线，不要网络不要 Key；
  所有入口强制 `DISABLE_TELEMETRY=1`，检索词不出本机。
- ⚙️ **一条命令接入**：仓库根 `.mwgrc` 管特性开关（Origin Trial 与不稳定特性双开），
  `mwg:search` / `mwg:retrieve` / `mwg:scan` 三个脚本负责用，
  `make web-guidance` 负责装；skill 落到 `.mwg/skills/` 且不进版本库。
- 🧩 **Node 版本不打架**：指南 CLI 要 Node ≥ 22，主链路只要 20；`scripts/mwg.sh`
  自己去找（环境变量 → `node` → nvm → `/usr/local/n`），找不到就降级提示，
  绝不把 `make setup` / `make build` 带崩。
- 🧪 **实验特性有门槛**：Baseline 优先；新 API 必须**能力检测 + 渐进增强 + 同步回退**，
  要注册 Origin Trial token 的别进默认演示链路。
- 🔍 **渲染检查交给 Impeccable**：`npx impeccable detect` 同时扫源码和真实渲染页面，
  查对比度、溢出、触控目标过小与品牌漂移；`web/DESIGN.md` + `web/.impeccable/config.json`
  把高密度深色、品牌青/紫、辉光、画布网格、嵌套卡片、10–11px 标签登记成设计契约，
  只报真问题。`make impeccable` 扫源码，`make impeccable URL=<dev>` 扫渲染（要 dev server + Chromium）🖥️

---

## 🧰 八、工程与交付

- ⚙️ `make setup / up / demo / test / build / e2e / screenshots / down / clean`，幂等、可重复。
- 🚦 端口被占用直接失败，不让 vite 偷偷换端口把 OAuth 回调带沟里。
- 🧪 `make demo`：6 项 API 断言，真实 HTTP/SSE，含 A2UI 1.0 多 surface 渲染（`main` / `insights` / `mcp-tool`）。
- 🎭 `make e2e`：34 项基线浏览器断言（状态壳、审计对话框、平台 API、A2UI 1.0 官方 catalog 多 surface 与 Tabs、双门负例 `SCOPE_DENIED` / `PEER_NOT_ALLOWED`、闸口 / 能力负例与插件生命周期），`LOOP_PLUGIN_PACK=integrations` 时 35 项含人工闸口正例；大屏可达时追加 smoke；没浏览器就 SKIP，`LOOP_E2E_STRICT=1` 变硬失败。
- 📸 `make screenshots`：自动截图 8 个控制台状态为 PNG，同时写入 `screenshots/en/` 与 `screenshots/zh/`（zh 用本地化文件名）；快照入库供 README 引用，`make clean` 不删除 ✨
- 🐳 多阶段镜像（Node 22 出 `web/dist` → python 3.12 + `uv sync --frozen`），
  非 root（uid 10001），健康检查只判 HTTP 200；`/app/src/loop` 与 `/app/web/dist`
  保持相对位置，控制台由 API 直接托管 📦
- 📡 监听只认 `LOOP_HOST`：宿主默认 `127.0.0.1`，镜像内 `0.0.0.0`；
  对外 8000（API + 控制台）、9100（MCP，默认不出容器）
🏷️ 版本号取 release tag，Dockerfile 默认值绝不顶上来：

| 📦 Registry | 🖼️ 镜像 | 🏷️ tag |
| --- | --- | --- |
| DockerHub | `docker.io/<DOCKERHUB_USERNAME>/loop` | `<version>` / `latest` / `sha-<commit>` |
| GHCR | `ghcr.io/ariacompute/loop` | `<version>` / `latest` / `sha-<commit>` |

- 🚧 镜像有意不带 tailcat，所以老实跑不安全回环并标注 `e2e_encrypted=false`；
  把二进制挂到 `/app/bin/tailcat`、把 `LOOP_ALLOW_INSECURE_TUNNEL` 关回 0，真加密就回来了 🔐
- ✅ CI 十道门：`ruff` / 后端 pytest / 覆盖率报告 / 真 PG + pglast 迁移语法 / catalog 校验和 /
  web 构建 + `mwg:scan`（仅提示）/ ops-screen 构建 / Playwright E2E（`plugin_pack` 双矩阵）/
  Impeccable 源码扫描 / policy（凭据入库、`web/src` 注入面、官方 A2UI/AG-UI 依赖锚点缺失
  都直接红）；发布先 amd64 冒烟（`/healthz` 的 `layers` + 控制台标题）
  再推 DockerHub + Quay.io + GHCR 多架构 🚀
- 🔑 发布只认五类凭据：`DOCKERHUB_USERNAME` / `DOCKERHUB_TOKEN`、
  `QUAY_USERNAME` / `QUAY_TOKEN`、GHCR 长期 PAT `ARIACOMPUTE_TOKEN`
  （需 `packages: write`）；CI 一个 secret 都不碰 🙈

```bash
docker run --rm -p 8000:8000 ghcr.io/ariacompute/loop:latest
```

---

## 📊 九、验收成绩单

| 🧪 门禁 | 📋 命令 | 🎯 结果 |
| --- | --- | --- |
| 静态检查 | `ruff check src tests scripts` | 无告警 |
| 单元 + 集成 | `make test` | 529 passed，语句与分支覆盖率 100%（4512 语句 / 1088 分支；AG-UI 1.0 + A2UI 1.0 + 平台 + 存储后端） |
| 指南接入 | `make web-guidance` | 依赖与运行时就绪；无 Node ≥ 22 时降级 🪂 |
| 指南回扫 | `npm --prefix web run mwg:scan` | 0 findings 🎯 |
| 渲染检查 | `make impeccable` / `make impeccable URL=<dev>` | 源码 `[]`、渲染 0 findings 🎯 |
| 构建 | `make build` && `make screen-build` | 控制台 + 运维大屏类型检查与打包均通过 |
| API 冒烟 | `make demo` | 6 项断言 |
| 浏览器 E2E | `make e2e` | 34 项基线断言（状态壳、审计对话框、平台 API、A2UI 1.0 多 surface/Tabs、双门与能力负例、闸口负例、插件生命周期；启用样例插件包 35 项；可选大屏 smoke） |
| 策略门禁 | `git ls-files -- keys bin artifacts` / `grep` 注入面 / 官方协议锚点 | 全绿 🔒 |
| 镜像 | `docker build -t loop:dev .` 起容器打 `/healthz` + `/` | 200 含 `layers`、首页是控制台 🖼️ |
| 发布 | `release.yml`（`release: published`） | 冒烟不过 → registry 里啥也不多 🚦 |

Python 测试套件现为 **529 用例、语句与分支覆盖率 100%** 🧪（4512 条语句 / 1088 个分支，0 缺失）：
AG-UI 事件/运行时、官方表达式、MCP Apps catalog、宿主边界、契约/组件/插件与
样例插件包断言齐备，双门安全断言一个都没松 🔒

额外还有一次真人（其实是无头）浏览器实测 🕵️：登录 → 编排 → 通知浮层弹出并自动消失 →
审计页 `aria-current` → 原生详情对话框开、`Esc` 关，控制台 `errors: []`。

---

## ⚠️ 十、先说清楚

- 🧠 会话与撤销表在内存里，重启就忘。
- 🖥️ 单机演示，回环代理或本机 tailcat，隔离强度不如真实跨机。
- 📌 tailcat 引用还是占位值 `pin-in-runbook`，测好了要写进 runbook。
- 🔬 Keycloak 全链路人工验证，自动化 E2E 跑在 `dev` 模式。
- 🧯 没有速率限制、审计轮转与外部采集——PoC 就是 PoC，别拿去上生产。
- 🐳 镜像只是演示姿态：不带 tailcat（`e2e_encrypted=false`）、默认 `dev` 授权、
  MCP 端口不出容器；arm64 层靠 QEMU 构建，还没在原生 arm64 上跑过冒烟。
- 🐢 指南 CLI 要 Node ≥ 22，只有 Node 20 的机器上检索和回扫用不了，
  这时就只剩 `docs/web-guidance.md` 的书面规矩在管你。
- 🧪 `closedby`、无 `popover`、无 View Transitions 三条回退分支只在 Chrome 上试过，
  WebKit / Firefox 还得人工回归一遍。
- 🔍 Impeccable 的渲染扫描要本机 Chromium；没有就自动降级只扫源码，
  Playwright 缓存或系统 Chrome 会被自动认出来复用 🧩
- 🗂️ A2UI / AG-UI 都是锁定版本的 1.0 官方包；旧的 v0.9 自实现 wire 内核与渲染器已退役，
  arm64 镜像还没在原生机器上跑过冒烟 🔐
- 🧠 默认 `memory` 后端仍用进程内适配器；可选的 `postgres` 与 `agentmem` 后端需要外部服务；
  agentmem 的图谱能力是本地 RAG 投影，不是独立图谱 API 🚧
- 🖥️ `ops-screen/` 彩色 3D 大屏是独立构建，不进容器镜像，独立端口
  （`LOOP_SCREEN_PORT`，默认 4173）🎛️
