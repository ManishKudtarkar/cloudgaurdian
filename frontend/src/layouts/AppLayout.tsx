/**
 * CloudGuardian AI - App Layout
 * Sidebar navigation + main content area.
 */

import React from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import {
  LayoutDashboard, AlertTriangle, Activity, Bot,
  DollarSign, Settings, Bell, LogOut, Shield,
} from 'lucide-react';

const NAV_ITEMS = [
  { to: '/', icon: LayoutDashboard, label: 'Dashboard', end: true },
  { to: '/incidents', icon: AlertTriangle, label: 'Incidents' },
  { to: '/monitoring', icon: Activity, label: 'Monitoring' },
  { to: '/copilot', icon: Bot, label: 'AI Copilot' },
  { to: '/finops', icon: DollarSign, label: 'FinOps' },
  { to: '/settings', icon: Settings, label: 'Settings' },
];

export const AppLayout: React.FC = () => {
  const handleLogout = () => {
    localStorage.removeItem('cloudguardian_token');
    window.location.href = '/login';
  };

  return (
    <div className="flex h-screen bg-gray-900 text-gray-100">
      {/* Sidebar */}
      <aside className="w-60 flex-shrink-0 bg-gray-950 border-r border-gray-800 flex flex-col">
        {/* Logo */}
        <div className="h-16 flex items-center gap-2.5 px-5 border-b border-gray-800">
          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-blue-500 to-purple-600 flex items-center justify-center">
            <Shield size={16} className="text-white" />
          </div>
          <div>
            <p className="text-sm font-bold text-white leading-tight">CloudGuardian</p>
            <p className="text-xs text-gray-500">AI Ops Platform</p>
          </div>
        </div>

        {/* Navigation */}
        <nav className="flex-1 p-3 space-y-1">
          {NAV_ITEMS.map(({ to, icon: Icon, label, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm transition-colors ${
                  isActive
                    ? 'bg-blue-600/20 text-blue-400 font-medium'
                    : 'text-gray-400 hover:text-gray-200 hover:bg-gray-800'
                }`
              }
            >
              <Icon size={17} />
              {label}
            </NavLink>
          ))}
        </nav>

        {/* Bottom */}
        <div className="p-3 border-t border-gray-800 space-y-1">
          <button className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm text-gray-400 hover:text-gray-200 hover:bg-gray-800 transition-colors">
            <Bell size={17} />
            Notifications
          </button>
          <button
            onClick={handleLogout}
            className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm text-gray-400 hover:text-red-400 hover:bg-red-400/10 transition-colors"
          >
            <LogOut size={17} />
            Sign out
          </button>
        </div>
      </aside>

      {/* Main content */}
      <main className="flex-1 overflow-y-auto">
        <Outlet />
      </main>
    </div>
  );
};

export default AppLayout;
