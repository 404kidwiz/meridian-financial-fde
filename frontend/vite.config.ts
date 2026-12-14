import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/ws": {
        target: process.env.API_ORIGIN || "http://127.0.0.1:8000",
        ws: true,
      },
      "/api": {
        target: process.env.API_ORIGIN || "http://127.0.0.1:8000",
        ws: true,
      },
    },
  },
});
