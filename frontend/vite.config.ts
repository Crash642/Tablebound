import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Dev: Vite serves the UI on 127.0.0.1:5173 and proxies API/WS/demo assets to the
// local backend (127.0.0.1:8000). Production: the backend serves frontend/dist itself.
const backend = 'http://127.0.0.1:8000';

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': backend,
      '/assets/demo': backend,
      '/ws': { target: backend, ws: true },
    },
  },
});
