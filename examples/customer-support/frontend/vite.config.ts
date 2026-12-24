import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react-swc";

const backendTarget = process.env.BACKEND_URL ?? "http://127.0.0.1:8001";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    cors: false,
    port: 5171,
    proxy: {
      // Keep the browser's host when FastAPI builds the attachment URLs.
      "/support": { target: backendTarget, changeOrigin: false },
    },
  },
});

