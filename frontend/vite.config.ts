import { tanstackRouter } from '@tanstack/router-plugin/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  // The router plugin generates src/routeTree.gen.ts from src/routes; it must run before React's.
  // Routes load lazily in the browser; tests load them eagerly, so no test waits on a chunk.
  plugins: [tanstackRouter({ target: 'react', autoCodeSplitting: !process.env.VITEST }), react()],
  resolve: {
    // Imports such as 'app/agents' resolve from src/, matching tsconfig's baseUrl.
    alias: {
      app: '/src/app',
      client: '/src/client',
      'shared-theme': '/src/shared-theme',
      tests: '/src/tests',
    },
  },
  server: { port: 5173 },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['src/tests/setup.ts'],
  },
});
