import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react-swc";

const backendTarget = process.env.BACKEND_URL ?? "http://127.0.0.1:8003";

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    cors: false,
    port: 5173,
    proxy: {
      "/chatkit": {
        target: backendTarget,
        changeOrigin: false,
      },
      "/map": {
        target: backendTarget,
        changeOrigin: false,
      },
    },
  },
});
