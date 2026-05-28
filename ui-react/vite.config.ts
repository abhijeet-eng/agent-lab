import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  base: "/react/",
  plugins: [react()],
  server: {
    proxy: {
      "/ask": "http://127.0.0.1:8000",
      "/ready": "http://127.0.0.1:8000",
      "/runtime": "http://127.0.0.1:8000",
      "/workflows": "http://127.0.0.1:8000",
      "/executions": "http://127.0.0.1:8000",
      "/schedule": "http://127.0.0.1:8000",
      "/schedules": "http://127.0.0.1:8000",
      "/audit": "http://127.0.0.1:8000",
      "/memory": "http://127.0.0.1:8000",
      "/metrics": "http://127.0.0.1:8000"
    }
  }
});
