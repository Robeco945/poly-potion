// Tiny API client for the Poly Potion JSON API.

export class ApiError extends Error {
  constructor(status, code, message, payload = null) {
    super(message || 'Request failed');
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.payload = payload;
    this.network = status === 0;
  }
}

function errorMessage(data, status) {
  if (data && Array.isArray(data.messages) && data.messages.length) return data.messages.join(' ');
  if (data && Array.isArray(data.errors) && data.errors.length) return data.errors.join('; ');
  if (data && typeof data.message === 'string' && data.message) return data.message;
  if (data && typeof data.error === 'string' && data.error) return data.error.replace(/_/g, ' ');
  return `Request failed (${status})`;
}

export async function api(path, { method = 'GET', body, signal } = {}) {
  const init = {
    method,
    cache: 'no-store',
    headers: { Accept: 'application/json' },
    signal,
  };
  if (body !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(path, init);
  } catch (err) {
    if (err && err.name === 'AbortError') throw err;
    throw new ApiError(0, 'network', "Can't reach Poly Potion — is the desktop on?", null);
  }
  let data = null;
  const text = await res.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }
  if (!res.ok) {
    const code = (data && data.error) || 'http_error';
    throw new ApiError(res.status, code, errorMessage(data, res.status), data);
  }
  return data;
}

export function qs(params) {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params || {})) {
    if (v === undefined || v === null || v === '' || v === false) continue;
    sp.set(k, v === true ? '1' : String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : '';
}
