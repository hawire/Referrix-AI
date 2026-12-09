import axios from 'axios';

interface ValidationErrorItem {
  loc?: Array<string | number>;
  msg?: string;
}

export function extractApiErrorMessage(error: unknown, fallback: string): string {
  if (axios.isAxiosError(error)) {
    const status = error.response?.status;
    const detail = (error.response?.data as { detail?: unknown } | undefined)?.detail;

    if (typeof detail === 'string' && detail.trim()) {
      return detail;
    }

    if (Array.isArray(detail) && detail.length > 0) {
      const messages = detail
        .map((item) => {
          if (typeof item === 'object' && item !== null) {
            const typed = item as ValidationErrorItem;
            const field =
              Array.isArray(typed.loc) && typed.loc.length > 1
                ? String(typed.loc[typed.loc.length - 1])
                : null;
            if (typed.msg) {
              return field ? `${field}: ${typed.msg}` : typed.msg;
            }
          }
          return null;
        })
        .filter((msg): msg is string => Boolean(msg));
      if (messages.length > 0) {
        return messages.join(' ');
      }
    }

    if (status === 403) {
      return 'You do not have Super Admin permission to perform this action.';
    }
    if (status === 404) {
      return 'The requested record could not be found.';
    }
    if (status && status >= 500) {
      return 'The server encountered an unexpected error. Please try again.';
    }
    if (!error.response) {
      return 'Unable to reach the Referrix AI server. Check your network connection.';
    }
  }

  if (error instanceof Error && error.message.trim()) {
    return error.message;
  }

  return fallback;
}
