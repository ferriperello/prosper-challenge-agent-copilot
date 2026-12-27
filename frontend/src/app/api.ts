import { client } from 'client/client.gen';

// The backend's address: the voice runner, which also serves the editor's routes.
export const apiUrl = import.meta.env.VITE_API_URL ?? 'http://localhost:7860';

export const configureApi = () => client.setConfig({ baseUrl: apiUrl });
