const TOKEN_STORAGE_KEY = 'referrix_access_token';

export function getStoredToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string): void {
  try {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } catch {
    // Ignore storage quota or SSR errors gracefully
  }
}

export function clearStoredToken(): void {
  try {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // Ignore storage errors gracefully
  }
}

export function getTokenExpirationMs(token: string): number | null {
  try {
    const parts = token.split('.');
    if (parts.length !== 3) {
      return null;
    }
    const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/');
    const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), '=');
    const decoded = JSON.parse(window.atob(padded)) as { exp?: unknown };
    if (typeof decoded.exp !== 'number') {
      return null;
    }
    return decoded.exp * 1000;
  } catch {
    return null;
  }
}

export function isTokenExpired(token: string, clockSkewMs = 5000): boolean {
  const expMs = getTokenExpirationMs(token);
  if (expMs === null) {
    return true;
  }
  return Date.now() >= expMs - clockSkewMs;
}
