import { AuditRecord } from "../api/client";

export interface CustomLikeEvent {
  type: string;
  name?: string;
  value?: unknown;
}

export function customPayload<T>(event: unknown, name: string): T | null {
  if (!event || typeof event !== "object") return null;
  const candidate = event as CustomLikeEvent;
  if (candidate.type !== "CUSTOM" && candidate.type !== "custom") return null;
  if (candidate.name !== name) return null;
  return (candidate.value as T) ?? null;
}

export function isDoneEvent(event: unknown): boolean {
  return Boolean(customPayload(event, "loop:done"));
}

export function auditRecords(event: unknown): AuditRecord[] {
  const payload = customPayload<{ records?: AuditRecord[] }>(event, "loop:audit");
  return Array.isArray(payload?.records) ? payload!.records! : [];
}

export function a2uiMessages(event: unknown): unknown[] {
  const payload = customPayload<{ messages?: unknown[] }>(event, "loop:a2ui");
  return Array.isArray(payload?.messages) ? payload!.messages! : [];
}

export interface AnswerEnvelope {
  answer_id: string;
  conclusion: { text: string; severity: string; category: string };
  reasoning_chain: { step: number; claim: string; source: string }[];
  evidence: { ref: string; snippet: string; source: string }[];
  confidence: number;
  generated: boolean;
  generated_by: string;
  degraded: boolean;
  created_at: string;
}

export function answerEnvelope(event: unknown): AnswerEnvelope | null {
  return customPayload<AnswerEnvelope>(event, "loop:envelope");
}

export interface GateDecision {
  gate: string;
  passed: boolean;
  reason_code: string;
  task_id: string;
}

export function gateDecision(event: unknown): GateDecision | null {
  return customPayload<GateDecision>(event, "loop:gate");
}

export function eventError(event: unknown): string | null {
  if (!event || typeof event !== "object") return null;
  const candidate = event as { type?: string; message?: string };
  if (candidate.type !== "RUN_ERROR" && candidate.type !== "RUN_FINISHED") return null;
  return typeof candidate.message === "string" ? candidate.message : null;
}
