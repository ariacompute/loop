import { DEMO_SITUATION, type Situation } from "../theme/opsTech";

/** 态势数据源：优先映射内核 /api/status；失败时显式回落到确定性 mock。 */
export type Mode = "demo" | "watch";

function asNumber(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

function asSituation(payload: unknown): Situation | null {
  if (!payload || typeof payload !== "object") return null;
  const ops = (payload as Record<string, unknown>).ops;
  if (!ops || typeof ops !== "object") return null;
  const raw = ops as Record<string, unknown>;
  const racks = asNumber(raw.racks);
  const gpus = asNumber(raw.gpus);
  const compute = asNumber(raw.compute);
  const queues = asNumber(raw.queues);
  const alerts = asNumber(raw.alerts);
  if (racks === undefined || gpus === undefined || compute === undefined || queues === undefined || alerts === undefined) {
    return null;
  }
  const rawLines = Array.isArray(raw.businessLines) ? raw.businessLines : [];
  const businessLines = rawLines
    .map((line) => {
      if (!line || typeof line !== "object") return null;
      const item = line as Record<string, unknown>;
      const name = typeof item.name === "string" ? item.name : "";
      const health = asNumber(item.health);
      return name && health !== undefined ? { name, health } : null;
    })
    .filter((line): line is { name: string; health: number } => line !== null);

  return {
    source: "api",
    racks,
    gpus,
    compute,
    queues,
    alerts,
    businessLines: businessLines.length ? businessLines : DEMO_SITUATION.businessLines,
  };
}

export async function fetchSituation(apiBase: string): Promise<Situation> {
  try {
    const response = await fetch(`${apiBase}/api/status`, { signal: AbortSignal.timeout(1500) });
    if (!response.ok) return DEMO_SITUATION;
    return asSituation(await response.json()) ?? DEMO_SITUATION;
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
