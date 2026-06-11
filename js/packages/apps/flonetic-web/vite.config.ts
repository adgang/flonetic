import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import fs from 'node:fs';
import path from 'node:path';

// https://vitejs.dev/config/
export default defineConfig(({ mode }) => {
  const repoRoot = path.resolve(__dirname, '../../../..');
  const environment =
    process.env.FLONETIC_ENV || (mode === 'development' ? 'development' : mode);
  const env = {
    ...loadEnv(environment, repoRoot, ''),
    ...process.env,
  };
  const https =
    env.FLONETIC_TLS_KEY && env.FLONETIC_TLS_CERT
      ? {
          key: fs.readFileSync(env.FLONETIC_TLS_KEY),
          cert: fs.readFileSync(env.FLONETIC_TLS_CERT),
        }
      : undefined;

  return {
    plugins: [react()],
    server: {
      host: '0.0.0.0',
      port: Number(env.FLONETIC_WEB_PORT || 5173),
      https,
      allowedHosts: ['localhost', '127.0.0.1', 'flonetic.app', 'flonetic.local'],
      proxy: {
        '/api': {
          target: env.FLONETIC_API_PROXY_TARGET || 'http://127.0.0.1:8001',
          changeOrigin: true,
        },
      },
    },
  };
});
