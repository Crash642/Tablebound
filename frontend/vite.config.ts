import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Dev: Vite serves the UI on 127.0.0.1:5173 and proxies API and WebSocket calls to the
// local backend (127.0.0.1:8000). Production: the backend serves frontend/dist itself.
const backend = process.env.TB_BACKEND ?? 'http://127.0.0.1:8000';   // TB_BACKEND: another local backend (parallel runs)

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: !process.env.TB_BACKEND,
    proxy: {
      // the backend's local guard wants Origin == Host: keep the browser's Host (no changeOrigin)
      '/api': { target: backend, changeOrigin: false },
      '/ws': { target: backend, ws: true },
    },
  },
});
