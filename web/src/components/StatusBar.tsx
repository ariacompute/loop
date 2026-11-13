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
      <div className="mx-auto flex h-9 max-w-[1680px] items-center gap-3 px-4 text-[10.5px] text-slate-500">
        <span className="flex items-center gap-1.5">
          {running ? (
            <Wifi className="h-3 w-3 text-state-ok" />
          ) : (
            <WifiOff className="h-3 w-3 text-slate-500" />
          )}
          SSE {running ? "connected" : "idle"}
        </span>
        <span className="flex items-center gap-1.5">
          <Waves className={clsx("h-3 w-3", relayed ? "text-state-warn" : "text-brand-cyan")} />
          {relayed ? "中继回环（已降级）" : "隧道直连"}
        </span>
        <span className="font-mono">{messageCount} msg</span>
        <span className="ml-auto hidden font-mono sm:inline">{network?.local_endpoint ?? "—"}</span>
        <button
          type="button"
          onClick={onToggleMotion}
          disabled={systemReduceMotion}
          title={systemReduceMotion ? "系统已开启「减少动效」，此处跟随系统" : undefined}
          className="flex items-center gap-1 rounded px-1.5 py-0.5 transition hover:bg-white/[0.06] hover:text-slate-300 disabled:cursor-not-allowed disabled:opacity-60 disabled:hover:bg-transparent"
        >
          {reduceMotion ? <ZapOff className="h-3 w-3" /> : <Zap className="h-3 w-3" />}
          {systemReduceMotion ? "跟随系统动效" : reduceMotion ? "已减少动效" : "动效开启"}
        </button>
        <button
          type="button"
          onClick={onReset}
          className="flex items-center gap-1 rounded px-1.5 py-0.5 transition hover:bg-white/[0.06] hover:text-slate-300"
        >
          <RotateCcw className="h-3 w-3" />
          重置场景
        </button>
      </div>
    </footer>
  );
}
