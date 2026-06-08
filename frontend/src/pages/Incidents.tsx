/**
 * CloudGuardian AI - Incidents Page
 */

import React, { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle, Clock, Search, X } from 'lucide-react';
import { incidentsApi, aiApi } from '../services/api';
import toast from 'react-hot-toast';

const SEVERITY_BADGE: Record<string, string> = {
  critical: 'bg-red-500/20 text-red-400 border border-red-500/30',
  high: 'bg-orange-500/20 text-orange-400 border border-orange-500/30',
  medium: 'bg-yellow-500/20 text-yellow-400 border border-yellow-500/30',
  low: 'bg-green-500/20 text-green-400 border border-green-500/30',
};

const STATUS_BADGE: Record<string, string> = {
  open: 'bg-red-500/20 text-red-400',
  investigating: 'bg-blue-500/20 text-blue-400',
  remediating: 'bg-purple-500/20 text-purple-400',
  resolved: 'bg-green-500/20 text-green-400',
  closed: 'bg-gray-500/20 text-gray-400',
};

export const Incidents: React.FC = () => {
  const queryClient = useQueryClient();
  const [statusFilter, setStatusFilter] = useState('open');
  const [severityFilter, setSeverityFilter] = useState('');
  const [selectedIncident, setSelectedIncident] = useState<string | null>(null);

  const { data: incidents = [], isLoading } = useQuery({
    queryKey: ['incidents', statusFilter, severityFilter],
    queryFn: () =>
      incidentsApi
        .list({ status: statusFilter || undefined, severity: severityFilter || undefined })
        .then((r) => r.data),
    refetchInterval: 30_000,
  });

  const { data: rca, isLoading: rcaLoading } = useQuery({
    queryKey: ['rca', selectedIncident],
    queryFn: () => aiApi.generateRca(selectedIncident!).then((r) => r.data),
    enabled: !!selectedIncident,
  });

  const closeMutation = useMutation({
    mutationFn: (id: string) => incidentsApi.close(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['incidents'] });
      toast.success('Incident closed');
    },
    onError: () => toast.error('Failed to close incident'),
  });

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-white">Incidents</h1>
        <div className="flex gap-3">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="bg-gray-700 text-gray-200 text-sm rounded-lg px-3 py-2 border border-gray-600"
          >
            <option value="">All Status</option>
            <option value="open">Open</option>
            <option value="investigating">Investigating</option>
            <option value="remediating">Remediating</option>
            <option value="resolved">Resolved</option>
          </select>
          <select
            value={severityFilter}
            onChange={(e) => setSeverityFilter(e.target.value)}
            className="bg-gray-700 text-gray-200 text-sm rounded-lg px-3 py-2 border border-gray-600"
          >
            <option value="">All Severity</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
        </div>
      </div>

      {isLoading ? (
        <div className="space-y-3">
          {[...Array(5)].map((_, i) => (
            <div key={i} className="h-16 bg-gray-800 border border-gray-700 rounded-xl animate-pulse" />
          ))}
        </div>
      ) : incidents.length === 0 ? (
        <div className="text-center py-16 text-gray-500">
          <CheckCircle size={40} className="mx-auto mb-3 text-green-500" />
          <p>No incidents found</p>
        </div>
      ) : (
        <div className="space-y-3">
          {incidents.map((inc: any) => (
            <div
              key={inc.incident_id}
              className="bg-gray-800 border border-gray-700 rounded-xl p-4 cursor-pointer hover:border-blue-500 transition-colors"
              onClick={() => setSelectedIncident(inc.incident_id)}
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <AlertTriangle size={16} className="text-red-400 flex-shrink-0" />
                  <div>
                    <p className="text-white font-medium">{inc.title || inc.incident_id}</p>
                    <p className="text-gray-400 text-xs mt-0.5">{inc.service} · {inc.created_at}</p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <span className={`text-xs px-2 py-1 rounded-full ${SEVERITY_BADGE[inc.severity] ?? ''}`}>
                    {inc.severity}
                  </span>
                  <span className={`text-xs px-2 py-1 rounded-full ${STATUS_BADGE[inc.status] ?? ''}`}>
                    {inc.status}
                  </span>
                  {inc.status !== 'closed' && (
                    <button
                      onClick={(e) => { e.stopPropagation(); closeMutation.mutate(inc.incident_id); }}
                      className="text-gray-400 hover:text-white p-1 rounded"
                    >
                      <X size={14} />
                    </button>
                  )}
                </div>
              </div>

              {/* RCA Panel */}
              {selectedIncident === inc.incident_id && (
                <div className="mt-4 pt-4 border-t border-gray-700 space-y-2" onClick={(e) => e.stopPropagation()}>
                  <p className="text-sm font-medium text-gray-300">AI Root Cause Analysis</p>
                  {rcaLoading ? (
                    <p className="text-sm text-gray-500 animate-pulse">Analysing...</p>
                  ) : rca ? (
                    <>
                      <p className="text-sm text-gray-200">
                        <span className="text-red-400">Root Cause: </span>{rca.root_cause}
                      </p>
                      <p className="text-sm text-gray-200">
                        <span className="text-green-400">Recommendation: </span>{rca.recommendation}
                      </p>
                      <p className="text-xs text-gray-500">
                        Confidence: {Math.round((rca.confidence ?? 0) * 100)}%
                      </p>
                    </>
                  ) : null}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

export default Incidents;
