import { useEffect, useId, useRef } from "react";
import type { GateDecision } from "../agui/events";

interface Props {
  gate: GateDecision | null;
  onApprove: (approved: boolean) => void;
}

/** Human gate confirmation using the native modal <dialog>.
 *  Per guidance: no role="dialog" / aria-modal / focus trap / Esc handler —
 *  the browser provides them. Only the mandatory backdrop scroll rules are CSS. */
export function GateApproval({ gate, onApprove }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = dialogRef.current;
    if (gate && !gate.passed && dialog && !dialog.open) {
      dialog.showModal();
    }
  }, [gate]);

  const labels: Record<string, string> = {
    before_dispatch: "派单前确认",
    before_report: "报告前确认",
    before_ingest: "入库前确认",
  };

  return (
    <dialog
      ref={dialogRef}
      id="gate-approval"
      aria-labelledby={titleId}
      onClose={() => {
        const dialog = dialogRef.current;
        const choice = dialog?.returnValue ?? "";
        if (dialog) dialog.returnValue = "";
        onApprove(choice === "approve");
      }}
    >
      <div className="glass rounded-xl p-5 max-w-md">
        <h2 id={titleId} className="text-base font-semibold text-slate-100">
          {gate ? labels[gate.gate] ?? gate.gate : "人工确认"}
        </h2>
        <p className="text-xs text-slate-400 mt-2">
          此闸口由平台强制，低置信度或降级产出不可跳过。请人工确认后继续。
        </p>
        <form method="dialog" className="flex gap-2 justify-end mt-4">
          <button value="cancel" className="btn-ghost" autoFocus>
            拒绝
          </button>
          <button value="approve" className="btn-primary">
            确认通过
          </button>
        </form>
      </div>
    </dialog>
  );
}
