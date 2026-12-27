// Generates the API client in src/client from the backend's OpenAPI description.
// The backend must be running: `make run` from the repo root.
import { defineConfig } from '@hey-api/openapi-ts';

export default defineConfig({
  input: 'http://localhost:7860/openapi.json',
  output: 'src/client',
  // Only the editor's routes: the voice runner's own routes (/start, /api/offer,
  // /sessions, ...) share the server but aren't called through this client.
  parser: {
    filters: { operations: { include: ['/^[A-Z]+ /(agents|tools)/'] } },
  },
  plugins: ['@hey-api/client-fetch', '@tanstack/react-query'],
});
