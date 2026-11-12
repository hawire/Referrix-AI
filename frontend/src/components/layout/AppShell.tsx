import { useState, type ReactNode } from 'react';
import { NavLink } from 'react-router-dom';
import {
  Activity,
  BotMessageSquare,
  Building2,
  ClipboardCheck,
  Menu,
  ShieldCheck,
  X,
} from 'lucide-react';

interface AppShellProps {
  children: ReactNode;
}

interface NavItem {
  label: string;
  to: string;
  icon: typeof Activity;
  phaseLabel?: string;
  disabled?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  {
    label: 'System Health',
    to: '/',
    icon: Activity,
  },
  {
    label: 'AI Referral Assistant',
    to: '#ai-assistant',
    icon: BotMessageSquare,
    phaseLabel: 'Phase 6',
    disabled: true,
  },
  {
    label: 'Hospital Network',
    to: '#hospitals',
    icon: Building2,
    phaseLabel: 'Phase 4',
    disabled: true,
  },
  {
    label: 'Receiving Queue',
    to: '#receiving',
    icon: ClipboardCheck,
    phaseLabel: 'Phase 5',
    disabled: true,
  },
  {
    label: 'Super Admin Governance',
    to: '#admin',
    icon: ShieldCheck,
    phaseLabel: 'Phase 3',
    disabled: true,
  },
];

export function AppShell({ children }: AppShellProps) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const renderNavLinks = () => (
    <ul className="space-y-1.5">
      {NAV_ITEMS.map((item) => {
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
              onClick={() => setMobileMenuOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-clinical-50 text-clinical-800 ring-1 ring-clinical-600/20'
                    : 'text-slate-700 hover:bg-slate-100'
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0 text-clinical-700" aria-hidden="true" />
              <span>{item.label}</span>
            </NavLink>
          </li>
        );
      })}
    </ul>
  );

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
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
              <p className="text-xs text-slate-500">Multi-Hospital Referral Coordination</p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-clinical-600/20 bg-clinical-50 px-3 py-1 text-xs font-medium text-clinical-800">
              <span className="h-2 w-2 rounded-full bg-clinical-600" aria-hidden="true" />
              Phase 1 Shell
            </span>
          </div>
        </div>
      </header>

      <div className="mx-auto flex max-w-7xl gap-6 px-4 py-6 sm:px-6 lg:px-8">
        <aside className="hidden w-64 shrink-0 lg:block" aria-label="Primary navigation">
          <nav className="rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
            <p className="mb-2 px-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
              Platform Modules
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
                Platform Modules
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
