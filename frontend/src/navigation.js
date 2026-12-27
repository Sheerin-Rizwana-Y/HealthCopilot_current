import { canOpenTab } from './permissions.js';

// Only implemented destinations. Future panels add entries here after authorization.
export const destinations = [
  { id: 'overview', label: 'Dashboard', icon: 'dashboard' },
  { id: 'symptoms', label: 'Symptom records', icon: 'symptoms' },
  { id: 'reports', label: 'Medical reports', icon: 'reports' },
  { id: 'history', label: 'History & medicines', icon: 'history' },
  { id: 'ai', label: 'AI assistance', icon: 'reports' },
  { id: 'emergency', label: 'Alerts & emergency', icon: 'alerts' },
  { id: 'users', label: 'User management', icon: 'users' },
  { id: 'security', label: 'Profile & settings', icon: 'profile' },
  { id: 'system', label: 'System diagnostics', icon: 'system' },
];
export const navigationFor = (role) => destinations.filter(({ id }) => canOpenTab(role, id));
export const defaultDestination = (role) => canOpenTab(role, 'overview') ? 'overview' : 'security';
export function resolveDestination(role, requested) {
  return canOpenTab(role, requested) ? requested : defaultDestination(role);
}
