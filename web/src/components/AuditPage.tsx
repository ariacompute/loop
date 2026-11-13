import clsx from "clsx";
import { CheckCircle2, KeyRound, LockKeyhole, ShieldOff, Unplug, XCircle } from "lucide-react";
import { AuditRecord, StatusPayload } from "../api/client";
import { SCOPE_INFO } from "../lib/scopes";
import { EventLog } from "./EventLog";

interface AuditPageProps {
  status: StatusPayload | null;
  events: AuditRecord[];
  onRevoke: () => void;
  onRemovePeer: () => void;
  onLogout: () => void;
  busy: boolean;
}

interface Quadrant {
  title: string;
  token: string;
  peer: string;
  scope: string;
  expected: "allow" | "deny";
  reason: string;
}

const QUADRANTS: Quadrant[] = [
  {
    title: "有令牌，无 peer-proof",
    token: "✓",
    peer: "✗",
    scope: "✓",
    expected: "deny",
    reason: "PEER_PROOF_INVALID",
  },
  {
    title: "有 peer-proof，无令牌",
    token: "✗",
    peer: "✓",
    scope: "✗",
    expected: "deny",
    reason: "TOKEN_MISSING",
  },
  {
    title: "两层通过，scope 不足",
    token: "✓",
    peer: "✓",
    scope: "✗",
    expected: "deny",
    reason: "SCOPE_INSUFFICIENT",
  },
  {
    title: "两层齐备且 scope 命中",
    token: "✓",
    peer: "✓",
    scope: "✓",
    expected: "allow",
    reason: "OK",
  },
];

const TONE_CLASS: Record<string, string> = {
  success: "border-state-ok/35 bg-state-ok/[0.07]",
  info: "border-brand-cyan/35 bg-brand-cyan/[0.07]",
  warning: "border-state-warn/35 bg-state-warn/[0.07]",
  danger: "border-state-deny/35 bg-state-deny/[0.07]",
};

