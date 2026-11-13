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
          Authorization &amp; identity
        </div>

        {authenticated ? (
          <>
            <div className="flex items-center justify-between rounded-xl border border-white/[0.07] bg-ink-950/50 px-3 py-2.5">
              <div className="min-w-0">
                <div className="text-[10px] uppercase tracking-[0.18em] text-slate-400">subject</div>
                <div className="truncate font-mono text-[12px] text-slate-200">{auth?.subject}</div>
              </div>
              <span className="chip border-state-ok/40 bg-state-ok/10 text-state-ok">
                <ShieldCheck className="h-3 w-3" />
                Authorized
              </span>
            </div>

            <div className="mt-3 rounded-xl border border-white/[0.07] bg-white/[0.02] p-3">
              <div className="flex items-center justify-between text-[11px]">
                <span className="flex items-center gap-1.5 text-slate-400">
                  <Timer className="h-3 w-3" />
                  Token time remaining
                </span>
                <span className="font-mono text-[12px] text-slate-100">{countdown.label}</span>
              </div>
              <div
                role="progressbar"
                aria-label="Token time remaining"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.round(countdown.ratio * 100)}
                className="mt-2 h-1 overflow-hidden rounded-full bg-white/[0.06]"
              >
                {/* Updated every second: transform only uses the compositor layer, avoiding a width animation that triggers full reflow */}
                <div
                  className={clsx(
                    "h-full w-full origin-left rounded-full transition-transform duration-1000 ease-linear",
                    countdown.seconds < 60 ? "bg-state-deny" : "bg-gradient-to-r from-brand-cyan to-brand-indigo"
                  )}
                  style={{ transform: `scaleX(${Math.max(0.04, countdown.ratio)})` }}
                />
              </div>
              <div className="mt-2 truncate font-mono text-[10px] text-slate-400" title="Credentials appear on the front end only as hash prefixes">
                token: {auth?.token ?? "sha256:—"}
              </div>
            </div>

            <div className="mt-3">
              <div className="mb-1.5 flex items-center gap-1.5 text-[11px] text-slate-400">
                <KeyRound className="h-3 w-3" />
                Granted scopes
              </div>
              <div className="flex flex-wrap gap-1.5">
                {scopes.length === 0 ? (
                  <span className="text-[11px] text-slate-400">No scope granted</span>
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
              Revoke all authorization now
            </button>
          </>
        ) : (
          <div className="rounded-xl border border-dashed border-white/12 bg-white/[0.02] p-4 text-center">
            <Lock className="mx-auto h-5 w-5 text-slate-400" />
            <p className="mt-2 text-[12px] text-slate-300">This session has no usable token</p>
            <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
              The resource side requires both a tunnel identity and an authorized scope; unauthenticated requests are rejected outright by the two gates.
            </p>
            <a href="/login" className="btn-primary mt-3 w-full">
              Start OAuth authorization
            </a>
          </div>
        )}
      </section>

      <section className="glass p-4">
        <div className="panel-title mb-3">
          <Link2 className="h-3.5 w-3.5 text-brand-violet" />
          Private tunnel
        </div>
        <dl className="flex flex-col gap-2 text-[11px]">
          <div className="flex items-center justify-between">
            <dt className="text-slate-400">Mode</dt>
            <dd className="font-mono text-slate-200">{network?.mode ?? "—"}</dd>
          </div>
          <div className="flex items-center justify-between">
            <dt className="text-slate-400">Local endpoint</dt>
            <dd className="truncate font-mono text-slate-200" title={network?.local_endpoint}>
              {network?.local_endpoint ?? "—"}
            </dd>
          </div>
          <div className="flex items-center justify-between">
            <dt className="text-slate-400">Allow-listed peers</dt>
            <dd className="font-mono text-slate-200">{network?.allowed_peers ?? 0}</dd>
          </div>
          <div className="flex items-center justify-between">
            <dt className="text-slate-400">End-to-end encryption</dt>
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
            <dt className="text-slate-400">Peer fingerprint</dt>
            <dd className="truncate font-mono text-slate-400">{network?.peer ?? "—"}</dd>
          </div>
        </dl>
        <button type="button" onClick={onRemovePeer} disabled={busy} className="btn-ghost mt-3 w-full">
          <Unplug className="h-3.5 w-3.5" />
          Remove allow-listed peer
        </button>
      </section>
    </div>
  );
}
