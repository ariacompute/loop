import clsx from "clsx";
import { Check, CircleDashed, Loader2, X } from "lucide-react";
import { StatusPayload } from "../api/client";

type StepState = "done" | "active" | "idle" | "fail";

interface Step {
  key: string;
  title: string;
  hint: string;
  state: StepState;
}

interface FlowTimelineProps {
  status: StatusPayload | null;
  running: boolean;
  messageCount: number;
  lastError: string | null;
}

function icon(state: StepState) {
  if (state === "done") return <Check className="h-3 w-3" strokeWidth={3} />;
  if (state === "fail") return <X className="h-3 w-3" strokeWidth={3} />;
  if (state === "active") return <Loader2 className="h-3 w-3 animate-spin" />;
  return <CircleDashed className="h-3 w-3" />;
}

const DOT_CLASS: Record<StepState, string> = {
  done: "border-state-ok/50 bg-state-ok/15 text-state-ok",
  active: "border-brand-cyan/60 bg-brand-cyan/15 text-brand-cyan animate-breathe",
  idle: "border-white/12 bg-white/[0.03] text-slate-500",
  fail: "border-state-deny/50 bg-state-deny/15 text-state-deny",
};

export function FlowTimeline({ status, running, messageCount, lastError }: FlowTimelineProps) {
  const authOk = Boolean(status?.auth?.authenticated) && !status?.auth?.revoked;
  const tunnelOk = Boolean(status?.network?.ready) && Boolean(status?.layers?.network?.ok);
  const orchestrationOk = Boolean(status?.layers?.orchestration?.ok);
  const guardOk = Boolean(status?.layers?.mcp?.ok) && authOk && tunnelOk;
  const renderOk = messageCount > 0;

  const raw: Step[] = [
    { key: "auth", title: "OAuth consent", hint: authOk ? "scope granted" : "waiting for auth", state: authOk ? "done" : "fail" },
    { key: "tunnel", title: "Tunnel ready", hint: tunnelOk ? "peer allow-listed" : "tunnel down", state: tunnelOk ? "done" : "idle" },
    { key: "delegate", title: "Capability discovery & delegation", hint: orchestrationOk ? "AgentCard loaded" : "not ready", state: orchestrationOk ? "done" : "idle" },
    { key: "guard", title: "Two-gate check", hint: guardOk ? "peer ∧ scope" : "incomplete conditions", state: guardOk ? "done" : "idle" },
    { key: "render", title: "Incremental UI render", hint: renderOk ? `${messageCount} messages` : "waiting for result", state: renderOk ? "done" : "idle" },
  ];

  const steps = raw.map((step) => {
    if (lastError && step.key === "guard") {
      return { ...step, state: "fail" as StepState, hint: "check rejected" };
    }
    if (running && step.state === "idle") {
      const firstIdle = raw.find((item) => item.state === "idle")?.key;
      if (firstIdle === step.key) {
        return { ...step, state: "active" as StepState, hint: "in progress…" };
      }
    }
    return step;
  });

  return (
    <div className="glass px-4 py-3">
      <div className="flex items-center justify-between">
        <div className="panel-title">
          <span className="h-1.5 w-1.5 rounded-full bg-brand-cyan" />
          Orchestration timeline
        </div>
        <span className="font-mono text-[10px] text-slate-500">
          {running ? "streaming" : messageCount > 0 ? "idle" : "standby"}
        </span>
      </div>
      <ol className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
        {steps.map((step, index) => (
          <li key={step.key} className="relative flex items-start gap-2">
            <div className="flex flex-col items-center">
              <span
                className={clsx(
                  "flex h-6 w-6 shrink-0 items-center justify-center rounded-full border",
                  DOT_CLASS[step.state]
                )}
              >
                {icon(step.state)}
              </span>
              {index < steps.length - 1 ? (
                <span className="mt-1 hidden h-px w-8 bg-gradient-to-r from-white/20 to-transparent lg:block" />
              ) : null}
            </div>
            <div className="min-w-0">
              <div className="text-[11.5px] font-medium text-slate-200">{step.title}</div>
              <div className="truncate text-[10.5px] text-slate-500">{step.hint}</div>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}
