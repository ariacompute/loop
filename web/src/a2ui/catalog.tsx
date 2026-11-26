import { Catalog, MessageProcessor } from "@a2ui/web_core/v1_0";
import { registerUniversalElement } from "@a2ui/web_core/universal";
import { basicCatalog } from "@a2ui/web_core/catalogs/basic/v1";
import { configureMcpCatalog, mcpCatalog } from "@a2ui/catalog-mcp";
import type { ReactCatalogComponent } from "@a2ui/react";

let registered = false;

function registerWebComponents() {
  if (registered) return;
  registered = true;
  for (const component of basicCatalog.components.values()) {
    if ("tagName" in component && component.tagName) {
      registerUniversalElement(component as never);
    }
  }
  for (const component of mcpCatalog.components.values()) {
    if ("tagName" in component && component.tagName) {
      registerUniversalElement(component as never);
    }
  }
}

// Surfaces declare their own catalogId; registering two distinct catalogs lets
// an McpApp surface resolve the MCP id instead of falling back to the basic id.
export const hostCatalog = new Catalog<ReactCatalogComponent>(
  basicCatalog.id,
  "1.0",
  [...basicCatalog.components.values()] as ReactCatalogComponent[],
  [...basicCatalog.functions.values()] as never,
) as never;

export const mcpHostCatalog = mcpCatalog as never;

function mcpProxyClient() {
  const call = async (method: string, params: Record<string, unknown>) => {
    const response = await fetch("/api/mcp/call", {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ method, params }),
    });
    if (!response.ok) throw new Error(`MCP proxy failed: HTTP ${response.status}`);
    return response.json();
  };
  return {
    listTools: async () => call("tools/list", {}),
    readResource: async (params: { uri: string }) => call("resources/read", { uri: params.uri }),
    request: async (request: { method: string; params?: Record<string, unknown> }) =>
      call(request.method, request.params ?? {}),
  };
}

export function createProcessor(actionHandler: (action: { name: string; surfaceId: string; context?: Record<string, unknown> }) => void) {
  registerWebComponents();
  const processor = new MessageProcessor([hostCatalog, mcpHostCatalog] as never, actionHandler as never);
  configureMcpCatalog({
    processor: processor as never,
    getMcpClientForTool: () => mcpProxyClient() as never,
    defaultVersion: "1.0",
  });
  return processor;
}
