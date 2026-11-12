import { apiClient } from './client';
import type { LoginCredentials, TokenResponse, UserProfile } from '../types/auth';

export async function loginRequest(credentials: LoginCredentials): Promise<TokenResponse> {
  const response = await apiClient.post<TokenResponse>('/api/v1/auth/login', credentials);
  return response.data;
}

export async function logoutRequest(): Promise<void> {
  await apiClient.post('/api/v1/auth/logout');
}

export async function fetchCurrentUser(): Promise<UserProfile> {
  const response = await apiClient.get<UserProfile>('/api/v1/auth/me');
  return response.data;
}
