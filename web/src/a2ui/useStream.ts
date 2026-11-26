import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { SurfaceModel } from "@a2ui/web_core/v1_0";
import type { ReactCatalogComponent } from "@a2ui/react";
import { AuditRecord } from "../api/client";
import { createAguiClient } from "../agui/client";
import {
  a2uiMessages,
  answerEnvelope,
  auditRecords,
  eventError,
  gateDecision,
  isDoneEvent,
  type AnswerEnvelope,
  type GateDecision,
} from "../agui/events";
import { createProcessor } from "./catalog";

export type SurfaceView = SurfaceModel<ReactCatalogComponent>;

export interface StreamState {
  surfaces: Map<string, SurfaceView>;
  audits: AuditRecord[];
  running: boolean;
  error: string | null;
  denied: boolean;
  messageCount: number;
  answer: AnswerEnvelope | null;
  gate: GateDecision | null;
  clearGate: (expected?: GateDecision | null) => void;
  start: (intent: string) => void;
  send: (
    action: string,
    value?: string,
    context?: Record<string, unknown>,
    surfaceId?: string,
  ) => void;
  updateData: (surfaceId: string, path: string, value: unknown) => void;
  reset: () => void;
}

export function useStream(): StreamState {
  const agentRef = useRef(createAguiClient());
  const processorRef = useRef<ReturnType<typeof createProcessor> | null>(null);
  const unsubscribeRef = useRef<{ unsubscribe: () => void } | null>(null);
  const runningRef = useRef(false);

  const [surfaces, setSurfaces] = useState<Map<string, SurfaceView>>(new Map());
  const [audits, setAudits] = useState<AuditRecord[]>([]);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [denied, setDenied] = useState(false);
  const [messageCount, setMessageCount] = useState(0);
  const [answer, setAnswer] = useState<AnswerEnvelope | null>(null);
  const [gate, setGate] = useState<GateDecision | null>(null);

  const syncSurfaces = useCallback(() => {
    const processor = processorRef.current;
    setSurfaces(processor ? (new Map(processor.getSurfaces()) as Map<string, SurfaceView>) : new Map());
  }, []);

  const reset = useCallback(() => {
    unsubscribeRef.current?.unsubscribe();
    unsubscribeRef.current = null;
    processorRef.current = null;
    runningRef.current = false;
    setSurfaces(new Map());
    setAudits([]);
    setRunning(false);
    setError(null);
    setDenied(false);
    setMessageCount(0);
    setAnswer(null);
    setGate(null);
    agentRef.current.messages = [];
  }, []);

  useEffect(() => () => unsubscribeRef.current?.unsubscribe(), []);

  const run = useCallback(
    async (intent: string, forwardedProps: Record<string, unknown>) => {
      if (runningRef.current) return;
      runningRef.current = true;
      setRunning(true);
      setError(null);
      setDenied(false);
      setGate(null);

      const processor = createProcessor((action) => {
        void run("UI action", {
          action: action.name,
          surfaceId: action.surfaceId,
          value: String(action.context?.value ?? ""),
          context: action.context,
        });
      });
      processorRef.current = processor;
      syncSurfaces();

      unsubscribeRef.current = agentRef.current.subscribe({
        onEvent: ({ event }) => {
          const payload = a2uiMessages(event);
          if (payload.length) {
            try {
              processor.processMessages(payload as never);
              syncSurfaces();
              setMessageCount((count) => count + payload.length);
            } catch (reason) {
              setError(`A2UI validation failed: ${(reason as Error).message}`);
            }
          }
          const envelope = answerEnvelope(event);
          if (envelope) setAnswer(envelope);
          const gateEvent = gateDecision(event);
          if (gateEvent) setGate(gateEvent);
          const records = auditRecords(event);
          if (records.length) {
            setAudits((current) => [...current, ...records].slice(-120));
            if (records.some((record) => record.decision === "deny")) setDenied(true);
          }
          const message = eventError(event);
          if (message) setError(message);
          const payloadDone = isDoneEvent(event)
            ? (event as { value?: { ok?: boolean } }).value
            : undefined;
          if (payloadDone?.ok === false) setDenied(true);
        },
      });

      agentRef.current.messages = [
        { id: `user-${Date.now()}`, role: "user", content: intent } as never,
      ];
      try {
        await agentRef.current.runAgent({ forwardedProps: { intent, ...forwardedProps } });
      } catch (reason) {
        setError((reason as Error).message);
      } finally {
        unsubscribeRef.current?.unsubscribe();
        unsubscribeRef.current = null;
        runningRef.current = false;
        setRunning(false);
      }
    },
    [syncSurfaces],
  );

  const start = useCallback(
    (intent: string) => {
      reset();
      void run(intent, {});
    },
    [reset, run],
  );

  const send = useCallback(
    (action: string, value?: string, context?: Record<string, unknown>, surfaceId?: string) => {
      void run("UI action", { action, value, context, surfaceId });
    },
    [run],
  );

  const updateData = useCallback(
    (surfaceId: string, path: string, value: unknown) => {
      try {
        processorRef.current?.processMessages([
          { version: "1.0", updateDataModel: { surfaceId, path, value } },
        ] as never);
        syncSurfaces();
      } catch (reason) {
        setError((reason as Error).message);
      }
    },
    [syncSurfaces],
  );

  return useMemo(
    () => ({
      surfaces,
      audits,
      running,
      error,
      denied,
      messageCount,
      answer,
      gate,
      clearGate: (expected) => setGate(current => {
        if (!expected) return null;
        const same = current && current.task_id === expected.task_id && current.gate === expected.gate;
        return same ? null : current;
      }),
      start,
      send,
      updateData,
      reset,
    }),
    [surfaces, audits, running, error, denied, messageCount, answer, gate, start, send, updateData, reset],
  );
}
