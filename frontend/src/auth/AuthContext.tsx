import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { fetchCurrentUser, loginRequest, logoutRequest } from '../api/auth';
import { registerUnauthorizedHandler } from '../api/client';
import type { LoginCredentials, UserProfile, UserRole } from '../types/auth';
import {
  clearStoredToken,
  getStoredToken,
  getTokenExpirationMs,
  isTokenExpired,
  setStoredToken,
} from './tokenStorage';

interface AuthContextValue {
  user: UserProfile | null;
  token: string | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  sessionNotice: string | null;
  login: (credentials: LoginCredentials) => Promise<UserProfile>;
  logout: () => Promise<void>;
  clearSessionNotice: () => void;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export const LIAISON_ROLES: UserRole[] = ['REFERRING_LIAISON', 'RECEIVING_LIAISON'];

export function isLiaisonRole(role: UserRole | null | undefined): boolean {
  return role === 'REFERRING_LIAISON' || role === 'RECEIVING_LIAISON';
}

export function getDefaultRouteForRole(role: UserRole): string {
  switch (role) {
    case 'SUPER_ADMIN':
      return '/admin';
    case 'REFERRING_LIAISON':
      return '/referring';
    case 'RECEIVING_LIAISON':
      return '/receiving';
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [token, setToken] = useState<string | null>(() => getStoredToken());
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);

  const handleSessionExpired = useCallback((reason?: string) => {
    clearStoredToken();
    setToken(null);
    setUser(null);
    setSessionNotice(reason ?? 'Your session has expired. Please sign in again.');
  }, []);

  useEffect(() => {
    registerUnauthorizedHandler(handleSessionExpired);
    return () => {
      registerUnauthorizedHandler(null);
    };
  }, [handleSessionExpired]);

  useEffect(() => {
    let active = true;

    async function hydrateSession() {
      const existingToken = getStoredToken();
      if (!existingToken) {
        if (active) {
          setUser(null);
          setToken(null);
          setIsLoading(false);
        }
        return;
      }

      if (isTokenExpired(existingToken)) {
        if (active) {
          handleSessionExpired('Your session has expired. Please sign in again.');
          setIsLoading(false);
        }
        return;
      }

      try {
        const profile = await fetchCurrentUser();
        if (active) {
          setToken(existingToken);
          setUser(profile);
        }
      } catch {
        if (active) {
          clearStoredToken();
          setToken(null);
          setUser(null);
        }
      } finally {
        if (active) {
          setIsLoading(false);
        }
      }
    }

    void hydrateSession();
    return () => {
      active = false;
    };
  }, [handleSessionExpired]);

  useEffect(() => {
    if (!token) {
      return;
    }
    const expMs = getTokenExpirationMs(token);
    if (expMs === null) {
      return;
    }
    const remainingMs = expMs - Date.now();
    if (remainingMs <= 0) {
      handleSessionExpired('Your session has expired. Please sign in again.');
      return;
    }

    const timerId = window.setTimeout(() => {
      handleSessionExpired('Your session has expired. Please sign in again.');
    }, remainingMs);

    return () => {
      window.clearTimeout(timerId);
    };
  }, [token, handleSessionExpired]);

  const login = useCallback(async (credentials: LoginCredentials): Promise<UserProfile> => {
    const result = await loginRequest(credentials);
    setStoredToken(result.access_token);
    setToken(result.access_token);
    setUser(result.user);
    setSessionNotice(null);
    return result.user;
  }, []);

  const logout = useCallback(async () => {
    try {
      if (getStoredToken()) {
        await logoutRequest();
      }
    } catch {
      // Clear local credentials even if server token already expired
    } finally {
      clearStoredToken();
      setToken(null);
      setUser(null);
    }
  }, []);

  const clearSessionNotice = useCallback(() => {
    setSessionNotice(null);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      token,
      isAuthenticated: Boolean(user && token),
      isLoading,
      sessionNotice,
      login,
      logout,
      clearSessionNotice,
    }),
    [user, token, isLoading, sessionNotice, login, logout, clearSessionNotice]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return ctx;
}
