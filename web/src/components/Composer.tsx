import { useState } from "react";
import clsx from "clsx";
import { CornerDownLeft, Loader2, Play, Sparkles } from "lucide-react";

const PRESETS = [
  { label: "采集资源指标", intent: "采集一次内部资源指标快照" },
  { label: "读取审计摘要", intent: "读取内部数据快照并生成摘要" },
  { label: "尝试写备注（负例）", intent: "写一条备注作为演示" },
];

interface ComposerProps {
  onRun: (intent: string) => void;
  running: boolean;
  authenticated: boolean;
  error: string | null;
}

export function Composer({ onRun, running, authenticated, error }: ComposerProps) {
  const [intent, setIntent] = useState("采集一次内部资源指标快照");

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
          意图输入
        </div>
        <span className="text-[10px] text-slate-500">
          {authenticated ? "令牌与 peer-proof 将在隧道内一并校验" : "授权后可用"}
        </span>
      </div>

      {/* 用原生表单隐式提交代替 keydown 监听 Enter：输入法合成中的 Enter 被浏览器
          自动吞掉，不会把「选词」误当成「发送」 */}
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
            placeholder="例如：采集一次内部资源指标快照"
            aria-label="意图输入"
            enterKeyHint="send"
            autoComplete="off"
            spellCheck={false}
            onChange={(event) => setIntent(event.target.value)}
            disabled={!authenticated || running}
          />
          <span className="pointer-events-none absolute right-3 top-1/2 hidden -translate-y-1/2 items-center gap-1 text-[10px] text-slate-500 sm:flex">
            <CornerDownLeft className="h-3 w-3" />
            Enter
          </span>
        </div>
        <button type="submit" disabled={disabled} className="btn-primary shrink-0">
          {running ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
          {running ? "编排中" : "发起编排"}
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
