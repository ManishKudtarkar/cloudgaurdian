/**
 * CloudGuardian AI - Auth Hook
 * Manages JWT token state, login, logout.
 */

import { useState, useCallback } from 'react';
import { authApi } from '../services/api';

interface User {
  id: string;
  name: string;
  email: string;
  role: string;
}

interface AuthState {
  user: User | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  error: string | null;
}

export const useAuth = () => {
  const [state, setState] = useState<AuthState>({
    user: null,
    isAuthenticated: !!localStorage.getItem('cloudguardian_token'),
    isLoading: false,
    error: null,
  });

  const login = useCallback(async (email: string, password: string) => {
    setState((s) => ({ ...s, isLoading: true, error: null }));
    try {
      const response = await authApi.login(email, password);
      const { access_token } = response.data;
      localStorage.setItem('cloudguardian_token', access_token);

      // Fetch user profile
      const meResponse = await authApi.me();
      setState({
        user: meResponse.data,
        isAuthenticated: true,
        isLoading: false,
        error: null,
      });
      return true;
    } catch (err: any) {
      const errorMessage = err.response?.data?.detail || 'Login failed. Check your credentials.';
      setState((s) => ({ ...s, isLoading: false, error: errorMessage }));
      return false;
    }
  }, []);

  const logout = useCallback(() => {
    localStorage.removeItem('cloudguardian_token');
    setState({ user: null, isAuthenticated: false, isLoading: false, error: null });
  }, []);

  return { ...state, login, logout };
};
