import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, getDefaultRouteForRole, useAuth } from './auth/AuthContext';
import { ProtectedRoute } from './auth/ProtectedRoute';
import { AppShell } from './components/layout/AppShell';
import { LoginPage } from './pages/LoginPage';
import { NotificationsPage } from './pages/NotificationsPage';
import { SystemStatusPage } from './pages/SystemStatusPage';
import { AdminActivityPage } from './pages/admin/AdminPlaceholders';
import { HospitalDetailPage } from './pages/admin/HospitalDetailPage';
import { HospitalsManagementPage } from './pages/admin/HospitalsManagementPage';
import { LiaisonDetailPage } from './pages/admin/LiaisonDetailPage';
import { LiaisonsManagementPage } from './pages/admin/LiaisonsManagementPage';
import { SuperAdminDashboardPage } from './pages/admin/SuperAdminDashboardPage';
import { ReceivingAssistantPage } from './pages/receiving/ReceivingAssistantPage';
import { ReceivingDashboardPage } from './pages/receiving/ReceivingDashboardPage';
import { ReceivingResourcesPage } from './pages/receiving/ReceivingResourcesPage';
import { ReferralDetailPage } from './pages/referrals/ReferralDetailPage';
import { ReferralsListPage } from './pages/referrals/ReferralsListPage';
import { CreateReferralPage } from './pages/referring/CreateReferralPage';
import { ReferringAssistantPage } from './pages/referring/ReferringAssistantPage';
import { ReferringDashboardPage } from './pages/referring/ReferringDashboardPage';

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
              <HospitalsManagementPage initialTab="hospitals" />
            </AppShell>
          </ProtectedRoute>
        }
      />
      <Route
        path="/admin/hospitals/:hospitalId"
        element={
          <ProtectedRoute allowedRoles={['SUPER_ADMIN']}>
            <AppShell>
              <HospitalDetailPage />
            </AppShell>
          </ProtectedRoute>
        }
      />
      <Route
        path="/admin/specialties"
        element={
          <ProtectedRoute allowedRoles={['SUPER_ADMIN']}>
            <AppShell>
              <HospitalsManagementPage initialTab="specialties" />
            </AppShell>
          </ProtectedRoute>
        }
      />
      <Route
        path="/admin/liaisons"
        element={
          <ProtectedRoute allowedRoles={['SUPER_ADMIN']}>
            <AppShell>
              <LiaisonsManagementPage />
            </AppShell>
          </ProtectedRoute>
        }
      />
      <Route
        path="/admin/liaisons/:userId"
        element={
          <ProtectedRoute allowedRoles={['SUPER_ADMIN']}>
            <AppShell>
              <LiaisonDetailPage />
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
              <ReferringDashboardPage />
            </AppShell>
          </ProtectedRoute>
        }
      />
      <Route
        path="/referring/create"
        element={
          <ProtectedRoute allowedRoles={['REFERRING_LIAISON']}>
            <AppShell>
              <CreateReferralPage />
            </AppShell>
          </ProtectedRoute>
        }
      />
      <Route
        path="/referring/assistant"
        element={
          <ProtectedRoute allowedRoles={['REFERRING_LIAISON']}>
            <AppShell>
              <ReferringAssistantPage />
            </AppShell>
          </ProtectedRoute>
        }
      />
      <Route
        path="/referring/referrals"
        element={
          <ProtectedRoute allowedRoles={['REFERRING_LIAISON']}>
            <AppShell>
              <ReferralsListPage mode="referring" />
            </AppShell>
          </ProtectedRoute>
        }
      />
      <Route
        path="/receiving"
        element={
          <ProtectedRoute allowedRoles={['RECEIVING_LIAISON']}>
            <AppShell>
              <ReceivingDashboardPage />
            </AppShell>
          </ProtectedRoute>
        }
      />
      <Route
        path="/receiving/assistant"
        element={
          <ProtectedRoute allowedRoles={['RECEIVING_LIAISON']}>
            <AppShell>
              <ReceivingAssistantPage />
            </AppShell>
          </ProtectedRoute>
        }
      />
      <Route
        path="/receiving/referrals"
        element={
          <ProtectedRoute allowedRoles={['RECEIVING_LIAISON']}>
            <AppShell>
              <ReferralsListPage mode="receiving" />
            </AppShell>
          </ProtectedRoute>
        }
      />
      <Route
        path="/receiving/resources"
        element={
          <ProtectedRoute allowedRoles={['RECEIVING_LIAISON']}>
            <AppShell>
              <ReceivingResourcesPage />
            </AppShell>
          </ProtectedRoute>
        }
      />
      <Route
        path="/referrals/:referralId"
        element={
          <ProtectedRoute allowedRoles={['REFERRING_LIAISON', 'RECEIVING_LIAISON']}>
            <AppShell>
              <ReferralDetailPage />
            </AppShell>
          </ProtectedRoute>
        }
      />
      <Route
        path="/notifications"
        element={
          <ProtectedRoute
            allowedRoles={['SUPER_ADMIN', 'REFERRING_LIAISON', 'RECEIVING_LIAISON']}
          >
            <AppShell>
              <NotificationsPage />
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
