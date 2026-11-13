import clsx from "clsx";

export type BadgeTone = "ok" | "warn" | "deny" | "idle" | "info";

const TONE_DOT: Record<BadgeTone, string> = {
  ok: "bg-state-ok",
  warn: "bg-state-warn",
  deny: "bg-state-deny",
  idle: "bg-slate-500",
  info: "bg-brand-cyan",
};

const TONE_TEXT: Record<BadgeTone, string> = {
  ok: "text-state-ok",
  warn: "text-state-warn",
  deny: "text-state-deny",
  idle: "text-slate-400",
  info: "text-brand-cyan",
};

interface StatusBadgeProps {
  label: string;
  value?: string;
  tone?: BadgeTone;
  pulse?: boolean;
  title?: string;
}

export function StatusBadge({ label, value, tone = "idle", pulse = false, title }: StatusBadgeProps) {
  return (
    <div
      title={title}
      className="flex items-center gap-2 rounded-full border border-white/10 bg-white/[0.04] px-2.5 py-1"
    >
      <span
        className={clsx(
          "h-1.5 w-1.5 rounded-full",
          TONE_DOT[tone],
          pulse && "animate-pulseDot"
        )}
      />
      <span className="text-[11px] uppercase tracking-[0.14em] text-slate-400">{label}</span>
      <span className={clsx("text-[11px] font-medium", TONE_TEXT[tone])}>{value}</span>
    </div>
  );
}

interface LayerLightProps {
  name: string;
  ok: boolean;
  detail?: string;
}

export function LayerLight({ name, ok, detail }: LayerLightProps) {
  return (
    <div className="flex flex-col gap-1 rounded-lg border border-white/[0.07] bg-white/[0.03] px-3 py-2">
      <div className="flex items-center gap-2">
        <span
          className={clsx(
            "h-1.5 w-1.5 rounded-full",
            ok ? "bg-state-ok animate-pulseDot" : "bg-state-deny"
          )}
        />
        <span className="text-[11px] text-slate-300">{name}</span>
      </div>
      <span className="truncate font-mono text-[10px] text-slate-400">{detail ?? (ok ? "ready" : "down")}</span>
    </div>
  );
}
