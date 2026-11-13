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
 * A notification is an overlay, not a dialog, so we use the native popover rather than <dialog>:
 * it enters the top layer, does not change page focus, and needs none of showModal()'s modal semantics.
 * When the browser lacks popover support the attribute is ignored and it degrades to a fixed-position card.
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
      // Fallback branch: without popover there is no "stay in DOM to play the exit animation after close"
      element.removeAttribute("popover");
      return;
    }

    // Use setAttribute rather than the IDL property, so a future polyfill is not bypassed by an existing attribute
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
