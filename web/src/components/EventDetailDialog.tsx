import { useEffect, useRef } from "react";
import { X } from "lucide-react";
import { AuditRecord } from "../api/client";

interface EventDetailDialogProps {
  record: AuditRecord | null;
  onClose: () => void;
}

function formatTime(ts: string): string {
  const date = new Date(ts);
  if (Number.isNaN(date.getTime())) return ts;
  return date.toLocaleString("zh-CN", { hour12: false });
}

/**
 * 原生模态：焦点限制、Esc、backdrop 与焦点回收都由浏览器提供，
 * 这里不写 role="dialog"、aria-modal、焦点陷阱或 inert 切换。
 */
export function EventDetailDialog({ record, onClose }: EventDetailDialogProps) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (record) {
      // closedby 支持有限（Safari 缺失），缺失时下面是渐进增强的回退
      dialog.setAttribute("closedby", "any");
      if (!dialog.open) dialog.showModal();
    } else if (dialog.open) {
      dialog.close();
    }
  }, [record]);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if ("closedBy" in HTMLDialogElement.prototype) return;

    // 遮罩关闭回退：用指针坐标判断，因为 dialog 自身也是其内边距与子元素间隙的事件目标
    const outside = (event: PointerEvent) => {
      const rect = dialog.getBoundingClientRect();
      return (
        event.clientX < rect.left ||
        event.clientX > rect.right ||
        event.clientY < rect.top ||
        event.clientY > rect.bottom
      );
    };
    let pressedOutside = false;
    const onPointerDown = (event: PointerEvent) => {
      pressedOutside = outside(event);
    };
    const onPointerUp = (event: PointerEvent) => {
      // 要求按下与松开都在遮罩之外，避免拖拽选择文本结束时误关
      if (pressedOutside && outside(event)) dialog.close();
    };
    dialog.addEventListener("pointerdown", onPointerDown);
    dialog.addEventListener("pointerup", onPointerUp);
    return () => {
      dialog.removeEventListener("pointerdown", onPointerDown);
      dialog.removeEventListener("pointerup", onPointerUp);
    };
  }, []);

  const entries = record?.detail ? Object.entries(record.detail) : [];

  return (
    <dialog
      ref={ref}
      className="audit-dialog top-layer-surface"
      aria-labelledby="event-detail-title"
      onClose={onClose}
    >
      {record ? (
        <div className="glass max-h-[calc(100dvh-4rem)] overflow-y-auto p-4">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <h2 id="event-detail-title" className="text-[14px] font-semibold text-slate-100">
                事件详情
              </h2>
              <p className="mt-0.5 truncate font-mono text-[10.5px] text-slate-500">
                seq #{record.seq} · {formatTime(record.ts)}
              </p>
            </div>
            <form method="dialog">
              <button type="submit" className="btn-ghost" aria-label="关闭事件详情">
                <X className="h-3.5 w-3.5" />
              </button>
            </form>
          </div>

          <dl className="mt-3 grid grid-cols-[92px_minmax(0,1fr)] gap-x-3 gap-y-2 text-[11.5px]">
            <dt className="text-slate-500">层</dt>
            <dd className="font-mono text-slate-200">{record.layer}</dd>
            <dt className="text-slate-500">判定</dt>
            <dd className="font-mono text-slate-200">{record.decision}</dd>
            <dt className="text-slate-500">原因码</dt>
            <dd className="font-mono text-slate-200">{record.reason_code}</dd>
            <dt className="text-slate-500">动作</dt>
            <dd className="break-words text-slate-200">{record.action}</dd>
            <dt className="text-slate-500">主体</dt>
            <dd className="break-all font-mono text-slate-300">{record.subject}</dd>
          </dl>

          <div className="mt-3 border-t border-white/[0.07] pt-3">
            <p className="text-[10px] uppercase tracking-[0.16em] text-slate-500">detail</p>
            {entries.length === 0 ? (
              <p className="mt-1.5 text-[11px] text-slate-500">该事件没有附加字段。</p>
            ) : (
              <dl className="mt-1.5 flex flex-col gap-1.5">
                {entries.map(([key, value]) => (
                  <div key={key} className="flex items-baseline gap-2 text-[11px]">
                    <dt className="shrink-0 font-mono text-slate-500">{key}</dt>
                    <dd className="break-all font-mono text-slate-300">{String(value)}</dd>
                  </div>
                ))}
              </dl>
            )}
          </div>
        </div>
      ) : null}
    </dialog>
  );
}
