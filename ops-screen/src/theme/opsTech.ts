/** ops-tech 彩色白名单色板（与工作台单色令牌隔离）。
 *  独立应用，不受 web/ 的灰阶守卫约束；通过 color-scheme: only dark 强制深色。 */
export const palette = {
  bg: "#050b1a",
  panel: "rgba(12, 24, 48, 0.72)",
  grid: "#16305a",
  cyan: "#22d3ee",
  violet: "#8b5cf6",
  amber: "#fbbf24",
  red: "#f87171",
  green: "#34d399",
  text: "#e2e8f0",
  muted: "#64748b",
} as const;

export interface Situation {
  source: "api" | "demo";
  racks: number;
  gpus: number;
  compute: number;
  queues: number;
  alerts: number;
  businessLines: { name: string; health: number }[];
}

export const DEMO_SITUATION: Situation = {
  source: "demo",
  racks: 24,
  gpus: 192,
  compute: 86,
  queues: 12,
  alerts: 2,
  businessLines: [
    { name: "业务线 A", health: 98 },
    { name: "业务线 B", health: 94 },
  ],
};
