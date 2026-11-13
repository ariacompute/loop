import clsx from "clsx";
import { Layers, ShieldCheck } from "lucide-react";
import { A2UIComponent } from "../a2ui/transport";
import { A2UIRenderer, ActionHandler } from "../a2ui/renderer";

interface CanvasProps {
  components: A2UIComponent[];
  messageCount: number;
  running: boolean;
  onAction: ActionHandler;
}

export function Canvas({ components, messageCount, running, onAction }: CanvasProps) {
  return (
    <section className="glass grid-bg flex min-h-[420px] flex-col p-4">
      <div className="flex items-center justify-between">
        <div className="panel-title">
          <Layers className="h-3.5 w-3.5 text-brand-cyan" />
          A2UI render canvas
        </div>
        <div className="flex items-center gap-1.5">
          <span className="chip font-mono">
            <ShieldCheck className="h-3 w-3 text-state-ok" />
            data-only
          </span>
          <span className="chip font-mono">{messageCount} msg</span>
          {running ? (
            <span className="flex items-center gap-1.5 rounded-full border border-brand-cyan/40 bg-brand-cyan/10 px-2 py-0.5 text-[10px] text-brand-cyan">
              <span className="h-1.5 w-1.5 animate-pulseDot rounded-full bg-brand-cyan" />
              streaming
            </span>
          ) : null}
        </div>
      </div>

      <div
        className={clsx(
          "mt-3 flex-1 overflow-y-auto rounded-xl border border-white/[0.06] bg-ink-950/30 p-3",
          running && "ring-1 ring-brand-cyan/20"
        )}
      >
        <A2UIRenderer components={components} onAction={onAction} />
      </div>

      <p className="mt-2.5 text-[10.5px] leading-relaxed text-slate-500">
        The host only recognizes allow-listed components (Card / Text / Button / Input / List); messages are
        strictly validated with
        <span className="font-mono text-slate-400"> extra=forbid </span>
        and then patched by id — there is no template-evaluation or script-injection path.
      </p>
    </section>
  );
}
