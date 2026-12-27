import { QueryClient } from '@tanstack/react-query';

export const createQueryClient = () =>
  new QueryClient({
    // The backend is local and fast; refetch on focus would only add noise while editing.
    defaultOptions: { queries: { refetchOnWindowFocus: false } },
  });
