// Active protected generations are memory-only and shared by existing JSON/blob callers.
const protectedScopes = new Map();
export function beginProtectedScope(token) {
  protectedScopes.get(token)?.dispose();
  const controller = new AbortController();
  const scope = {
    signal: controller.signal,
    dispose() {
      controller.abort();
      if (protectedScopes.get(token) === scope) protectedScopes.delete(token);
    },
  };
  protectedScopes.set(token, scope);
  return scope;
}
export class ApiError extends Error {
  constructor(message, status, path) {
    super(message); this.name = 'ApiError'; this.status = status; this.path = path;
  }
}
function protectedRequest(token, signal) {
  const scope = token ? protectedScopes.get(token) : null;
  const combined = scope && signal ? AbortSignal.any([scope.signal, signal]) : scope?.signal || signal;
  return {
    signal: combined,
    assertCurrent() {
      if (combined?.aborted || (scope && protectedScopes.get(token) !== scope))
        throw new DOMException('Request scope changed', 'AbortError');
    },
  };
}
function checkAccess(response, token, detail, path) {
  if (!token) return;
  const patient = /^\/patients\/([^/?]+)/.exec(path);
  if (response.status === 401 || (response.status === 403 && !patient && detail === 'Access denied')) {
    window.dispatchEvent(new CustomEvent('lifora-access-denied', { detail: { token } }));
  } else if (response.status === 403) {
    window.dispatchEvent(new CustomEvent('lifora-scope-denied', { detail: { token, path, patientId: patient ? decodeURIComponent(patient[1]) : null } }));
  }
}
const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000/api/v1';

export async function api(path, { token, method = 'GET', body, headers = {}, signal } = {}) {
  const request = protectedRequest(token, signal);
  request.assertCurrent();
  const requestHeaders = { ...headers };
  if (token) requestHeaders.Authorization = 'Bearer ' + token;
  let requestBody = body;
  if (body && !(body instanceof FormData)) {
    requestHeaders['Content-Type'] = 'application/json';
    requestBody = JSON.stringify(body);
  }
  const response = await fetch(API_BASE + path, {
    cache: 'no-store', signal: request.signal, method, headers: requestHeaders, body: requestBody,
  });
  const contentType = response.headers.get('content-type') || '';
  const payload = contentType.includes('application/json') ? await response.json() : await response.text();
  request.assertCurrent();
  checkAccess(response, token, payload?.detail, path);
  if (!response.ok) {
    const raw = payload && typeof payload === 'object' ? payload.detail : payload;
    const detail = Array.isArray(raw) ? raw.map((item) => ((item.loc || []).slice(1).join('.') || 'Request') + ': ' + (item.msg || 'Invalid value')).join('; ') : typeof raw === 'string' ? raw : '';
    throw new ApiError(detail || 'Request failed (' + response.status + ')', response.status, path);
  }
  return payload;
}
export function formatDate(value) {
  if (!value) return 'Not recorded';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? String(value) : parsed.toLocaleString();
}
export async function reportBlob(path, token, { signal } = {}) {
  const request = protectedRequest(token, signal);
  request.assertCurrent();
  const response = await fetch(API_BASE + path, {
    headers: { Authorization: 'Bearer ' + token }, cache: 'no-store', signal: request.signal,
  });
  if (!response.ok) {
    const failure = await response.json().catch(() => ({}));
    request.assertCurrent();
    checkAccess(response, token, failure.detail, path);
    throw new ApiError('Report could not be opened (' + response.status + '). Check your access or try again.', response.status, path);
  }
  const blob = await response.blob();
  request.assertCurrent();
  return blob;
}
