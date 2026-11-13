import { useState } from "react";
import clsx from "clsx";
import { ScrollText } from "lucide-react";
import { AuditRecord } from "../api/client";
import { EventDetailDialog } from "./EventDetailDialog";

const LAYER_CLASS: Record<string, string> = {
  auth: "border-brand-indigo/40 bg-brand-indigo/10 text-brand-indigo",
  network: "border-brand-violet/40 bg-brand-violet/10 text-brand-violet",
  a2a: "border-brand-cyan/40 bg-brand-cyan/10 text-brand-cyan",
  a2ui: "border-state-info/40 bg-state-info/10 text-state-info",
  mcp: "border-state-warn/40 bg-state-warn/10 text-state-warn",
};

const DECISION_CLASS: Record<string, string> = {
  allow: "text-state-ok",
  deny: "text-state-deny",
};

function shortTime(ts: string): string {
  const date = new Date(ts);
  if (Number.isNaN(date.getTime())) {
    return "--:--:--";
  }
  return date.toLocaleTimeString("en-GB", { hour12: false });
}

interface EventLogProps {
  events: AuditRecord[];
  expanded?: boolean;
}

export function EventLog({ events, expanded = false }: EventLogProps) {
  const [selected, setSelected] = useState<AuditRecord | null>(null);

  return (
    <section className="glass flex min-h-0 flex-col p-4">
      <div className="flex items-center justify-between">
        <div className="panel-title">
          <ScrollText className="h-3.5 w-3.5 text-brand-cyan" />
          Events &amp; verification log
        </div>
        <span className="font-mono text-[10px] text-slate-400">{events.length} entries</span>
      </div>

      <div
        className={clsx(
          "mt-3 flex flex-col gap-1.5 overflow-y-auto pr-1",
          expanded ? "max-h-[560px]" : "max-h-[300px]"
        )}
      >
        {events.length === 0 ? (
          <p className="rounded-lg border border-dashed border-white/10 px-3 py-6 text-center text-[11px] text-slate-400">
            No events yet. After an authorization or orchestration, redacted audit records appear here.
          </p>
        ) : (
          events.map((event, index) => (
            <article
              key={`${event.seq}-${event.action}`}
              // The first 6 visible rows are not deferred; later rows are laid out/painted only when scrolled near
              className={clsx(
                "animate-fadeUp rounded-lg border border-white/[0.06] bg-ink-950/40 px-2.5 py-2",
                index >= 6 && "log-row"
              )}
            >
              <div className="flex items-center gap-1.5">
                <span className="font-mono text-[10px] text-slate-400">{shortTime(event.ts)}</span>
                <span
                  className={clsx(
                    "rounded border px-1.5 py-px font-mono text-[9.5px] uppercase",
                    LAYER_CLASS[event.layer] ?? "border-white/10 bg-white/[0.04] text-slate-400"
                  )}
                >
                  {event.layer}
                </span>
                <span className={clsx("text-[10px] font-medium", DECISION_CLASS[event.decision] ?? "text-slate-400")}>
                  {event.decision}
                </span>
                <span className="ml-auto truncate font-mono text-[9.5px] text-slate-400">
                  {event.reason_code}
                </span>
                <button
                  type="button"
                  onClick={() => setSelected(event)}
                  aria-label={`View details for event ${event.seq}`}
                  className="shrink-0 rounded px-1 text-[10px] text-slate-400 transition hover:bg-white/[0.08] hover:text-brand-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cyan/60"
                >
                  Details
                </button>
              </div>
              <div className="mt-1 flex items-baseline gap-1.5">
                <span className="text-[11.5px] text-slate-200">{event.action}</span>
                <span className="truncate font-mono text-[10px] text-slate-400" title={event.subject}>
                  {event.subject}
                </span>
              </div>
              {event.detail && Object.keys(event.detail).length > 0 ? (
                <div className="mt-1 truncate font-mono text-[9.5px] text-slate-600">
                  {Object.entries(event.detail)
                    .map(([key, value]) => `${key}=${String(value)}`)
                    .join(" · ")}
                </div>
              ) : null}
            </article>
          ))
        )}
      </div>

      <EventDetailDialog record={selected} onClose={() => setSelected(null)} />
    </section>
  );
}
