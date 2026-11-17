import { HttpAgent } from "@ag-ui/client";

export function createAguiClient() {
  return new HttpAgent({
    url: "/api/agui/run",
    fetch: (url, init) =>
      window.fetch(url, {
        ...init,
        credentials: "include",
        headers: { Accept: "text/event-stream", "Content-Type": "application/json", ...(init.headers ?? {}) },
      }),
  });
}
