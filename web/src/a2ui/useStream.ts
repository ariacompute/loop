import { useCallback, useEffect, useRef, useState } from "react";
import { A2UIComponent, A2UIMessage, applyMessage } from "./transport";

export interface AuditEvent {
  ts: string;
  seq: number;
  layer: string;
  action: string;
  decision: string;
  subject: string;
  reason_code: string;
  detail?: Record<string, unknown>;
}

export interface DoneInfo {
  ok: boolean;
  reason_code?: string;
  messages?: number;
}

export function useStream() {
  const [components, setComponents] = useState<A2UIComponent[]>([]);
  const [audits, setAudits] = useState<AuditEvent[]>([]);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<DoneInfo | null>(null);
  // Whether the most recent round ended in a denial. The GuardMatrix badge uses
  // this so the live decision (e.g. SCOPE_DENIED / PEER_NOT_ALLOWED) is reflected,
  // not just the static gate statuses.
  const [denied, setDenied] = useState(false);
  const [messageCount, setMessageCount] = useState(0);

  const stateRef = useRef<Map<string, A2UIComponent>>(new Map());
  const seqRef = useRef<number>(-1);
  const sourceRef = useRef<EventSource | null>(null);

  const closeSource = useCallback(() => {
    if (sourceRef.current) {
      sourceRef.current.close();
      sourceRef.current = null;
    }
  }, []);

  const subscribe = useCallback(
    (streamId: string) => {
      closeSource();
      stateRef.current = new Map();
      seqRef.current = -1;
      setComponents([]);
      setAudits([]);
      setDone(null);
      setError(null);
      setDenied(false);
      setMessageCount(0);
      setRunning(true);

      const source = new EventSource(`/api/stream/${streamId}`);
      sourceRef.current = source;

      const onMessage = (event: Event) => {
        const payload = (event as MessageEvent).data;
        if (typeof payload !== "string") {
          return;
        }
        const message = JSON.parse(payload) as A2UIMessage;
        if (typeof message.seq !== "number" || message.seq <= seqRef.current) {
          setError(`Message seq went backwards: ${String(message.seq)}`);
          return;
        }
        const result = applyMessage(stateRef.current, message);
        if (!result.ok) {
          setError(result.reason ?? "UI message rejected");
          return;
        }
        seqRef.current = message.seq;
        setComponents(Array.from(stateRef.current.values()));
        setMessageCount((count) => count + 1);
      };

      source.addEventListener("a2ui.create", onMessage);
      source.addEventListener("a2ui.update", onMessage);
      source.addEventListener("a2ui.delete", onMessage);

      source.addEventListener("audit", (event) => {
        const payload = (event as MessageEvent).data;
        if (typeof payload !== "string") {
          return;
        }
        const record = JSON.parse(payload) as AuditEvent;
        setAudits((previous) => [record, ...previous].slice(0, 200));
      });

      source.addEventListener("done", (event) => {
        const payload = (event as MessageEvent).data;
        if (typeof payload !== "string") {
          return;
        }
        const info = JSON.parse(payload) as DoneInfo;
        setDone(info);
        setDenied(info.ok === false);
        setRunning(false);
        source.close();
      });

      source.addEventListener("error", (event) => {
        const payload = (event as MessageEvent).data;
        if (typeof payload === "string") {
          const data = JSON.parse(payload) as { message?: string };
          setError(data.message ?? "Stream error");
          setRunning(false);
        }
      });

      source.onerror = () => {
        setRunning(false);
        source.close();
      };
    },
    [closeSource]
  );

  const start = useCallback(
    (intent: string) => {
      fetch("/api/intent", {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ intent }),
      })
        .then((response) => response.json())
        .then((payload: { stream_id: string }) => subscribe(payload.stream_id))
        .catch((reason) => {
          console.error("Failed to submit intent", reason);
          setError("Failed to submit intent");
        });
    },
    [subscribe]
  );

  const send = useCallback(
    (action: string, value?: string) => {
      fetch("/api/events", {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, value }),
      })
        .then((response) => response.json())
        .then((payload: { stream_id: string }) => subscribe(payload.stream_id))
        .catch((reason) => {
          console.error("Failed to send event", reason);
          setError("Failed to send event");
        });
    },
    [subscribe]
  );

  const reset = useCallback(() => {
    closeSource();
    stateRef.current = new Map();
    seqRef.current = -1;
    setComponents([]);
    setAudits([]);
    setDone(null);
    setError(null);
    setRunning(false);
    setMessageCount(0);
  }, [closeSource]);

  useEffect(() => () => closeSource(), [closeSource]);

  return { components, audits, running, error, done, denied, messageCount, start, send, reset };
}