export function AuditPage({ status, events, onRevoke, onRemovePeer, onLogout, busy }: AuditPageProps) {
  const auth = status?.auth;
  const authenticated = Boolean(auth?.authenticated) && !auth?.revoked;
  const scopes = auth?.scopes ?? [];
  const expires = auth?.expires_at
    ? new Date(auth.expires_at * 1000).toLocaleTimeString("zh-CN", { hour12: false })
    : "—";

  return (
    <div className="flex flex-col gap-3">
      <section className="glass overflow-hidden p-0">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/[0.06] px-4 py-3">
          <div>
            <h2 className="text-[15px] font-semibold text-slate-100">授权与审计</h2>
            <p className="mt-0.5 text-[11.5px] text-slate-400">
              最小权限、可撤销、可审计：每一项 scope 都必须在资源侧被显式校验。
            </p>
          </div>
          <div className="flex items-center gap-2">
            <span className="chip font-mono">
              <KeyRound className="h-3 w-3 text-brand-cyan" />
              {auth?.token ?? "token:—"}
            </span>
            <span
              className={clsx(
                "rounded-full border px-2.5 py-1 text-[11px]",
                authenticated
                  ? "border-state-ok/40 bg-state-ok/10 text-state-ok"
                  : "border-state-deny/40 bg-state-deny/10 text-state-deny"
              )}
            >
              {authenticated ? `有效至 ${expires}` : "无有效授权"}
            </span>
          </div>
        </div>

        <div className="grid gap-3 p-4 lg:grid-cols-2">
          <div>
            <div className="mb-2 text-[11px] uppercase tracking-[0.16em] text-slate-500">同意的权限范围</div>
            <div className="flex flex-col gap-2">
              {SCOPE_INFO.map((scope) => {
                const granted = scopes.includes(scope.id);
                return (
                  <article
                    key={scope.id}
                    className={clsx("rounded-xl border px-3 py-2.5", TONE_CLASS[scope.tone])}
                  >
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[11px] text-slate-200">{scope.id}</span>
                      <span className="text-[11px] text-slate-400">{scope.title}</span>
                      <span
                        className={clsx(
                          "ml-auto rounded-full border px-1.5 py-px text-[9.5px] font-mono",
                          granted
                            ? "border-state-ok/40 bg-state-ok/10 text-state-ok"
                            : "border-white/10 bg-white/[0.04] text-slate-500"
                        )}
                      >
                        {granted ? "已授予" : "未授予"}
                      </span>
                    </div>
                    <p className="mt-1.5 text-[11px] leading-relaxed text-slate-300">{scope.allows}</p>
                    <p className="mt-1 text-[10.5px] leading-relaxed text-slate-500">限制：{scope.denies}</p>
                  </article>
                );
              })}
            </div>
            <p className="mt-2 text-[10.5px] leading-relaxed text-slate-500">
              演示默认只申请 <span className="font-mono text-slate-400">mcp:read</span>（最小权限）；
              委派动作由 AgentCard 能力白名单约束，
              <span className="font-mono text-slate-400"> a2a:invoke</span> 是解释性条目。
              <span className="font-mono text-slate-400"> mcp:write </span>
              需显式加入 <span className="font-mono text-slate-400">LOOP_OAUTH_SCOPES</span> 才会出现在同意页。
            </p>
          </div>

          <div>
            <div className="mb-2 text-[11px] uppercase tracking-[0.16em] text-slate-500">会话与撤销</div>
            <div className="glass-soft p-3">
              <p className="text-[11.5px] leading-relaxed text-slate-300">
                撤销会同时把令牌 <span className="font-mono text-slate-100">jti</span> 写入本地拒绝表，
                后续请求即使令牌尚未过期、签名仍然有效，也会被判为 <span className="font-mono">TOKEN_REVOKED</span>。
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                <button type="button" onClick={onRevoke} disabled={busy || !authenticated} className="btn-danger">
                  <ShieldOff className="h-3.5 w-3.5" />
                  撤销令牌
                </button>
                <button type="button" onClick={onRemovePeer} disabled={busy || !authenticated} className="btn-ghost">
                  <Unplug className="h-3.5 w-3.5" />
                  移除白名单对端
                </button>
                <button type="button" onClick={onLogout} disabled={busy} className="btn-ghost">
                  <LockKeyhole className="h-3.5 w-3.5" />
                  结束本地会话
                </button>
              </div>
              <p className="mt-3 rounded-lg border border-white/[0.06] bg-ink-950/40 px-2.5 py-2 text-[10.5px] leading-relaxed text-slate-500">
                移除对端后，隧道层 <span className="font-mono">--allow</span> 与 peer-proof 同时失效；
                即使仍然持有合法令牌，资源侧也会在双门的第一道门拒绝请求。
              </p>
            </div>

            <div className="mb-2 mt-4 text-[11px] uppercase tracking-[0.16em] text-slate-500">双校验四象限</div>
            <div className="overflow-hidden rounded-xl border border-white/[0.07]">
              <table className="w-full text-left text-[11px]">
                <thead className="bg-white/[0.04] text-slate-500">
                  <tr>
                    <th className="px-2.5 py-1.5 font-medium">用例</th>
                    <th className="px-1.5 py-1.5 text-center font-medium">token</th>
                    <th className="px-1.5 py-1.5 text-center font-medium">peer</th>
                    <th className="px-1.5 py-1.5 text-center font-medium">scope</th>
                    <th className="px-2.5 py-1.5 text-right font-medium">结果</th>
                  </tr>
                </thead>
                <tbody>
                  {QUADRANTS.map((row) => (
                    <tr key={row.title} className="border-t border-white/[0.06]">
                      <td className="px-2.5 py-2 text-slate-300">{row.title}</td>
                      <td className="px-1.5 py-2 text-center font-mono text-slate-400">{row.token}</td>
                      <td className="px-1.5 py-2 text-center font-mono text-slate-400">{row.peer}</td>
                      <td className="px-1.5 py-2 text-center font-mono text-slate-400">{row.scope}</td>
                      <td className="px-2.5 py-2 text-right">
                        <span
                          className={clsx(
                            "inline-flex items-center gap-1 rounded-full border px-1.5 py-px font-mono text-[9.5px]",
                            row.expected === "allow"
                              ? "border-state-ok/40 bg-state-ok/10 text-state-ok"
                              : "border-state-deny/40 bg-state-deny/10 text-state-deny"
                          )}
                        >
                          {row.expected === "allow" ? (
                            <CheckCircle2 className="h-2.5 w-2.5" />
                          ) : (
                            <XCircle className="h-2.5 w-2.5" />
                          )}
                          {row.reason}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </section>

      <EventLog events={events} expanded />
    </div>
  );
}
