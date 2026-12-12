import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const backend = process.env.VITE_API_PROXY;
const proxy = backend ? { "/api": backend } : undefined;
const healthUrl =
  process.env.VITE_HEALTH_URL ?? (backend ? "/api/health" : "./health.json");

export default defineConfig({
  plugins: [react()],
  define: { "import.meta.env.VITE_HEALTH_URL": JSON.stringify(healthUrl) },
  server: { proxy },
  preview: { proxy },
});
