# 🚀 Loop 发布说明 · v0.1.0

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
- 👀 **过程可见**：先流式推「思考中」，专家结果再原地替换，不是憋到最后才吐。
- 📮 **三头齐发**：专家经隧道调 MCP，固定带 `Authorization`、`X-Loop-Peer-Key`、`X-Loop-Tunnel-Token`。

---

## 🎨 五、呈现层

- 🧱 **UI 是数据不是代码**：`create` / `update` / `delete`，`seq` 严格递增，`extra="forbid"`。
- 🧾 **五类组件白名单**：`Card` / `Text` / `Button` / `Input` / `List`，属性逐项校验、长度封顶。
- 🔍 **前端同源镜像校验**：未知组件、额外属性、悬空子引用、`seq` 回退——整条拒绝，不半渲染。
- 🚫 **零代码执行**：字符串只当文本节点，没有 `eval`、没有 `dangerouslySetInnerHTML`。

---

## 🖥️ 六、控制台

- 🌌 **深色玻璃拟态**：顶栏四层状态灯，一个眼神看清哪层在喘气。
- 🧵 **链路控制台**：scope 徽章、令牌倒计时、隧道模式、AgentCard、编排时间线、
  意图输入、A2UI 画布、双门矩阵、脱敏事件流。
- 🧮 **授权与审计**：每条 scope 能做什么 / 不能做什么、撤销与移除对端、
  四象限用例、只读审计时间线。
- ✨ **渐进渲染**：组件一条条淡入，按 `id` 增量 patch，尊重「减少动效」偏好。

---

## 🧰 七、工程与交付

- ⚙️ `make setup / up / demo / test / build / e2e / down / clean`，幂等、可重复。
- 🚦 端口被占用直接失败，不让 vite 偷偷换端口把 OAuth 回调带沟里。
- 🧪 `make demo`：6 项 API 断言，真实 HTTP/SSE。
- 🎭 `make e2e`：8 项浏览器断言；没浏览器就 SKIP，`LOOP_E2E_STRICT=1` 变硬失败。
- 🐳 多阶段镜像（Node 22 → python 3.12 + `uv sync --frozen`），非 root（uid 10001），
  健康检查只判 HTTP 200；镜像有意不带 tailcat，所以老实跑不安全回环。
- ✅ CI 四道门：`ruff` / `pytest` / `tsc + vite build + mwg:scan` / policy；
  发布先 amd64 冒烟再推 DockerHub + GHCR 多架构。

---

## 📊 八、验收成绩单

| 🧪 门禁 | 📋 命令 | 🎯 结果 |
| --- | --- | --- |
| 静态检查 | `ruff check src tests scripts` | 无告警 |
| 单元 + 集成 | `uv run pytest -q` | 45 passed |
| 构建 | `make build` | 类型检查 + 打包通过 |
| API 冒烟 | `make demo` | 6 项断言 |
| 浏览器 E2E | `make e2e` | 8 项断言 |

---

## ⚠️ 九、先说清楚

- 🧠 会话与撤销表在内存里，重启就忘。
- 🖥️ 单机演示，回环代理或本机 tailcat，隔离强度不如真实跨机。
- 📌 tailcat 引用还是占位值 `pin-in-runbook`，测好了要写进 runbook。
- 🔬 Keycloak 全链路人工验证，自动化 E2E 跑在 `dev` 模式。
- 🧯 没有速率限制、审计轮转与外部采集——PoC 就是 PoC，别拿去上生产。
