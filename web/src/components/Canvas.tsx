import clsx from "clsx";
import { Maximize2, MousePointerClick } from "lucide-react";
import { A2UISurface } from "../a2ui/A2UISurface";
import type { SurfaceView } from "../a2ui/useStream";

interface CanvasProps {
  surfaces: Map<string, SurfaceView>;
  messageCount: number;
  running: boolean;
  onAction: (
    action: string,
    value?: string,
    context?: Record<string, unknown>,
    surfaceId?: string,
  ) => void;
  onDataChange: (surfaceId: string, path: string, value: unknown) => void;
}

function EmptyCanvas({ running }: { running: boolean }) {
  return (
    <div className="flex h-full min-h-[420px] items-center justify-center bg-[radial-gradient(circle_at_center,rgba(34,211,238,0.05),transparent_60%)]">
      <div className="max-w-sm px-6 text-center">
        <Maximize2 className="mx-auto h-7 w-7 text-slate-500" />
        <p className="mt-3 text-[13px] font-medium text-slate-300">
          {running ? "A2UI 1.0 surface is being assembled…" : "A2UI surface stands by"}
        </p>
        <p className="mt-1.5 text-[11px] leading-relaxed text-slate-400">
          Results appear as native components rendered by the official A2UI React core and
          basic catalog. Expressions are evaluated by the official web-core.
        </p>
      </div>
    </div>
  );
}

export function Canvas({ surfaces, messageCount, running }: CanvasProps) {
  const entries = Array.from(surfaces.entries());
  return (
    <section className="glass relative min-h-[540px] overflow-hidden">
      <header className="flex items-center justify-between border-b border-white/[0.06] px-4 py-2.5">
        <div className="panel-title">
          <MousePointerClick className="h-3.5 w-3.5 text-brand-violet" />
          A2UI canvas
          <span className="ml-1.5 font-mono text-[9.5px] text-slate-400">official v1.0</span>
        </div>
        <div className="flex items-center gap-2 font-mono text-[10px] text-slate-400">
          <span>{entries.length} surface{entries.length === 1 ? "" : "s"}</span>
          <span className="text-slate-600">/</span>
          <span>{messageCount} messages</span>
        </div>
      </header>

      {entries.length === 0 ? (
        <EmptyCanvas running={running} />
      ) : (
        <div className="grid gap-3 p-4 xl:grid-cols-2">
          {entries.map(([surfaceId, surface]) => (
            <article key={surfaceId} className="min-w-0 rounded-xl border border-white/[0.07] bg-ink-950/50 p-3">
              <div className="mb-2 flex items-center justify-between font-mono text-[9.5px] text-slate-400">
                <span>surface:{surfaceId}</span>
                <span>{surface.componentsModel.getAll().size} components</span>
              </div>
              <div
                className={clsx(
                  "a2ui-surface",
                  "min-h-[180px] [&_button]:cursor-pointer [&_input]:min-h-[36px]"
                )}
              >
                <A2UISurface surface={surface} />
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
