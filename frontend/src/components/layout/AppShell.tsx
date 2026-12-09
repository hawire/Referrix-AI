import { useState, type ReactNode } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import {
  Activity,
  Bell,
  BotMessageSquare,
  Building2,
  ClipboardCheck,
  ClipboardList,
  Database,
  FilePlus2,
  History,
  LayoutDashboard,
  LogIn,
  LogOut,
  Menu,
  ShieldCheck,
  Stethoscope,
  Users,
  X,
} from 'lucide-react';
import { useAuth } from '../../auth/AuthContext';
import type { UserRole } from '../../types/auth';

interface AppShellProps {
  children: ReactNode;
}

interface NavItem {
  label: string;
  to: string;
  icon: typeof Activity;
  phaseLabel?: string;
  disabled?: boolean;
  end?: boolean;
}

const ROLE_LABELS: Record<UserRole, string> = {
  SUPER_ADMIN: 'Super Admin',
  REFERRING_LIAISON: 'Referring Liaison',
  RECEIVING_LIAISON: 'Receiving Liaison',
};

function getNavItemsForRole(role: UserRole | null): NavItem[] {
  if (role === 'SUPER_ADMIN') {
    return [
      { label: 'Network Overview', to: '/admin', icon: LayoutDashboard, end: true },
      { label: 'Hospital Management', to: '/admin/hospitals', icon: Building2 },
      { label: 'Specialty Catalog', to: '/admin/specialties', icon: Stethoscope },
      { label: 'Liaison Management', to: '/admin/liaisons', icon: Users },
      { label: 'System Activity', to: '/admin/activity', icon: History },
      { label: 'Notifications', to: '/notifications', icon: Bell },
      { label: 'System Health', to: '/health', icon: Activity },
    ];
  }
  if (role === 'REFERRING_LIAISON') {
    return [
      { label: 'Referring Dashboard', to: '/referring', icon: LayoutDashboard, end: true },
      { label: 'Create Referral', to: '/referring/create', icon: FilePlus2 },
      {
        label: 'AI Referral Assistant',
        to: '/referring/assistant',
        icon: BotMessageSquare,
        phaseLabel: 'Optional',
      },
      { label: 'Outgoing Referrals', to: '/referring/referrals', icon: ClipboardList },
      { label: 'Notifications', to: '/notifications', icon: Bell },
      { label: 'System Health', to: '/health', icon: Activity },
    ];
  }
  if (role === 'RECEIVING_LIAISON') {
    return [
      { label: 'Receiving Dashboard', to: '/receiving', icon: ClipboardCheck, end: true },
      {
        label: 'AI Intake Assistant',
        to: '/receiving/assistant',
        icon: BotMessageSquare,
      },
      { label: 'Incoming Referrals', to: '/receiving/referrals', icon: ClipboardList },
      { label: 'Hospital Resources', to: '/receiving/resources', icon: Database },
      { label: 'Notifications', to: '/notifications', icon: Bell },
      { label: 'System Health', to: '/health', icon: Activity },
    ];
  }

  return [
    { label: 'System Health', to: '/health', icon: Activity },
    { label: 'Portal Sign In', to: '/login', icon: LogIn },
  ];
}

export function AppShell({ children }: AppShellProps) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const { user, isAuthenticated, logout } = useAuth();
  const navigate = useNavigate();

  const navItems = getNavItemsForRole(user?.role ?? null);

  const handleLogout = async () => {
    setMobileMenuOpen(false);
    await logout();
    navigate('/login', { replace: true });
  };

  const renderNavLinks = () => (
    <ul className="space-y-1.5">
      {navItems.map((item) => {
        const Icon = item.icon;
        if (item.disabled) {
          return (
            <li key={item.label}>
              <span
                aria-disabled="true"
                className="flex items-center justify-between rounded-lg px-3 py-2.5 text-sm font-medium text-slate-400"
              >
                <span className="flex items-center gap-3">
                  <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{item.label}</span>
                </span>
                {item.phaseLabel && (
                  <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-500">
                    {item.phaseLabel}
                  </span>
                )}
              </span>
            </li>
          );
        }

        return (
          <li key={item.label}>
            <NavLink
              to={item.to}
              end={item.end}
              onClick={() => setMobileMenuOpen(false)}
              className={({ isActive }) =>
                `flex items-center justify-between rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-clinical-50 text-clinical-800 ring-1 ring-clinical-600/20'
                    : 'text-slate-700 hover:bg-slate-100'
                }`
              }
            >
              <span className="flex items-center gap-3">
                <Icon className="h-4 w-4 shrink-0 text-clinical-700" aria-hidden="true" />
                <span>{item.label}</span>
              </span>
              {item.phaseLabel && (
                <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-500">
                  {item.phaseLabel}
                </span>
              )}
            </NavLink>
          </li>
        );
      })}
    </ul>
  );

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen((prev) => !prev)}
              className="inline-flex items-center justify-center rounded-lg p-2 text-slate-600 hover:bg-slate-100 focus:outline-none focus:ring-2 focus:ring-clinical-600 lg:hidden"
              aria-label={mobileMenuOpen ? 'Close navigation menu' : 'Open navigation menu'}
              aria-expanded={mobileMenuOpen}
            >
              {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-clinical-700 text-white shadow-sm">
              <Activity className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <p className="text-base font-semibold tracking-tight text-slate-900">Referrix AI</p>
              <p className="hidden text-xs text-slate-500 sm:block">
                Multi-Hospital Referral Coordination
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {isAuthenticated && user ? (
              <>
                <div className="hidden text-right sm:block">
                  <p className="text-sm font-semibold text-slate-900">{user.full_name}</p>
                  <p className="text-xs text-slate-500">
                    {ROLE_LABELS[user.role]}
                    {user.primary_hospital ? ` · ${user.primary_hospital.code}` : ''}
                  </p>
                </div>
                <span className="inline-flex items-center gap-1.5 rounded-full border border-clinical-600/20 bg-clinical-50 px-2.5 py-1 text-xs font-medium text-clinical-800 sm:hidden">
                  <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                  {ROLE_LABELS[user.role]}
                </span>
                <button
                  type="button"
                  onClick={() => void handleLogout()}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 shadow-sm transition-colors hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-clinical-600"
                >
                  <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Sign Out</span>
                </button>
              </>
            ) : (
              <Link
                to="/login"
                className="inline-flex items-center gap-1.5 rounded-lg bg-clinical-700 px-3.5 py-1.5 text-xs font-semibold text-white shadow-sm transition-colors hover:bg-clinical-800"
              >
                <LogIn className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Sign In</span>
              </Link>
            )}
          </div>
        </div>
      </header>

      <div className="mx-auto flex max-w-7xl gap-6 px-4 py-6 sm:px-6 lg:px-8">
        <aside className="hidden w-64 shrink-0 lg:block" aria-label="Primary navigation">
          <nav className="rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
            <p className="mb-2 px-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
              {user ? ROLE_LABELS[user.role] : 'Platform Navigation'}
            </p>
            {renderNavLinks()}
          </nav>
        </aside>

        {mobileMenuOpen && (
          <div className="fixed inset-0 top-16 z-20 bg-slate-900/30 lg:hidden">
            <nav
              aria-label="Mobile navigation"
              className="h-full w-72 border-r border-slate-200 bg-white p-4 shadow-xl"
            >
              <p className="mb-2 px-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
                {user ? ROLE_LABELS[user.role] : 'Platform Navigation'}
              </p>
              {renderNavLinks()}
            </nav>
          </div>
        )}

        <main className="min-w-0 flex-1">{children}</main>
      </div>
    </div>
  );
}
