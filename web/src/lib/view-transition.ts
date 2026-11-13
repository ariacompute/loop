import { flushSync } from "react-dom";

/** 只声明用到的部分，避免依赖 lib.dom 的 View Transition 类型版本。 */
interface ViewTransitionLike {
  finished: Promise<void>;
  ready: Promise<void>;
}

type TransitionCapableDocument = Document & {
  startViewTransition?: (callback: () => void) => ViewTransitionLike;
};

/** 系统偏好或用户手动开关任一为真时，都视为「减少动效」。 */
export function prefersReducedMotion(): boolean {
  if (typeof window === "undefined") return false;
  if (document.documentElement.classList.contains("reduce-motion")) return true;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function supportsViewTransitions(): boolean {
  if (typeof document === "undefined") return false;
  return typeof (document as TransitionCapableDocument).startViewTransition === "function";
}

/**
 * 在视图过渡中执行状态更新；不支持 View Transition 或用户要求减少动效时
 * 同步执行，保证回退分支与当前行为完全一致。
 */
export function withViewTransition(update: () => void): void {
  const start = (document as TransitionCapableDocument).startViewTransition;
  if (!start || prefersReducedMotion()) {
    update();
    return;
  }
  start.call(document, () => {
    flushSync(update);
  });
}
