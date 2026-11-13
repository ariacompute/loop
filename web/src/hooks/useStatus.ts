import { useCallback, useEffect, useRef, useState } from "react";
import { fetchStatus, StatusPayload } from "../api/client";

/**
 * 轮询宿主状态（授权 / 隧道 / 四层健康）。
 * 只在页面可见时轮询，避免后台标签页持续打请求。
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
        console.error("读取状态失败", reason);
        setError("无法连接宿主状态接口");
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
