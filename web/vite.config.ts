import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const apiPort = process.env.LOOP_API_PORT ?? "8000";
const apiTarget = `http://127.0.0.1:${apiPort}`;

export default defineConfig({
  plugins: [react()],
  // Both entries are served by the dev server; keeping the fixture in the build
  // also lets `vite preview` reproduce the Impeccable render scan.
  build: {
    rollupOptions: {
      input: { main: "index.html", fixture: "fixture.html" },
    },
  },
  server: {
    host: "0.0.0.0",
    allowedHosts: true,
    port: Number(process.env.LOOP_WEB_PORT ?? 5173),
    proxy: {
      "/api": { target: apiTarget, changeOrigin: false },
      "/login": { target: apiTarget, changeOrigin: false },
      "/callback": { target: apiTarget, changeOrigin: false },
      "/healthz": { target: apiTarget, changeOrigin: false },
    },
  },
});
