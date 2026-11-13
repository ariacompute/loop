import { useCallback, useEffect, useMemo, useState } from "react";
import { ShieldAlert } from "lucide-react";
import { AuditRecord, fetchAuditTail, logout, removePeer, revokeToken } from "./api/client";
import { useStatus } from "./hooks/useStatus";
import { useStream } from "./a2ui/useStream";
import { TopBar, ConsoleTab } from "./components/TopBar";
import { AuthPanel } from "./components/AuthPanel";
import { AgentCards } from "./components/AgentCards";
import { FlowTimeline } from "./components/FlowTimeline";
import { Composer } from "./components/Composer";
import { Canvas } from "./components/Canvas";
import { GuardMatrix } from "./components/GuardMatrix";
import { EventLog } from "./components/EventLog";
import { StatusBar } from "./components/StatusBar";
import { AuditPage } from "./components/AuditPage";
import { Toast, ToastNotice } from "./components/Toast";
import { withViewTransition } from "./lib/view-transition";

function useSystemReduceMotion(): boolean {
  const [reduced, setReduced] = useState(
    () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );

  useEffect(() => {
    const query = window.matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = (event: MediaQueryListEvent) => setReduced(event.matches);
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, []);

  return reduced;
}

function mergeAudits(server: AuditRecord[], streamed: AuditRecord[]): AuditRecord[] {
  const seen = new Map<number, AuditRecord>();
  for (const record of [...server, ...streamed]) {
    seen.set(record.seq, record);
  }
  return Array.from(seen.values()).sort((left, right) => right.seq - left.seq).slice(0, 200);
}

export default function App() {
  const [tab, setTab] = useState<ConsoleTab>("console");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<ToastNotice>(null);
  const [history, setHistory] = useState<AuditRecord[]>([]);
  const [motionOff, setMotionOff] = useState(() => {
    return window.localStorage.getItem("loop:reduce-motion") === "1";
  });
  const systemReduceMotion = useSystemReduceMotion();
  const reduceMotion = motionOff || systemReduceMotion;

  const { status, refresh } = useStatus(4000);
  const { components, audits, running, error, start, send, reset, messageCount } = useStream();

  const authenticated = Boolean(status?.auth?.authenticated) && !status?.auth?.revoked;

  useEffect(() => {
    document.documentElement.classList.toggle("reduce-motion", reduceMotion);
  }, [reduceMotion]);

  useEffect(() => {
    window.localStorage.setItem("loop:reduce-motion", motionOff ? "1" : "0");
  }, [motionOff]);

  const handleTab = useCallback(
    (next: ConsoleTab) => {
      if (next === tab) return;
      // 视图过渡只在标签切换时触发；不支持或用户要求减少动效时同步切换
      withViewTransition(() => setTab(next));
    },
    [tab]
  );

  const loadAudit = useCallback(() => {
    fetchAuditTail(120)
      .then((payload) => setHistory(payload.events))
      .catch((reason) => console.error("读取审计事件失败", reason));
  }, []);

  useEffect(() => {
    loadAudit();
  }, [loadAudit]);

  useEffect(() => {
    if (tab !== "audit") return;
    const timer = window.setInterval(loadAudit, 4000);
    return () => window.clearInterval(timer);
  }, [tab, loadAudit]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), 4200);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const events = useMemo(() => mergeAudits(history, audits), [history, audits]);

  const runIntent = useCallback(
    (intent: string) => {
      if (!authenticated) {
        setNotice({ tone: "fail", text: "请先完成 OAuth 授权，资源侧不接受无令牌请求。" });
        return;
      }
      start(intent);
    },
    [authenticated, start]
  );

  const handleAction = useCallback(
    (action: string, value?: string) => {
      if (!authenticated) {
        setNotice({ tone: "fail", text: "授权已失效，界面交互被拒绝。" });
        return;
      }
      send(action, value);
    },
    [authenticated, send]
  );

  const handleRevoke = useCallback(() => {
    setBusy(true);
    revokeToken()
      .then((result) => {
        reset();
        setNotice({ tone: "ok", text: `令牌已撤销（jti ${result.jti ?? "—"}），后续请求将被 TOKEN_REVOKED 拒绝。` });
        refresh();
        loadAudit();
      })
      .catch((reason) => {
        console.error("撤销授权失败", reason);
        setNotice({ tone: "fail", text: "撤销失败，请查看后端日志。" });
      })
      .finally(() => setBusy(false));
  }, [loadAudit, refresh, reset]);

  const handleRemovePeer = useCallback(() => {
    setBusy(true);
    removePeer()
      .then((result) => {
        setNotice({ tone: "ok", text: `已移除对端 ${result.removed}，剩余白名单 ${result.remaining} 个。` });
        refresh();
        loadAudit();
      })
      .catch((reason) => {
        console.error("移除对端失败", reason);
        setNotice({ tone: "fail", text: "移除白名单对端失败。" });
      })
      .finally(() => setBusy(false));
  }, [loadAudit, refresh]);

  const handleLogout = useCallback(() => {
    setBusy(true);
    logout()
      .then(() => {
        reset();
        setNotice({ tone: "ok", text: "本地会话已结束。" });
        refresh();
      })
      .catch((reason) => console.error("结束会话失败", reason))
      .finally(() => setBusy(false));
  }, [refresh, reset]);

  return (
    <div className="relative min-h-full">
      <TopBar
        status={status}
        tab={tab}
        onTab={handleTab}
        onRevoke={handleRevoke}
        onLogout={handleLogout}
        busy={busy}
      />

      <main className="mx-auto max-w-[1680px] px-3 pb-14 pt-[68px] sm:px-4">
        {!authenticated ? (
          <div className="mb-3 flex items-start gap-2.5 rounded-xl border border-state-warn/30 bg-state-warn/[0.07] px-3.5 py-2.5">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-state-warn" />
            <p className="text-[11.5px] leading-relaxed text-slate-300">
              当前是<strong className="font-medium text-state-warn">未授权</strong>状态。资源侧要求
              <span className="font-mono text-slate-200"> peer-proof ∧ JWT ∧ scope </span>
              同时成立，任何缺项都会被双门拒绝。点击右上角「发起授权」走完 OAuth 同意流程。
            </p>
          </div>
        ) : null}

        {tab === "console" ? (
          <div className="grid gap-3 xl:grid-cols-[292px_minmax(0,1fr)_330px]">
            <div className="flex flex-col gap-3">
              <AuthPanel status={status} onRevoke={handleRevoke} onRemovePeer={handleRemovePeer} busy={busy} />
              <AgentCards status={status} />
            </div>

            <div className="flex min-w-0 flex-col gap-3">
              <FlowTimeline status={status} running={running} messageCount={messageCount} lastError={error} />
              <Composer onRun={runIntent} running={running} authenticated={authenticated} error={error} />
              <Canvas components={components} messageCount={messageCount} running={running} onAction={handleAction} />
            </div>

            <div className="flex flex-col gap-3">
              <GuardMatrix status={status} rejected={Boolean(error)} />
              <EventLog events={events.slice(0, 60)} />
            </div>
          </div>
        ) : (
          <AuditPage
            status={status}
            events={events}
            onRevoke={handleRevoke}
            onRemovePeer={handleRemovePeer}
            onLogout={handleLogout}
            busy={busy}
          />
        )}
      </main>

      <StatusBar
        status={status}
        running={running}
        messageCount={messageCount}
        reduceMotion={reduceMotion}
        systemReduceMotion={systemReduceMotion}
        onToggleMotion={() => setMotionOff(!reduceMotion)}
        onReset={() => {
          reset();
          setNotice({ tone: "ok", text: "场景已重置。" });
        }}
      />

      <Toast notice={notice} />
    </div>
  );
}
