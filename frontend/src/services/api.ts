/**
 * CloudGuardian AI - API Service
 * Centralised Axios instance with JWT auth, retry logic, and error handling.
 */

import axios, { type AxiosInstance, type AxiosRequestConfig, type AxiosResponse } from 'axios';

const BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';

// Create Axios instance
const api: AxiosInstance = axios.create({
  baseURL: BASE_URL,
  timeout: 30_000,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Request interceptor — attach JWT
api.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('cloudguardian_token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Response interceptor — handle 401
api.interceptors.response.use(
  (response: AxiosResponse) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem('cloudguardian_token');
      window.location.href = '/login';
    }
    return Promise.reject(error);
  }
);

export default api;

// ---------- Auth ----------
export const authApi = {
  login: (email: string, password: string) =>
    api.post('/auth/login', { email, password }),
  me: () => api.get('/auth/me'),
};

// ---------- Dashboard ----------
export const dashboardApi = {
  overview: () => api.get('/dashboard/overview'),
};

// ---------- Incidents ----------
export const incidentsApi = {
  list: (params?: { status?: string; severity?: string }) =>
    api.get('/incidents', { params }),
  get: (id: string) => api.get(`/incidents/${id}`),
  create: (data: { title: string; severity: string; service?: string }) =>
    api.post('/incidents', data),
  close: (id: string) => api.patch(`/incidents/${id}/close`),
};

// ---------- Monitoring ----------
export const monitoringApi = {
  services: () => api.get('/monitoring/services'),
  serviceMetrics: (serviceId: string) =>
    api.get(`/monitoring/services/${serviceId}/metrics`),
};

// ---------- AI / RCA ----------
export const aiApi = {
  generateRca: (incidentId: string) =>
    api.post('/ai/rca', { incident_id: incidentId }),
  incidentSummary: (incidentId: string) =>
    api.get(`/ai/incidents/${incidentId}/summary`),
  copilotChat: (message: string, sessionId?: string) =>
    api.post('/ai/copilot/chat', { message, session_id: sessionId }),
};

// ---------- Remediation ----------
export const remediationApi = {
  suggestions: (incidentId: string) =>
    api.get(`/remediation/${incidentId}/suggestions`),
  execute: (incidentId: string, action: string) =>
    api.post('/remediation/execute', { incident_id: incidentId, action }),
};

// ---------- FinOps ----------
export const finopsApi = {
  costAnalysis: () => api.get('/finops/cost-analysis'),
  recommendations: () => api.get('/finops/recommendations'),
};

// ---------- Telemetry ----------
export const telemetryApi = {
  submitMetric: (data: object) => api.post('/telemetry/metrics', data),
  submitLog: (data: object) => api.post('/telemetry/logs', data),
};
