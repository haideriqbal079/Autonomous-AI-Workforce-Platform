import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The API base is the ONLY backend location the frontend knows; in dev the
// Vite dev server proxies /api to the backend, in prod nginx does the same.
// No secrets are ever exposed to the frontend build.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: true,
        ws: true,
      },
    },
  },
});
