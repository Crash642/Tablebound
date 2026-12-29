// node_modules of the client: run from `frontend`:  npx vite build --config ../tools/scene/viewer/vite.config.mjs --outDir <where>
import { fileURLToPath } from 'node:url';
export default { root: fileURLToPath(new URL('.', import.meta.url)), base: './', build: { emptyOutDir: true, assetsInlineLimit: 0, chunkSizeWarningLimit: 4000 } };
