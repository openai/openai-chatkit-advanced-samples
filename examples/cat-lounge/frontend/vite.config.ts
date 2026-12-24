import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react-swc";

const backendTarget = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    cors: false,
    port: 5170,
    proxy: {
      "/chatkit": {
        target: backendTarget,
        changeOrigin: false,
      },
      "/cats": {
        target: backendTarget,
        changeOrigin: false,
      },
    },
  },
});
