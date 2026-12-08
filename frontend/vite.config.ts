/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { fileURLToPath, URL } from 'node:url';
import { defineConfig, loadEnv } from 'vite';

// Flask serves the production build at /app/ from the same origin (see
// docs/adr/0002-react-frontend.md). In development, Vite proxies the API and the
// classic pages' static files to a running Flask server.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  const backend = env.AARVI_BACKEND_URL || 'http://127.0.0.1:5000';

  return {
    base: '/app/',
    plugins: [react(), tailwindcss()],
    resolve: {
      alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
    },
    server: {
      port: 5173,
      strictPort: true,
      proxy: {
        '/api': { target: backend, changeOrigin: false },
        '/static': { target: backend, changeOrigin: false },
      },
    },
    build: {
      outDir: 'dist',
      emptyOutDir: true,
      sourcemap: false,
      // Fonts and images stay as files: the CSP allows data: only for img and font.
      assetsInlineLimit: 0,
      // Framework code changes rarely; separate chunks stay cached across app releases.
      rolldownOptions: {
        output: {
          codeSplitting: {
            groups: [
              {
                name: 'react',
                test: /node_modules[\\/](react|react-dom|scheduler|react-router)[\\/]/,
                priority: 20,
              },
              // Icons (Phosphor ships every weight per icon) change with the UI, not with the framework.
              { name: 'icons', test: /node_modules[\\/]@phosphor-icons[\\/]/, priority: 15 },
              // Form libraries stay out: they load with the sign-in dialog, on demand.
              { name: 'vendor', test: /node_modules[\\/](?!react-hook-form|@hookform)/, priority: 10 },
            ],
          },
        },
      },
    },
    test: {
      environment: 'jsdom',
      setupFiles: ['./src/test/setup.ts'],
      include: ['src/**/*.test.{ts,tsx}'],
      css: false,
      restoreMocks: true,
    },
  };
});
