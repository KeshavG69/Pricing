import apiClient from './client';

// A key another application (Collecct) uses to act for this user in this organization.
export interface ApiKey {
  id: string;
  name: string;
  hint: string; // first and last characters only: the key itself is shown once, at creation
  created_at: string;
  last_used_at: string | null;
}

export const apiKeysApi = {
  list: async (): Promise<ApiKey[]> => {
    const response = await apiClient.get<{ keys: ApiKey[] }>('/api-keys');
    return response.data.keys;
  },
  // The returned `key` is the only time the key can be read.
  create: async (name: string): Promise<ApiKey & { key: string }> => {
    const response = await apiClient.post<ApiKey & { key: string }>('/api-keys', { name });
    return response.data;
  },
  revoke: async (id: string): Promise<void> => {
    await apiClient.delete(`/api-keys/${id}`);
  },
};
