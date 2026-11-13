import { useEffect, useRef, useState } from "react";
import clsx from "clsx";
import { AlertTriangle, CheckCircle2 } from "lucide-react";

export type ToastNotice = { tone: "ok" | "fail"; text: string } | null;

function supportsPopover(): boolean {
  return typeof HTMLElement !== "undefined" && "popover" in HTMLElement.prototype;
}

interface ToastProps {
  notice: ToastNotice;
}

/**
 * 通知属于浮层而不是对话框，因此用原生 popover 而不是 <dialog>：
 * 它进入 top layer、不改变页面焦点，也不需要 showModal() 的模态语义。
 * 浏览器不支持 popover 时属性被忽略，退化为固定定位卡片。
 */
export function Toast({ notice }: ToastProps) {
  const ref = useRef<HTMLDivElement>(null);
  const [native, setNative] = useState(supportsPopover);
  const [lastNotice, setLastNotice] = useState<ToastNotice>(notice);

  useEffect(() => {
    if (notice) setLastNotice(notice);
  }, [notice]);

  useEffect(() => {
    const element = ref.current;
    if (!element) return;

    if (!native) {
      // 回退分支：没有 popover 就没有「关闭后仍留在 DOM 播退场动画」这回事
      element.removeAttribute("popover");
      return;
    }

    // 用 setAttribute 而不是 IDL 属性，避免未来的 polyfill 被既有属性绕过
    element.setAttribute("popover", "manual");
    if (notice) {
      if (typeof element.showPopover === "function" && !element.matches(":popover-open")) {
        element.showPopover();
      }
    } else if (typeof element.hidePopover === "function" && element.matches(":popover-open")) {
      element.hidePopover();
    }
  }, [native, notice]);

  const content = notice ?? lastNotice;
  if (!content) return null;

  const visible = Boolean(notice);

  return (
    <div
      ref={ref}
      role="status"
      className={clsx(
        "toast-surface top-layer-surface flex max-w-[380px] items-start gap-2 rounded-xl border px-3.5 py-2.5 text-[11.5px] shadow-panel backdrop-blur-xl",
        content.tone === "ok"
          ? "border-state-ok/35 bg-state-ok/10 text-state-ok"
          : "border-state-deny/35 bg-state-deny/10 text-state-deny",
        !native && !visible && "hidden"
      )}
    >
      {content.tone === "ok" ? (
        <CheckCircle2 className="mt-px h-3.5 w-3.5 shrink-0" />
      ) : (
        <AlertTriangle className="mt-px h-3.5 w-3.5 shrink-0" />
      )}
      <span className="leading-relaxed">{content.text}</span>
    </div>
  );
}
