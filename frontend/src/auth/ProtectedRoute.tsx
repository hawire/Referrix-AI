import type { ReactNode } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';
import { RefreshCw, ShieldAlert } from 'lucide-react';
import type { UserRole } from '../types/auth';
import { getDefaultRouteForRole, useAuth } from './AuthContext';

interface ProtectedRouteProps {
  children: ReactNode;
  allowedRoles?: UserRole[];
}

export function ProtectedRoute({ children, allowedRoles }: ProtectedRouteProps) {
  const { isAuthenticated, isLoading, user } = useAuth();
  const location = useLocation();

  if (isLoading) {
    return (
      <div
        role="status"
        aria-live="polite"
        className="flex min-h-[50vh] items-center justify-center p-8 text-sm text-slate-600"
      >
        <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white px-5 py-4 shadow-sm">
          <RefreshCw className="h-4 w-4 animate-spin text-clinical-700" aria-hidden="true" />
          <span>Verifying active session...</span>
        </div>
      </div>
    );
  }

  if (!isAuthenticated || !user) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (allowedRoles && !allowedRoles.includes(user.role)) {
    const homeRoute = getDefaultRouteForRole(user.role);
    return (
      <div className="mx-auto max-w-lg py-10">
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-white p-6 text-center shadow-sm"
        >
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-rose-50 text-rose-600">
            <ShieldAlert className="h-6 w-6" aria-hidden="true" />
          </div>
          <h1 className="mt-4 text-lg font-semibold text-slate-900">Access Restricted</h1>
          <p className="mt-1 text-sm text-slate-600">
            Your account role does not have permission to view this section.
          </p>
          <Link
            to={homeRoute}
            className="mt-5 inline-flex items-center justify-center rounded-lg bg-clinical-700 px-4 py-2 text-sm font-medium text-white hover:bg-clinical-800"
          >
            Return to Your Workspace
          </Link>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
