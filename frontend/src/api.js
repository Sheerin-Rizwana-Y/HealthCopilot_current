function checkAccess(response, token, detail) {
  if (token && (response.status === 401 || (response.status === 403 && detail === 'Access denied'))) window.dispatchEvent(new CustomEvent('lifora-access-denied', { detail: { token } }));
}

const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000/api/v1';

export async function api(path, { token, method = 'GET', body, headers = {} } = {}) {
  const requestHeaders = { ...headers };
  if (token) requestHeaders.Authorization = `Bearer ${token}`;
  let requestBody = body;
  if (body && !(body instanceof FormData)) {
    requestHeaders['Content-Type'] = 'application/json';
    requestBody = JSON.stringify(body);
  }
  const response = await fetch(`${API_BASE}${path}`, {
    cache: 'no-store',
    method,
    headers: requestHeaders,
    body: requestBody,
  });
  const contentType = response.headers.get('content-type') || '';
  const payload = contentType.includes('application/json')
    ? await response.json()
    : await response.text();
  checkAccess(response, token, payload?.detail);
  if (!response.ok) {
    const raw = payload && typeof payload === 'object' ? payload.detail : payload;
    const detail = Array.isArray(raw) ? raw.map((item) => `${(item.loc || []).slice(1).join('.') || 'Request'}: ${item.msg || 'Invalid value'}`).join('; ') : typeof raw === 'string' ? raw : ''; 
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return payload;
}

export function formatDate(value) {
  if (!value) return 'Not recorded';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? String(value) : parsed.toLocaleString();
}

export async function reportBlob(path, token) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { Authorization: `Bearer ${token}` }, cache: 'no-store',
  });
  if (!response.ok) {
    const failure = await response.json().catch(() => ({}));
    checkAccess(response, token, failure.detail);
    throw new Error(`Report could not be opened (${response.status}). Check your access or try again.`);
  }
  return response.blob();
}
