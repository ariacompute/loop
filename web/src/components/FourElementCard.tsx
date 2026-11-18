import type { AnswerEnvelope } from "../agui/events";

/** Four-element display: conclusion / reasoning / evidence / confidence.
 *  Strings render as text nodes only — no HTML injection, no eval. */
export function FourElementCard({ answer }: { answer: AnswerEnvelope }) {
  const low = answer.confidence < 0.6;
  return (
    <section className="glass rounded-xl p-4 space-y-3" aria-label="四要素研判结果">
      <header className="flex items-center gap-2 flex-wrap">
        <span className="chip">四要素</span>
        {answer.generated ? <span className="chip">AI 生成</span> : <span className="chip">人工</span>}
        {answer.degraded ? <span className="chip chip-warn">降级产出 · 禁止定稿</span> : null}
        {low ? <span className="chip chip-warn">低置信度 · 需人工闸口</span> : null}
        <span className="text-[11px] text-slate-400 ml-auto">{answer.answer_id}</span>
      </header>

      <div>
        <h3 className="text-[11px] uppercase tracking-wider text-slate-400">结论</h3>
        <p className="text-sm text-slate-100">{answer.conclusion.text}</p>
        <p className="text-[11px] text-slate-400">
          {answer.conclusion.severity} · {answer.conclusion.category}
        </p>
      </div>

      <div>
        <h3 className="text-[11px] uppercase tracking-wider text-slate-400">推理链</h3>
        <ol className="space-y-1">
          {answer.reasoning_chain.map((step) => (
            <li key={step.step} className="text-xs text-slate-200">
              <span className="text-brand-cyan mr-2">{step.step}.</span>
              {step.claim}
              {step.source ? <span className="text-slate-500 ml-2">[{step.source}]</span> : null}
            </li>
          ))}
        </ol>
      </div>

      <div>
        <h3 className="text-[11px] uppercase tracking-wider text-slate-400">证据</h3>
        <ul className="space-y-1">
          {answer.evidence.map((item, index) => (
            <li key={`${item.ref}-${index}`} className="text-xs text-slate-300">
              <code className="text-[11px]">{item.ref}</code>
              {item.snippet ? <span className="ml-2 text-slate-400">{item.snippet}</span> : null}
            </li>
          ))}
        </ul>
      </div>

      <footer>
        <div className="flex items-center justify-between text-[11px] text-slate-400">
          <span>置信度</span>
          <span>{(answer.confidence * 100).toFixed(0)}%</span>
        </div>
        <div className="h-1.5 rounded bg-slate-700/50 overflow-hidden mt-1" aria-hidden="true">
          <div
            className={low ? "h-full bg-amber-400" : "h-full bg-brand-cyan"}
            style={{ width: `${Math.max(0, Math.min(1, answer.confidence)) * 100}%` }}
          />
        </div>
      </footer>
    </section>
  );
}
