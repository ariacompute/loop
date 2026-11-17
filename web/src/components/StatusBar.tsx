import clsx from "clsx";
import { RotateCcw, Waves, Wifi, WifiOff, Zap, ZapOff } from "lucide-react";
import { StatusPayload } from "../api/client";

interface StatusBarProps {
  status: StatusPayload | null;
  running: boolean;
  messageCount: number;
  reduceMotion: boolean;
  systemReduceMotion: boolean;
  onToggleMotion: () => void;
  onReset: () => void;
}

export function StatusBar({
  status,
  running,
  messageCount,
  reduceMotion,
  systemReduceMotion,
  onToggleMotion,
  onReset,
}: StatusBarProps) {
  const network = status?.network;
  const relayed = network?.e2e_encrypted === false;

  return (
    <footer className="fixed inset-x-0 bottom-0 z-30 border-t border-white/[0.07] bg-ink-950/80 backdrop-blur-2xl">
      <div className="mx-auto flex h-9 max-w-[1680px] items-center gap-3 px-4 text-[10.5px] text-slate-400">
        <span className="flex items-center gap-1.5">
          {running ? (
            <Wifi className="h-3 w-3 text-state-ok" />
          ) : (
            <WifiOff className="h-3 w-3 text-slate-400" />
          )}
          AG-UI {running ? "connected" : "idle"}
        </span>
        <span className="flex items-center gap-1.5">
          <Waves className={clsx("h-3 w-3", relayed ? "text-state-warn" : "text-brand-cyan")} />
          {relayed ? "Relay loopback (degraded)" : "Direct tunnel"}
        </span>
        <span className="font-mono">{messageCount} msg</span>
        <span className="ml-auto hidden font-mono sm:inline">{network?.local_endpoint ?? "—"}</span>
        <button
          type="button"
          onClick={onToggleMotion}
          disabled={systemReduceMotion}
          title={systemReduceMotion ? "System reduced-motion is on; following the system here" : undefined}
          className="flex items-center gap-1 rounded px-1.5 py-0.5 transition hover:bg-white/[0.06] hover:text-slate-300 disabled:cursor-not-allowed disabled:opacity-60 disabled:hover:bg-transparent"
        >
          {reduceMotion ? <ZapOff className="h-3 w-3" /> : <Zap className="h-3 w-3" />}
          {systemReduceMotion ? "Following system motion" : reduceMotion ? "Reduced motion" : "Motion on"}
        </button>
        <button
          type="button"
          onClick={onReset}
          className="flex items-center gap-1 rounded px-1.5 py-0.5 transition hover:bg-white/[0.06] hover:text-slate-300"
        >
          <RotateCcw className="h-3 w-3" />
          Reset scenario
        </button>
      </div>
    </footer>
  );
}
