import clsx from "clsx";
import { Activity, KeyRound, LogOut, Radio, ShieldOff, Workflow } from "lucide-react";
import { StatusPayload } from "../api/client";
import { StatusBadge, BadgeTone } from "./StatusBadge";

export type ConsoleTab = "console" | "audit";

interface TopBarProps {
  status: StatusPayload | null;
  tab: ConsoleTab;
  onTab: (tab: ConsoleTab) => void;
  onRevoke: () => void;
  onLogout: () => void;
  busy: boolean;
}

function tone(ok: boolean | undefined): BadgeTone {
  if (ok === undefined) return "idle";
  return ok ? "ok" : "deny";
}

export function TopBar({ status, tab, onTab, onRevoke, onLogout, busy }: TopBarProps) {
  const auth = status?.auth;
  const layers = status?.layers ?? {};
  const networkOk = Boolean(layers.network?.ok) && Boolean(status?.network?.ready);
  const orchestrationOk = Boolean(layers.orchestration?.ok);
  const a2uiOk = Boolean(layers.a2ui?.ok);
  const authenticated = Boolean(auth?.authenticated) && !auth?.revoked;

  return (
    <header className="fixed inset-x-0 top-0 z-40 border-b border-white/[0.07] bg-ink-900/70 backdrop-blur-2xl">
      <div className="mx-auto flex h-14 max-w-[1680px] items-center gap-4 px-4">
        <div className="flex items-center gap-2.5">
          <svg
            className="block h-8 w-8 shrink-0"
            viewBox="1 1 62 62"
            role="img"
            aria-label="Aria Compute"
          >
            <rect x="1" y="1" width="62" height="62" rx="18" fill="#f5f5f5" />
            <g fill="none" stroke="#0d0d0d" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 53 23 11" strokeWidth="8" />
              <circle cx="41" cy="37" r="11" strokeWidth="6" />
              <path d="M51 54V27" strokeWidth="6" />
            </g>
          </svg>
          <div className="leading-tight">
            <div className="text-[13px] font-semibold tracking-wide text-slate-100">LOOP</div>
            <div className="text-[10px] uppercase tracking-[0.22em] text-slate-400">secure agent loop</div>
          </div>
        </div>

        <nav className="ml-2 flex items-center gap-1 rounded-xl border border-white/[0.07] bg-white/[0.03] p-0.5">
          <button
            type="button"
            onClick={() => onTab("console")}
            aria-current={tab === "console" ? "page" : undefined}
            className={clsx(
              "flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[12px] transition",
              tab === "console"
                ? "bg-white/10 text-slate-100 shadow-sm"
                : "text-slate-400 hover:text-slate-200"
            )}
          >
            <Workflow className="h-3.5 w-3.5" />
            Link console
          </button>
          <button
            type="button"
            onClick={() => onTab("audit")}
            aria-current={tab === "audit" ? "page" : undefined}
            className={clsx(
              "flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[12px] transition",
              tab === "audit"
                ? "bg-white/10 text-slate-100 shadow-sm"
                : "text-slate-400 hover:text-slate-200"
            )}
          >
            <KeyRound className="h-3.5 w-3.5" />
            Auth &amp; audit
          </button>
        </nav>

        <div className="ml-auto hidden items-center gap-1.5 lg:flex">
          <StatusBadge label="auth" value={auth?.mode ?? "unknown"} tone={tone(authenticated)} pulse={authenticated} />
          <StatusBadge label="tunnel" value={networkOk ? "up" : "down"} tone={tone(networkOk)} pulse={networkOk} />
          <StatusBadge
            label="orchestra"
            value={orchestrationOk ? "ready" : "down"}
            tone={tone(orchestrationOk)}
          />
          <StatusBadge label="a2ui" value={a2uiOk ? "strict" : "down"} tone={tone(a2uiOk)} />
        </div>

        <div className="ml-auto flex items-center gap-2 lg:ml-3">
          <span className="hidden items-center gap-1.5 rounded-full border border-state-warn/30 bg-state-warn/10 px-2.5 py-1 text-[10px] uppercase tracking-[0.16em] text-state-warn sm:flex">
            <Activity className="h-3 w-3" />
            PoC, not for production
          </span>
          {authenticated ? (
            <>
              <button type="button" onClick={onRevoke} disabled={busy} className="btn-danger">
                <ShieldOff className="h-3.5 w-3.5" />
                Revoke authorization
              </button>
              <button type="button" onClick={onLogout} disabled={busy} className="btn-ghost" title="End local session">
                <LogOut className="h-3.5 w-3.5" />
              </button>
            </>
          ) : (
            <a href="/login" className="btn-primary">
              <Radio className="h-3.5 w-3.5" />
              Start authorization
            </a>
          )}
        </div>
      </div>
    </header>
  );
}
