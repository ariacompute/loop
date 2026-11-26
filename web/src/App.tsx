import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ShieldAlert } from "lucide-react";
import { AuditRecord, fetchAuditTail, logout, removePeer, revokeToken, submitGateDecision } from "./api/client";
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
import { FourElementCard } from "./components/FourElementCard";
import { GateApproval } from "./components/GateApproval";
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
  const auditBlockedRef = useRef(false);
  const [motionOff, setMotionOff] = useState(() => {
    return window.localStorage.getItem("loop:reduce-motion") === "1";
  });
  const systemReduceMotion = useSystemReduceMotion();
  const reduceMotion = motionOff || systemReduceMotion;

  const { status, refresh } = useStatus(4000);
  const { surfaces, audits, running, error, denied, start, send, updateData, reset, messageCount, answer, gate, clearGate } = useStream();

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
      // View transitions trigger only on tab switch; fall back to a synchronous switch when unsupported or when reduced motion is requested.
      withViewTransition(() => setTab(next));
    },
    [tab]
  );

  const loadAudit = useCallback(() => {
    if (!authenticated || auditBlockedRef.current) return;
    fetchAuditTail(120)
      .then((payload) => setHistory(payload.events))
      .catch((reason) => console.error("Failed to read audit events", reason));
  }, [authenticated]);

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
        setNotice({ tone: "fail", text: "Complete OAuth authorization first; the resource side rejects token-less requests." });
        return;
      }
      start(intent);
    },
    [authenticated, start]
  );

  const handleAction = useCallback(
    (action: string, value?: string, context?: Record<string, unknown>, surfaceId?: string) => {
      if (!authenticated) {
        setNotice({ tone: "fail", text: "Authorization has expired; UI interaction was denied." });
        return;
      }
      send(action, value, context, surfaceId);
    },
    [authenticated, send]
  );

  const handleGateDecision = useCallback(
    (approved: boolean) => {
      const decision = gate;
      if (!decision) return;
      submitGateDecision(decision.task_id, decision.gate, approved)
        .then(() => clearGate(decision))
        .catch(() => setNotice({ tone: "fail", text: "闸口审批回写失败；请重新确认。" }));
    },
    [gate, clearGate]
  );

  const handleRevoke = useCallback(() => {
    auditBlockedRef.current = true;
    setBusy(true);
    revokeToken()
      .then((result) => {
        reset();
        setNotice({ tone: "ok", text: `Token revoked (jti ${result.jti ?? "—"}); subsequent requests will be rejected with TOKEN_REVOKED.` });
        refresh();
      })
      .catch((reason) => {
        auditBlockedRef.current = false;
        console.error("Failed to revoke authorization", reason);
        setNotice({ tone: "fail", text: "Revocation failed; check the backend logs." });
      })
      .finally(() => setBusy(false));
  }, [refresh, reset]);

  const handleRemovePeer = useCallback(() => {
    setBusy(true);
    removePeer()
      .then((result) => {
        setNotice({ tone: "ok", text: `Removed peer ${result.removed}; ${result.remaining} allow-list entries remaining.` });
        refresh();
        loadAudit();
      })
      .catch((reason) => {
        console.error("Failed to remove peer", reason);
        setNotice({ tone: "fail", text: "Failed to remove allow-list peer." });
      })
      .finally(() => setBusy(false));
  }, [loadAudit, refresh]);

  const handleLogout = useCallback(() => {
    setBusy(true);
    logout()
      .then(() => {
        reset();
        setNotice({ tone: "ok", text: "Local session ended." });
        refresh();
      })
      .catch((reason) => console.error("Failed to end session", reason))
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
              You are currently <strong className="font-medium text-state-warn">unauthorized</strong>. The resource side requires
              <span className="font-mono text-slate-200"> peer-proof ∧ JWT ∧ scope </span>
              to all hold; any missing item is rejected by the two gates. Click "Start authorization" in the top-right to complete the OAuth consent flow.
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
              <Canvas surfaces={surfaces} messageCount={messageCount} running={running} onAction={handleAction} onDataChange={updateData} />
              {answer ? <FourElementCard answer={answer} /> : null}
            </div>

            <div className="flex flex-col gap-3">
              <GuardMatrix status={status} rejected={Boolean(error) || denied} />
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
          setNotice({ tone: "ok", text: "Scenario reset." });
        }}
      />

      <GateApproval gate={gate} onApprove={handleGateDecision} />
      <Toast notice={notice} />
    </div>
  );
}
