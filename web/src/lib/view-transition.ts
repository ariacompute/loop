import { flushSync } from "react-dom";

/** Declare only the parts we use, to avoid depending on lib.dom's View Transition type version. */
interface ViewTransitionLike {
  finished: Promise<void>;
  ready: Promise<void>;
}

type TransitionCapableDocument = Document & {
  startViewTransition?: (callback: () => void) => ViewTransitionLike;
};

/** Treat as "reduced motion" when either system preference or the user toggle is true. */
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
 * Run the state update inside a view transition; when View Transition is unsupported or the
 * user requests reduced motion, run it synchronously so the fallback branch behaves identically.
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
