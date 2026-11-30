export interface AuthStatus {
  mode: string;
  authenticated: boolean;
  subject: string | null;
  scopes: string[];
  token: string | null;
  expires_at: number | null;
  revoked: boolean;
  required_scope: string;
}

export interface NetworkStatus {
  mode: string;
  ready: boolean;
  local_endpoint: string;
  allowed_peers: number;
  e2e_encrypted: boolean;
  peer: string;
  allowed_peer_subjects: string[];
}

export interface LayerHealth {
  ok: boolean;
  [key: string]: unknown;
}

export interface StatusPayload {
  auth: AuthStatus;
  network: NetworkStatus;
  layers: Record<string, LayerHealth>;
  cards: Record<string, unknown>;
}

export interface AuditRecord {
  ts: string;
  seq: number;
  layer: string;
  action: string;
  decision: string;
  subject: string;
  reason_code: string;
  detail?: Record<string, unknown>;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { credentials: "include", ...init });
  if (!response.ok) {
    throw new Error(`Request to ${path} failed: HTTP ${response.status}`);
  }
  return (await response.json()) as T;
}

export const fetchStatus = () => request<StatusPayload>("/api/status");

export const revokeToken = () =>
  request<{ revoked: boolean; jti: string | null }>("/api/revoke", { method: "POST" });

export const removePeer = () =>
  request<{ removed: string; remaining: number; rebuilt: boolean }>("/api/peers/remove", {
    method: "POST",
  });

export const logout = () => request<{ ok: boolean }>("/api/logout", { method: "POST" });

export const submitGateDecision = (taskId: string, gate: string, approved: boolean) =>
  request<{ ok: boolean }>(`/api/gates/${encodeURIComponent(taskId)}/decision`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ gate, approved }),
  });

export const loginHref = "/login";

export const fetchAuditTail = (limit = 120) =>
  request<{ events: AuditRecord[] }>(`/api/audit?limit=${limit}`);
