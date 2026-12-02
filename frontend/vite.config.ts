/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

const apiTarget = process.env.API_UPSTREAM ?? "http://localhost:8000";

export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,
    // Same contract as the nginx container: /api/* -> API without the /api prefix.
    proxy: {
      "/api": {
        target: apiTarget,
        changeOrigin: true,
        headers: { "X-Forwarded-Prefix": "/api" },
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
      // Swagger UI (/api/docs) loads the schema from the absolute path /openapi.json.
      "/openapi.json": { target: apiTarget, changeOrigin: true },
    },
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.ts"],
  },
});
