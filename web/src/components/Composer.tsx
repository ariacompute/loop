import { useState } from "react";
import clsx from "clsx";
import { CornerDownLeft, Loader2, Play, Sparkles } from "lucide-react";

const PRESETS = [
  { label: "Collect resource metrics", intent: "Collect one internal resource metrics snapshot" },
  { label: "Read audit summary", intent: "Read the internal data snapshot and generate a summary" },
  { label: "Try writing a note (negative case)", intent: "Write a note as a demo" },
];

interface ComposerProps {
  onRun: (intent: string) => void;
  running: boolean;
  authenticated: boolean;
  error: string | null;
}

export function Composer({ onRun, running, authenticated, error }: ComposerProps) {
  const [intent, setIntent] = useState("Collect one internal resource metrics snapshot");

  const disabled = !authenticated || running || intent.trim().length === 0;

  const submit = () => {
    if (disabled) return;
    onRun(intent.trim());
  };

  return (
    <section className="glass p-3.5">
      <div className="flex items-center justify-between">
        <div className="panel-title">
          <Sparkles className="h-3.5 w-3.5 text-brand-violet" />
          Intent input
        </div>
        <span className="text-[10px] text-slate-400">
          {authenticated ? "Token and peer-proof are verified together inside the tunnel" : "Available after authorization"}
        </span>
      </div>

      {/* Use native form implicit submit instead of a keydown Enter listener: an Enter during IME
          composition is swallowed by the browser, so word selection is not mistaken for send */}
      <form
        className="mt-2.5 flex items-center gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        <div className="relative flex-1">
          <input
            className={clsx("field pr-12", !authenticated && "opacity-60")}
            value={intent}
            placeholder="e.g. collect one internal resource metrics snapshot"
            aria-label="Intent input"
            enterKeyHint="send"
            autoComplete="off"
            spellCheck={false}
            onChange={(event) => setIntent(event.target.value)}
            disabled={!authenticated || running}
          />
          <span className="pointer-events-none absolute right-3 top-1/2 hidden -translate-y-1/2 items-center gap-1 text-[10px] text-slate-400 sm:flex">
            <CornerDownLeft className="h-3 w-3" />
            Enter
          </span>
        </div>
        <button type="submit" disabled={disabled} className="btn-primary shrink-0">
          {running ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
          {running ? "Orchestrating" : "Start orchestration"}
        </button>
      </form>

      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        {PRESETS.map((preset) => (
          <button
            key={preset.label}
            type="button"
            className="chip transition hover:border-brand-cyan/40 hover:text-brand-cyan"
            onClick={() => setIntent(preset.intent)}
            disabled={!authenticated || running}
          >
            {preset.label}
          </button>
        ))}
      </div>

      {error ? (
        <p className="mt-2 rounded-lg border border-state-deny/30 bg-state-deny/10 px-2.5 py-1.5 text-[11px] text-state-deny">
          {error}
        </p>
      ) : null}
    </section>
  );
}
