import { useEffect, useMemo, useState } from "react";
import clsx from "clsx";
import { Fingerprint, KeyRound, Link2, Lock, ShieldCheck, ShieldOff, Timer, Unplug } from "lucide-react";
import { StatusPayload } from "../api/client";
import { describeScope } from "../lib/scopes";

interface AuthPanelProps {
  status: StatusPayload | null;
  onRevoke: () => void;
  onRemovePeer: () => void;
  busy: boolean;
}

const CHIP_TONE: Record<string, string> = {
  "mcp:read": "border-state-ok/40 bg-state-ok/10 text-state-ok",
  "a2a:invoke": "border-brand-cyan/40 bg-brand-cyan/10 text-brand-cyan",
  "mcp:write": "border-state-warn/40 bg-state-warn/10 text-state-warn",
};

function useCountdown(expiresAt: number | null | undefined) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => window.clearInterval(timer);
  }, []);
  if (!expiresAt) {
    return { seconds: 0, label: "--:--", ratio: 0 };
  }
  const seconds = Math.max(0, Math.floor(expiresAt - now));
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  return {
    seconds,
    label: `${String(minutes).padStart(2, "0")}:${String(rest).padStart(2, "0")}`,
    ratio: Math.min(1, Math.max(0, seconds / 900)),
  };
}

export function AuthPanel({ status, onRevoke, onRemovePeer, busy }: AuthPanelProps) {
  const auth = status?.auth;
  const network = status?.network;
  const authenticated = Boolean(auth?.authenticated) && !auth?.revoked;
  const countdown = useCountdown(auth?.expires_at);

  const scopes = useMemo(() => auth?.scopes ?? [], [auth?.scopes]);

  return (
    <div className="flex flex-col gap-3">
      <section className="glass p-4">
        <div className="panel-title mb-3">
          <Fingerprint className="h-3.5 w-3.5 text-brand-cyan" />
          授权与身份
        </div>

        {authenticated ? (
          <>
            <div className="flex items-center justify-between rounded-xl border border-white/[0.07] bg-ink-950/50 px-3 py-2.5">
              <div className="min-w-0">
                <div className="text-[10px] uppercase tracking-[0.18em] text-slate-500">subject</div>
                <div className="truncate font-mono text-[12px] text-slate-200">{auth?.subject}</div>
              </div>
              <span className="chip border-state-ok/40 bg-state-ok/10 text-state-ok">
                <ShieldCheck className="h-3 w-3" />
                已授权
              </span>
            </div>

            <div className="mt-3 rounded-xl border border-white/[0.07] bg-white/[0.02] p-3">
              <div className="flex items-center justify-between text-[11px]">
                <span className="flex items-center gap-1.5 text-slate-400">
                  <Timer className="h-3 w-3" />
                  令牌剩余有效期
                </span>
                <span className="font-mono text-[12px] text-slate-100">{countdown.label}</span>
              </div>
              <div
                role="progressbar"
                aria-label="令牌剩余有效期"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.round(countdown.ratio * 100)}
                className="mt-2 h-1 overflow-hidden rounded-full bg-white/[0.06]"
              >
                {/* 每秒更新：transform 只走合成层，避免 width 动画触发整块重排 */}
                <div
                  className={clsx(
                    "h-full w-full origin-left rounded-full transition-transform duration-1000 ease-linear",
                    countdown.seconds < 60 ? "bg-state-deny" : "bg-gradient-to-r from-brand-cyan to-brand-indigo"
                  )}
                  style={{ transform: `scaleX(${Math.max(0.04, countdown.ratio)})` }}
                />
              </div>
              <div className="mt-2 truncate font-mono text-[10px] text-slate-500" title="凭据仅以哈希前缀出现在前端">
                token: {auth?.token ?? "sha256:—"}
              </div>
            </div>

            <div className="mt-3">
              <div className="mb-1.5 flex items-center gap-1.5 text-[11px] text-slate-400">
                <KeyRound className="h-3 w-3" />
                同意的权限范围
              </div>
              <div className="flex flex-wrap gap-1.5">
                {scopes.length === 0 ? (
                  <span className="text-[11px] text-slate-500">未授予任何 scope</span>
                ) : (
                  scopes.map((scope) => (
                    <span
                      key={scope}
                      title={describeScope(scope)}
                      className={clsx(
                        "rounded-full border px-2 py-0.5 font-mono text-[10px]",
                        CHIP_TONE[scope] ?? "border-white/10 bg-white/[0.04] text-slate-300"
                      )}
                    >
                      {scope}
                    </span>
                  ))
                )}
              </div>
            </div>

            <button type="button" onClick={onRevoke} disabled={busy} className="btn-danger mt-3 w-full">
              <ShieldOff className="h-3.5 w-3.5" />
              立即撤销全部授权
            </button>
          </>
        ) : (
          <div className="rounded-xl border border-dashed border-white/12 bg-white/[0.02] p-4 text-center">
            <Lock className="mx-auto h-5 w-5 text-slate-500" />
            <p className="mt-2 text-[12px] text-slate-300">当前会话没有可用令牌</p>
            <p className="mt-1 text-[11px] leading-relaxed text-slate-500">
              资源侧要求「隧道身份 + 授权范围」同时成立，未授权时请求会被双门直接拒绝。
            </p>
            <a href="/login" className="btn-primary mt-3 w-full">
              发起 OAuth 授权
            </a>
          </div>
        )}
      </section>

      <section className="glass p-4">
        <div className="panel-title mb-3">
          <Link2 className="h-3.5 w-3.5 text-brand-violet" />
          私有隧道
        </div>
        <dl className="flex flex-col gap-2 text-[11px]">
          <div className="flex items-center justify-between">
            <dt className="text-slate-500">模式</dt>
            <dd className="font-mono text-slate-200">{network?.mode ?? "—"}</dd>
          </div>
          <div className="flex items-center justify-between">
            <dt className="text-slate-500">本地端点</dt>
            <dd className="truncate font-mono text-slate-200" title={network?.local_endpoint}>
              {network?.local_endpoint ?? "—"}
            </dd>
          </div>
          <div className="flex items-center justify-between">
            <dt className="text-slate-500">白名单对端</dt>
            <dd className="font-mono text-slate-200">{network?.allowed_peers ?? 0}</dd>
          </div>
          <div className="flex items-center justify-between">
            <dt className="text-slate-500">端到端加密</dt>
            <dd>
              <span
                className={clsx(
                  "rounded-full border px-2 py-0.5 font-mono text-[10px]",
                  network?.e2e_encrypted
                    ? "border-state-ok/40 bg-state-ok/10 text-state-ok"
                    : "border-state-warn/40 bg-state-warn/10 text-state-warn"
                )}
              >
                {network?.e2e_encrypted ? "wireguard" : "loopback-degraded"}
              </span>
            </dd>
          </div>
          <div className="flex items-center justify-between">
            <dt className="text-slate-500">对端指纹</dt>
            <dd className="truncate font-mono text-slate-400">{network?.peer ?? "—"}</dd>
          </div>
        </dl>
        <button type="button" onClick={onRemovePeer} disabled={busy} className="btn-ghost mt-3 w-full">
          <Unplug className="h-3.5 w-3.5" />
          移除白名单对端
        </button>
      </section>
    </div>
  );
}
