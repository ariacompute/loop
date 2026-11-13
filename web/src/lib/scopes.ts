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
    title: "只读资源访问",
    allows: "经隧道调用 MCP 只读工具，读取示例内部指标快照。",
    denies: "不能创建、修改或删除任何资源；写操作在资源侧直接拒绝。",
    tone: "success",
  },
  {
    id: "a2a:invoke",
    title: "委派专家智能体",
    allows: "按 AgentCard 声明的能力委派 Task，并聚合专家结果。",
    denies: "不能调用专家未声明的 skill，越界即 CAPABILITY_DENIED。",
    tone: "info",
  },
  {
    id: "mcp:write",
    title: "写入备注（显式演示）",
    allows: "仅用于演示「scope 不足即拒绝」的负例路径。",
    denies: "默认不授予；即使授予，资源侧仍要求 peer-proof 同时成立。",
    tone: "warning",
  },
];

export function describeScope(scope: string): string {
  const info = SCOPE_INFO.find((item) => item.id === scope);
  return info ? info.title : "未声明的权限范围";
}
