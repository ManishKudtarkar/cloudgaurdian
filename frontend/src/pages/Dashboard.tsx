/**
 * CloudGuardian AI - Main Dashboard Page
 * Displays system overview: incidents, service health, anomalies, automated fixes.
 */

import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle, Activity, Zap, TrendingUp, Shield } from 'lucide-react';
import { dashboardApi, monitoringApi } from '../services/api';

interface OverviewStats {
  active_incidents: number;
  healthy_services: number;
  anomalies_detected_today: number;
  automated_fixes: number;
}

interface ServiceHealth {
  service: string;
  status: 'healthy' | 'degraded' | 'down';
}

const STATUS_COLORS: Record<string, string> = {
  healthy: 'text-green-400 bg-green-400/10',
  degraded: 'text-yellow-400 bg-yellow-400/10',
  down: 'text-red-400 bg-red-400/10',
};

const StatCard: React.FC<{
  title: string;
  value: number | string;
  icon: React.ReactNode;
  color: string;
  subtitle?: string;
}> = ({ title, value, icon, color, subtitle }) => (
  <div className="bg-gray-800 border border-gray-700 rounded-xl p-6 flex items-start gap-4">
    <div className={`p-3 rounded-lg ${color}`}>{icon}</div>
    <div>
      <p className="text-sm text-gray-400">{title}</p>
      <p className="text-3xl font-bold text-white mt-1">{value}</p>
      {subtitle && <p className="text-xs text-gray-500 mt-1">{subtitle}</p>}
    </div>
  </div>
);

export const Dashboard: React.FC = () => {
  const { data: overview, isLoading: overviewLoading } = useQuery<OverviewStats>({
    queryKey: ['dashboard-overview'],
    queryFn: () => dashboardApi.overview().then((r) => r.data),
    refetchInterval: 30_000,
  });

  const { data: servicesData, isLoading: servicesLoading } = useQuery<ServiceHealth[]>({
    queryKey: ['monitoring-services'],
    queryFn: () => monitoringApi.services().then((r) => r.data),
    refetchInterval: 15_000,
  });

  return (
    <div className="p-6 space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white">CloudGuardian AI</h1>
          <p className="text-gray-400 text-sm mt-1">Autonomous Cloud Operations Platform</p>
        </div>
        <div className="flex items-center gap-2 text-green-400 text-sm">
          <span className="w-2 h-2 rounded-full bg-green-400 animate-pulse" />
          All systems operational
        </div>
      </div>

      {/* Stats Grid */}
      {overviewLoading ? (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {[...Array(4)].map((_, i) => (
            <div key={i} className="bg-gray-800 border border-gray-700 rounded-xl p-6 animate-pulse h-32" />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <StatCard
            title="Active Incidents"
            value={overview?.active_incidents ?? 0}
            icon={<AlertTriangle size={20} />}
            color={overview?.active_incidents ? 'bg-red-500/20 text-red-400' : 'bg-green-500/20 text-green-400'}
            subtitle="Requires attention"
          />
          <StatCard
            title="Healthy Services"
            value={overview?.healthy_services ?? 0}
            icon={<CheckCircle size={20} />}
            color="bg-green-500/20 text-green-400"
            subtitle="of total registered"
          />
          <StatCard
            title="Anomalies Today"
            value={overview?.anomalies_detected_today ?? 0}
            icon={<Activity size={20} />}
            color="bg-blue-500/20 text-blue-400"
            subtitle="Detected by ML models"
          />
          <StatCard
            title="Auto-Fixed"
            value={overview?.automated_fixes ?? 0}
            icon={<Zap size={20} />}
            color="bg-purple-500/20 text-purple-400"
            subtitle="Resolved automatically"
          />
        </div>
      )}

      {/* Service Health */}
      <div className="bg-gray-800 border border-gray-700 rounded-xl p-6">
        <div className="flex items-center gap-2 mb-4">
          <Shield size={18} className="text-blue-400" />
          <h2 className="text-lg font-semibold text-white">Service Health</h2>
        </div>

        {servicesLoading ? (
          <div className="space-y-3">
            {[...Array(6)].map((_, i) => (
              <div key={i} className="h-10 bg-gray-700 rounded animate-pulse" />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {(servicesData ?? []).map((svc) => (
              <div
                key={svc.service}
                className="flex items-center justify-between bg-gray-750 border border-gray-700 rounded-lg px-4 py-3"
              >
                <span className="text-gray-200 text-sm font-medium">{svc.service}</span>
                <span className={`text-xs font-medium px-2 py-1 rounded-full ${STATUS_COLORS[svc.status] ?? STATUS_COLORS.healthy}`}>
                  {svc.status}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Quick Links */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <a href="/incidents" className="bg-gray-800 border border-gray-700 rounded-xl p-5 hover:border-blue-500 transition-colors group">
          <AlertTriangle size={24} className="text-red-400 mb-3" />
          <h3 className="text-white font-semibold group-hover:text-blue-400">Incidents</h3>
          <p className="text-gray-400 text-sm mt-1">View and manage active incidents</p>
        </a>
        <a href="/copilot" className="bg-gray-800 border border-gray-700 rounded-xl p-5 hover:border-blue-500 transition-colors group">
          <TrendingUp size={24} className="text-purple-400 mb-3" />
          <h3 className="text-white font-semibold group-hover:text-blue-400">AI Copilot</h3>
          <p className="text-gray-400 text-sm mt-1">Chat with your infrastructure AI</p>
        </a>
        <a href="/finops" className="bg-gray-800 border border-gray-700 rounded-xl p-5 hover:border-blue-500 transition-colors group">
          <Zap size={24} className="text-green-400 mb-3" />
          <h3 className="text-white font-semibold group-hover:text-blue-400">FinOps</h3>
          <p className="text-gray-400 text-sm mt-1">Cloud cost optimisation insights</p>
        </a>
      </div>
    </div>
  );
};

export default Dashboard;
