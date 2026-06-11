import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import fs from 'node:fs';

const https =
  process.env.FLONETIC_TLS_KEY && process.env.FLONETIC_TLS_CERT
    ? {
        key: fs.readFileSync(process.env.FLONETIC_TLS_KEY),
        cert: fs.readFileSync(process.env.FLONETIC_TLS_CERT),
      }
    : undefined;

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    https,
    allowedHosts: ['flonetic.app', 'flonetic.local'],
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8011',
        changeOrigin: true,
      },
    },
  },
});
