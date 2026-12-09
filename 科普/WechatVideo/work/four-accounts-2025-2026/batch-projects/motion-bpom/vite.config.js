import {defineConfig} from 'vite';
import motionCanvas from '@motion-canvas/vite-plugin';
import ffmpeg from '@motion-canvas/ffmpeg';
import {join} from 'node:path';
const output = process.env.MC_OUTPUT || join('output', new Date().toISOString().replace(/[:.]/g, '-'));
export default defineConfig({
  cacheDir: process.env.MC_CACHE_DIR || 'node_modules/.vite-editor',
  resolve: {dedupe: ['preact', '@preact/signals', '@motion-canvas/ui', '@motion-canvas/core']},
  optimizeDeps: {include: ['@motion-canvas/ui', '@motion-canvas/2d/editor', '@motion-canvas/core', '@motion-canvas/2d', '@motion-canvas/2d/lib/jsx-dev-runtime', '@motion-canvas/ffmpeg/lib/client']},
  plugins: [{name: 'wechat-studio-health', configureServer(server) { server.middlewares.use('/__wechat-motion-canvas-health', (_req, res) => {res.setHeader('Content-Type', 'text/plain'); res.end('wechat-motion-canvas-studio-v1|' + process.cwd());}); }}, (motionCanvas.default ?? motionCanvas)({output}), (ffmpeg.default ?? ffmpeg)()],
  server: {host: '127.0.0.1', port: 3063, strictPort: true},
});
