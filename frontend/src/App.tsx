import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, getDefaultRouteForRole, useAuth } from './auth/AuthContext';
import { ProtectedRoute } from './auth/ProtectedRoute';
import { AppShell } from './components/layout/AppShell';
import { LiaisonPlaceholderPage } from './pages/LiaisonPlaceholderPage';
import { LoginPage } from './pages/LoginPage';
import { SystemStatusPage } from './pages/SystemStatusPage';
import {
  AdminActivityPage,
  HospitalManagementPlaceholderPage,
  LiaisonManagementPlaceholderPage,
} from './pages/admin/AdminPlaceholders';
import { SuperAdminDashboardPage } from './pages/admin/SuperAdminDashboardPage';

function RootRedirect() {
  const { isAuthenticated, isLoading, user } = useAuth();
  if (isLoading) {
    return null;
  }
  if (!isAuthenticated || !user) {
    return <Navigate to="/login" replace />;
  }
  return <Navigate to={getDefaultRouteForRole(user.role)} replace />;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        path="/health"
        element={
          <AppShell>
            <SystemStatusPage />
          </AppShell>
        }
      />

      <Route
        path="/admin"
        element={
          <ProtectedRoute allowedRoles={['SUPER_ADMIN']}>
            <AppShell>
              <SuperAdminDashboardPage />
            </AppShell>
          </ProtectedRoute>
        }
      />
      <Route
        path="/admin/hospitals"
        element={
          <ProtectedRoute allowedRoles={['SUPER_ADMIN']}>
            <AppShell>
              <HospitalManagementPlaceholderPage />
            </AppShell>
          </ProtectedRoute>
        }
      />
      <Route
        path="/admin/liaisons"
        element={
          <ProtectedRoute allowedRoles={['SUPER_ADMIN']}>
            <AppShell>
              <LiaisonManagementPlaceholderPage />
            </AppShell>
          </ProtectedRoute>
        }
      />
      <Route
        path="/admin/activity"
        element={
          <ProtectedRoute allowedRoles={['SUPER_ADMIN']}>
            <AppShell>
              <AdminActivityPage />
            </AppShell>
          </ProtectedRoute>
        }
      />

      <Route
        path="/referring"
        element={
          <ProtectedRoute allowedRoles={['REFERRING_LIAISON']}>
            <AppShell>
              <LiaisonPlaceholderPage mode="referring" />
            </AppShell>
          </ProtectedRoute>
        }
      />
      <Route
        path="/receiving"
        element={
          <ProtectedRoute allowedRoles={['RECEIVING_LIAISON']}>
            <AppShell>
              <LiaisonPlaceholderPage mode="receiving" />
            </AppShell>
          </ProtectedRoute>
        }
      />

      <Route path="/" element={<RootRedirect />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  );
}

export default App;
