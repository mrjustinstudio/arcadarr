import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig({
  plugins: [react(), tailwindcss()],
  test: {
    environment: 'jsdom',
    globals: true,
    // e2e/ is Playwright's territory; vitest skips it.
    exclude: ['node_modules', 'dist', 'e2e/**'],
  },
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://localhost:6502',
      '/ws': { target: 'ws://localhost:6502', ws: true },
    },
  },
  // Relative asset paths, so the built app works under a URL base
  // (e.g. /arcadarr). The server fills the base into index.html.
  base: './',
  build: {
    outDir: '../backend/arcadarr/static',
    emptyOutDir: true,
  },
});
