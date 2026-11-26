import { useEffect, useMemo, useState } from "react";
import * as echarts from "echarts";
import { Room3D } from "./scene/Room3D";
import { DEMO_SITUATION, palette, type Situation } from "./theme/opsTech";
import { subscribeSituation, type Mode } from "./lib/stream";
import "./style.css";

function BusinessLines({ situation }: { situation: Situation }) {
  const hostRef = useMemo(() => ({ current: null as HTMLDivElement | null }), []);
  useEffect(() => {
    if (!hostRef.current) return;
    const chart = echarts.init(hostRef.current, undefined, { renderer: "canvas" });
    chart.setOption({
      backgroundColor: "transparent",
      grid: { left: 70, right: 20, top: 20, bottom: 24 },
      xAxis: { type: "value", max: 100, axisLabel: { color: palette.muted } },
      yAxis: {
        type: "category",
        data: situation.businessLines.map((line) => line.name),
        axisLabel: { color: palette.text },
      },
      series: [
        {
          type: "bar",
          data: situation.businessLines.map((line) => line.health),
          itemStyle: { color: palette.cyan, borderRadius: 4 },
          label: { show: true, position: "right", color: palette.text, formatter: "{c}%" },
        },
      ],
    });
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(hostRef.current);
    return () => {
      observer.disconnect();
      chart.dispose();
    };
  }, [hostRef, situation.businessLines]);
  return <div ref={(node) => (hostRef.current = node)} style={{ width: "100%", height: 180 }} />;
}

export default function App() {
  const [mode, setMode] = useState<Mode>("demo");
  const [situation, setSituation] = useState<Situation>(DEMO_SITUATION);
  const [reduced, setReduced] = useState(
    () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches,
  );

  useEffect(() => {
    const apiBase = import.meta.env.VITE_API_BASE ?? "http://127.0.0.1:8000";
    return subscribeSituation(apiBase, setSituation);
  }, []);

  return (
    <div className="screen-root">
      <header className="screen-header">
        <div>
          <h1>Loop · 运维态势大屏</h1>
          <p>内核双门 ∧ 授权 · 插件化垂直定制（外部系统样例） · 数据源：{situation.source === "api" ? "实时状态" : "演示回退"}</p>
        </div>
        <div className="screen-controls">
          <button type="button" onClick={() => setMode(mode === "demo" ? "watch" : "demo")}>
            {mode === "demo" ? "演示模式" : "值守模式"}
          </button>
          <label>
            <input type="checkbox" checked={reduced} onChange={(e) => setReduced(e.target.checked)} />
            降低动效
          </label>
        </div>
      </header>

      <section className="screen-grid">
        <div className="screen-panel screen-scene">
          <Room3D situation={situation} reduced={reduced} />
        </div>
        <div className="screen-panel">
          <h2>核心指标</h2>
          <div className="metrics">
            <div><span>机柜</span><strong>{situation.racks}</strong></div>
            <div><span>GPU</span><strong>{situation.gpus}</strong></div>
            <div><span>算力</span><strong>{situation.compute}%</strong></div>
            <div><span>队列</span><strong>{situation.queues}</strong></div>
            <div className="alert"><span>告警</span><strong>{situation.alerts}</strong></div>
          </div>
          <h2>业务线态势</h2>
          <BusinessLines situation={situation} />
        </div>
      </section>
      <footer className="screen-footer">ops-tech 彩色白名单 · 与工作台单色令牌隔离 · e2e_encrypted 由内核状态决定</footer>
    </div>
  );
}
