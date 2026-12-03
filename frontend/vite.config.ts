import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const proxy = Object.fromEntries(
  ["/v1", "/health", "/openapi.json", "/docs", "/redoc"].map(
    (path) => [path, `http://127.0.0.1:${process.env.P41_API_PORT || 8241}`],
  ),
);

export default defineConfig({
  plugins: [react()],
  server: { proxy },
  preview: { proxy },
});
