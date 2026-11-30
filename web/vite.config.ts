import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const apiPort = process.env.LOOP_API_PORT ?? "8000";
const apiTarget = `http://127.0.0.1:${apiPort}`;

export default defineConfig({
  plugins: [react()],
  // `fixture.html` is a dev-only render target: Vite serves it from the repo
  // root in dev mode, but the production build emits only the console entry so
  // no test fixture lands in web/dist (and therefore in the image).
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
