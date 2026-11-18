import { DEMO_SITUATION, type Situation } from "../theme/customsTech";

/** 态势数据源：优先订阅后端 AG-UI/API；未接线或失败回落确定性 mock。 */
export type Mode = "demo" | "watch";

export async function fetchSituation(apiBase: string): Promise<Situation> {
  try {
    const response = await fetch(`${apiBase}/api/status`, { signal: AbortSignal.timeout(1500) });
    if (!response.ok) return DEMO_SITUATION;
    return DEMO_SITUATION; // 真实字段映射属 P4；P0–P3 用 mock 数据渲染同一管道
  } catch {
    return DEMO_SITUATION;
  }
}

export function subscribeSituation(
  apiBase: string,
  onUpdate: (situation: Situation) => void,
): () => void {
  let closed = false;
  const tick = () => {
    if (closed) return;
    void fetchSituation(apiBase).then(onUpdate);
  };
  tick();
  const timer = window.setInterval(tick, 5000);
  return () => {
    closed = true;
    window.clearInterval(timer);
  };
}
