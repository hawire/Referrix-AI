import axios from 'axios';
import { clearStoredToken, getStoredToken } from '../auth/tokenStorage';

const baseURL =
  import.meta.env.VITE_API_BASE_URL || (import.meta.env.PROD ? '' : 'http://127.0.0.1:8000');

let unauthorizedHandler: ((reason?: string) => void) | null = null;

export function registerUnauthorizedHandler(handler: ((reason?: string) => void) | null): void {
  unauthorizedHandler = handler;
}

export const apiClient = axios.create({
  baseURL,
  timeout: 10000,
  headers: {
    'Content-Type': 'application/json',
  },
});

apiClient.interceptors.request.use((config) => {
  const token = getStoredToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error?.response?.status;
    const requestUrl = String(error?.config?.url ?? '');
    const isLoginRequest = requestUrl.includes('/auth/login');
    const hadAuthHeader = Boolean(error?.config?.headers?.Authorization);

    if (status === 401 && !isLoginRequest && (getStoredToken() || hadAuthHeader)) {
      clearStoredToken();
      unauthorizedHandler?.('Your session has expired. Please sign in again.');
    }
    return Promise.reject(error);
  }
);
