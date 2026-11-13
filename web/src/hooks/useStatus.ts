import { useCallback, useEffect, useRef, useState } from "react";
import { fetchStatus, StatusPayload } from "../api/client";

/**
 * Poll the host status (auth / tunnel / four-layer health).
 * Only poll while the page is visible, to avoid a background tab hammering the endpoint.
 */
export function useStatus(intervalMs = 4000) {
  const [status, setStatus] = useState<StatusPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const timerRef = useRef<number | null>(null);

  const refresh = useCallback(() => {
    fetchStatus()
      .then((payload) => {
        setStatus(payload);
        setError(null);
      })
      .catch((reason) => {
        console.error("Failed to read status", reason);
        setError("Cannot connect to the host status endpoint");
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    refresh();
    const tick = () => {
      if (document.visibilityState === "visible") {
        refresh();
      }
    };
    timerRef.current = window.setInterval(tick, intervalMs);
    const onVisible = () => {
      if (document.visibilityState === "visible") {
        refresh();
      }
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      if (timerRef.current !== null) {
        window.clearInterval(timerRef.current);
      }
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [intervalMs, refresh]);

  return { status, error, loading, refresh };
}
