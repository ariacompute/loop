export interface ScopeInfo {
  id: string;
  title: string;
  allows: string;
  denies: string;
  tone: "info" | "success" | "warning" | "danger";
}

export const SCOPE_INFO: ScopeInfo[] = [
  {
    id: "mcp:read",
    title: "Read-only resource access",
    allows: "Call MCP read-only tools over the tunnel to read a sample internal metrics snapshot.",
    denies: "Cannot create, modify or delete any resource; writes are rejected at the resource side.",
    tone: "success",
  },
  {
    id: "a2a:invoke",
    title: "Delegate to specialist agent",
    allows: "Delegate Tasks by capabilities declared on the AgentCard, and aggregate specialist results.",
    denies: "Cannot call skills the specialist has not declared; out-of-bounds means CAPABILITY_DENIED.",
    tone: "info",
  },
  {
    id: "mcp:write",
    title: "Write note (explicit demo)",
    allows: "Used only to demonstrate the negative path where 'insufficient scope is rejected'.",
    denies: "Not granted by default; even when granted, the resource side still requires peer-proof to hold.",
    tone: "warning",
  },
];

export function describeScope(scope: string): string {
  const info = SCOPE_INFO.find((item) => item.id === scope);
  return info ? info.title : "Undeclared scope";
}
