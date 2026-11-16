import { useCallback, useEffect, useRef, useState } from "react";
import {
  A2UIMessage,
  ApplyResult,
  OperationKind,
  OPERATIONS,
  SurfaceState,
  applyMessage,
} from "./transport";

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

function cloneSurfaces(source: Map<string, SurfaceState>): SurfaceState[] {
  return Array.from(source.values()).map((surface) => ({
    surfaceId: surface.surfaceId,
    seq: surface.seq,
    components: new Map(surface.components),
    dataModel: { ...surface.dataModel },
  }));
}

export function useStream() {
  const [surfaces, setSurfaces] = useState<SurfaceState[]>([]);
  const [audits, setAudits] = useState<AuditEvent[]>([]);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<DoneInfo | null>(null);
  const [denied, setDenied] = useState(false);
  const [messageCount, setMessageCount] = useState(0);

  const stateRef = useRef<Map<string, SurfaceState>>(new Map());
  const seqRef = useRef<number>(-1);
  const sourceRef = useRef<EventSource | null>(null);

  const closeSource = useCallback(() => {
    if (sourceRef.current) {
      sourceRef.current.close();
      sourceRef.current = null;
    }
  }, []);

  const resetState = useCallback(() => {
    stateRef.current = new Map();
    seqRef.current = -1;
    setSurfaces([]);
    setAudits([]);
    setDone(null);
    setError(null);
    setDenied(false);
    setMessageCount(0);
  }, []);

  const subscribe = useCallback(
    (streamId: string) => {
      closeSource();
      resetState();
      setRunning(true);

      const source = new EventSource(`/api/stream/${streamId}`);
      sourceRef.current = source;

      const onMessage = (event: Event) => {
        const payload = (event as MessageEvent).data;
        if (typeof payload !== "string") return;
        let message: A2UIMessage;
        try {
          message = JSON.parse(payload) as A2UIMessage;
        } catch {
          setError("Malformed UI message");
          return;
        }
        if (typeof message.seq !== "number" || message.seq <= seqRef.current) {
          setError(`Message seq went backwards: ${String(message.seq)}`);
          return;
        }
        const result: ApplyResult = applyMessage(stateRef.current, message);
        if (!result.ok) {
          setError(result.reason ?? "UI message rejected");
          return;
        }
        seqRef.current = message.seq;
        setSurfaces(cloneSurfaces(stateRef.current));
        setMessageCount((count) => count + 1);
      };

      for (const op of OPERATIONS) {
        source.addEventListener(`a2ui.${op}`, onMessage);
      }
      // Legacy aliases for older streams still in flight.
      source.addEventListener("a2ui.create", onMessage);
      source.addEventListener("a2ui.update", onMessage);
      source.addEventListener("a2ui.delete", onMessage);

      source.addEventListener("audit", (event) => {
        const payload = (event as MessageEvent).data;
        if (typeof payload !== "string") return;
        try {
          const record = JSON.parse(payload) as AuditEvent;
          setAudits((previous) => [record, ...previous].slice(0, 200));
        } catch {
          // Ignore malformed audit lines; never let them break the render loop.
        }
      });

      source.addEventListener("done", (event) => {
        const payload = (event as MessageEvent).data;
        if (typeof payload !== "string") return;
        try {
          const info = JSON.parse(payload) as DoneInfo;
          setDone(info);
          setDenied(info.ok === false);
          setRunning(false);
          source.close();
        } catch {
          setError("Malformed done event");
        }
      });

      source.addEventListener("error", (event) => {
        const payload = (event as MessageEvent).data;
        if (typeof payload === "string") {
          try {
            const data = JSON.parse(payload) as { message?: string };
            setError(data.message ?? "Stream error");
          } catch {
            setError("Stream error");
          }
          setRunning(false);
        }
      });

      source.onerror = () => {
        setRunning(false);
        source.close();
      };
    },
    [closeSource, resetState]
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
        .catch(() => setError("Failed to submit intent"));
    },
    [subscribe]
  );

  const send = useCallback(
    (action: string, value?: string, context?: Record<string, unknown>, surfaceId = "main") => {
      fetch("/api/events", {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action: { name: action, surfaceId, context: context ?? (value ? { value } : {}) },
          surfaceId,
          value,
        }),
      })
        .then((response) => response.json())
        .then((payload: { stream_id: string }) => subscribe(payload.stream_id))
        .catch(() => setError("Failed to send event"));
    },
    [subscribe]
  );

  /** Local two-way binding: update a surface data model without a round trip. */
  const updateData = useCallback((surfaceId: string, path: string, value: unknown) => {
    const surface = stateRef.current.get(surfaceId);
    if (!surface) return;
    // Import dynamically avoided; reuse applyMessage with an updateDataModel envelope.
    const envelope: A2UIMessage = {
      version: "v0.9",
      seq: seqRef.current + 1,
      updateDataModel: { surfaceId, path, value },
    };
    const result = applyMessage(stateRef.current, envelope);
    if (result.ok) {
      seqRef.current = envelope.seq;
      setSurfaces(cloneSurfaces(stateRef.current));
    }
  }, []);

  const reset = useCallback(() => {
    closeSource();
    resetState();
    setRunning(false);
  }, [closeSource, resetState]);

  useEffect(() => () => closeSource(), [closeSource]);

  return {
    surfaces,
    audits,
    running,
    error,
    done,
    denied,
    messageCount,
    start,
    send,
    updateData,
    reset,
  };
}

export type { OperationKind };
