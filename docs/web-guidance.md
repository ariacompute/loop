# Web 前端指南（modern-web-guidance）

本文件是 `web/` 前端的**唯一权威指南**。写或改任何 HTML / CSS / 客户端 JS（含 React 组件、Tailwind 类、动效、表单、可访问性、性能）之前，先按本文件检索指南，再动手。

指南来源：[`GoogleChrome/modern-web-guidance`](https://github.com/GoogleChrome/modern-web-guidance)
（Apache-2.0，`guides/` 正文 CC-BY 4.0）。它是 **Agent Skill + 本地 CLI**，不是 MCP 服务；检索为离线 embedding + BM25，不需要网络与 API Key。

## 1. 接入方式

| 组成 | 位置 | 说明 |
| --- | --- | --- |
| 特性门控 | `.mwgrc`（仓库根，入库） | `allowOriginTrials` 与 `allowVolatileFeatures` 均开启 |
| 依赖 | `web/package.json` → `devDependencies.modern-web-guidance` | 版本锁定，不跟随 `latest` |
| CLI 执行器 | `scripts/mwg.sh` | 解析满足要求的 Node，强制 `DISABLE_TELEMETRY=1` |
| 自检/落地 | `scripts/mwg-bootstrap.sh`（`make web-guidance`） | 校验依赖与 Node，把 skill 链接到 `.mwg/skills/`（gitignore） |
| 检索入口 | `web/package.json` 的 `mwg:*` 脚本 | 见下表 |

```bash
make web-guidance                                   # 首次接入 / 升级后自检
npm --prefix web run mwg:search -- "native dialog"  # 检索用例
npm --prefix web run mwg:retrieve -- "dialog"       # 取回指南正文（多个 ID 逗号分隔）
npm --prefix web run mwg:scan                       # 旧式写法回扫
```

**Node 版本**：`modern-web-guidance` 要求 Node ≥ 22，而 loop 主链路（Vite 8）要求 Node ≥ 20.19。
`scripts/mwg.sh` 会依次尝试 `LOOP_MWG_NODE`、当前 `node`、`~/.nvm/versions/node/*`、
`/usr/local/n/versions/node/*`。都不可用时打印降级提示并以 0 退出——
**指南缺失不阻断开发与构建**，但本文件的硬约束仍然有效。

**遥测**：所有入口都设置 `DISABLE_TELEMETRY=1`。loop 是安全 PoC，检索查询不外发。

## 2. 工作流

1. **search**：用一个 2–5 词的动作用例描述**单个**平台能力，例如
   `native dialog modal`、`light dismiss dialog`、`native popover toast`。
   不要带框架名（React / Tailwind）、组件名或业务名词；复合需求拆成多次检索。
2. **retrieve**：按 `id` 取回指南正文，同时取回相关的通用指南
   （`html`、`css`、`forms`、`accessibility`、`performance`、`motion` 等）。
   输出较大时 CLI 会写入临时文件，按提示整份读完，不要只看开头。
3. **实现**：对照指南落代码，只做任务需要的部分，不强加未要求的能力。
4. **回扫**：改动完成后跑 `npm --prefix web run mwg:scan`，确认没有引入新的旧式写法。

只有做「开放式整体现代化」时才用 `legacy-scan`；改某个具体功能时不要拿它当验收手段。

## 3. Baseline 与实验特性策略

`.mwgrc` 双开（Origin Trial + 不稳定单引擎特性），允许检索与采纳实验性 API，但**必须**：

- 用**能力检测**而不是 UA/版本号判断，例如 `"startViewTransition" in document`、
  `Object.hasOwn(HTMLElement.prototype, "popover")`。
- **降级分支与当前行为等价**，且是同步可用的，不允许「不支持就白屏」。
- 优先用 `@supports` / `@media (prefers-reduced-motion: no-preference)` 门控 CSS，
  而不是靠构建时替换。
- 需要注册的 Origin Trial 特性（例如某些新 API 的 token）**不得**默认进入演示链路；
  准入标准是「无 token 时仍能完整跑通 `make demo` 与 `make e2e`」。
- 在 PR / 改动说明里写清：用了哪个特性、检测方式、回退行为。

## 4. 本前端已采纳的模式

| 能力 | 用在哪 | 回退 |
| --- | --- | --- |
| 原生 `<dialog>` + `showModal()` | 审计事件详情（`EventDetailDialog`） | 条件渲染的遮罩层，保留 Esc 与焦点回收 |
| `popover` 属性（rule 3：toast 不是 dialog） | 全局通知（`Toast`） | 固定定位卡片 + `aria-live="polite"` |
| `@starting-style` + `transition-behavior: allow-discrete` + `overlay` | 顶层浮层入退场 | 直接显隐，不做动画 |
| View Transitions（`document.startViewTransition`） | 主视图切换 | 同步切换 |
| `content-visibility: auto` + `contain-intrinsic-size` | 事件与校验日志第 7 条起（首屏可见条目保持正常渲染） | 正常渲染（无副作用） |
| IME-safe Enter 提交（原生表单隐式提交代替 `keydown`） | 意图输入框、A2UI TextField/Form 组件 | 无（这是正确性修复，不是增强） |
| 官方 core 节点订阅（React key=id，不整表重建） | A2UI 1.0 `@a2ui/react` 渲染 | 无（官方 renderer 只更新受影响节点） |
| 官方 core 表达式求值 | A2UI 1.0 `@path` / `@call` 数据绑定 | 无（官方 core 求值；宿主限制 payload 与危险键） |
| `transform: scaleX()` + `role="progressbar"` | 令牌剩余有效期 | 正常宽度变化（无副作用） |
| `text-wrap: balance` / `pretty` | 标题与说明文字 | 浏览器自动折行 |
| `prefers-reduced-motion` | 全局动效基线 | `.reduce-motion` 类仍可手动关闭 |

**原生顶层元素的三条硬性细节**（来自 `dialog` / `animate-to-from-top-layer`）：

- `dialog:modal { overscroll-behavior: contain }` 与
  `dialog::backdrop { overflow: hidden; overscroll-behavior: contain }` 必须同时写；
  **不要**用 `overflow: hidden` 或 `position: fixed` 锁 `html`/`body`。
- 顶层元素的过渡列表**必须**包含 `overlay` 与 `display`，否则退出动画会被裁掉。
- 原生模态**不要**手写 `role="dialog"`、`aria-modal`、焦点陷阱或 `inert` 切换；
  浏览器已提供，重复实现只会冲突。

## 5. 硬性禁止

- 禁止 `dangerouslySetInnerHTML`、`eval`、`new Function`、`innerHTML` 拼接。
  A2UI 渲染端只把字符串当文本节点——现代 API 不得以任何形式绕过这条约束。
- 禁止为「现代化的写法」引入新的重依赖（已有 `clsx` / `lucide-react` / `tailwindcss-animate`
  之外的 UI 库不新增）；优先用平台能力。
- 禁止无条件加载 polyfill。确需 polyfill 时先能力检测，再动态 `import()`。
- 禁止改动 e2e 契约（选择器契约，缺浏览器时 `make e2e` 打印 SKIP）：页面标题
  `Loop Security Agent Console`、`input[aria-label="意图输入"]`、以及以下角色名 /
  可见文案——`Start authorization`(link)、`Start orchestration`(submit)、
  `Collect again`(A2UI Button)、`Auth & audit`(nav)、`Revoke token`(审计页) /
  `Revoke all authorization now`(授权卡)、`Link console`(nav)、
  `Remove allow-listed peer`(button)，和 `table tbody tr` 的结构。只允许**追加**
  语义属性（`aria-current`、`enterkeyhint`、`aria-live`、`autofocus` 等）。
  e2e 断言集（见 `scripts/e2e-flow.js`）：控制台加载 → 授权完成 → 只读指标渲染
  （含指标行）→ A2UI 1.0 官方 basic catalog 多 surface（surface:main / surface:insights）与
  Tabs 渲染 → 双门徽标 allow → 交互反馈下一轮 → 写操作 SCOPE_DENIED 且徽标 deny
  → 读操作恢复 allow → 移除对端后 PEER_NOT_ALLOWED 且徽标 deny → 审计四象限 4 行
  → 撤销令牌 → UI 失去授权 → 后端 status 标记 revoked 且含 mcp:read。
  A2UI 渲染出的断言目标（指标行、Tabs 按钮）由官方 basic catalog 的 Web Component DOM
  决定：指标行是 `.a2ui-list-item-none`（仅在设置旧 `listStyle` 时才会是 `<li>`，
  而 v1.0 List schema 不暴露该属性），Tabs 按钮是 `.a2ui-tab-button`（无 `role="tab"`）。
  升级 `@a2ui/web_core` 时若这些断言失效，先核对渲染 DOM 再改 `scripts/e2e-flow.js`。
- 禁止把 token / PSK / 公钥明文写进 DOM、日志或错误提示。

## 6. 提交前自检

```bash
npm --prefix web run mwg:scan     # 旧式写法回扫
npm --prefix web run build        # tsc --noEmit && vite build
make test                         # 后端四层断言不受影响
make e2e                          # 授权→渲染→交互→双门负例→撤销（无浏览器时打印 SKIP）
```
