declare global {
  interface Window {
    __BACKEND_URL__?: string;
  }
}

const DEFAULT_RENDER_BACKEND = 'https://pw-teacher-annotation-studio-api.onrender.com';

export function getBackendBaseUrl(): string {
  const winOverride =
    typeof window !== 'undefined' && window.__BACKEND_URL__ ? window.__BACKEND_URL__.trim() : '';
  if (winOverride) {
    return winOverride.replace(/\/+$/, '');
  }

  const envBackend = ((import.meta as any).env?.VITE_BACKEND_URL || '').trim();
  if (envBackend) {
    return envBackend.replace(/\/+$/, '');
  }

  const isLocalhost =
    typeof window !== 'undefined' &&
    (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1');

  if (!isLocalhost && (import.meta as any).env?.PROD) {
    return DEFAULT_RENDER_BACKEND;
  }

  return '';
}

export function apiUrl(path: string): string {
  if (path.startsWith('http://') || path.startsWith('https://')) {
    return path;
  }

  const cleanPath = path.startsWith('/') ? path : `/${path}`;
  const base = getBackendBaseUrl();
  return base ? `${base}${cleanPath}` : cleanPath;
}

export async function parseJsonResponse<T = any>(res: Response): Promise<T> {
  const rawText = await res.text();
  if (!rawText || !rawText.trim()) {
    if (!res.ok) {
      throw new Error(
        `Backend returned an empty error response (HTTP ${res.status}). Please verify that the FastAPI backend is running and reachable.`
      );
    }
    throw new Error('Server returned an empty response instead of JSON.');
  }

  let parsed: any;
  try {
    parsed = JSON.parse(rawText);
  } catch {
    throw new Error(
      `Invalid server response (HTTP ${res.status}): ${rawText.slice(0, 160)}`
    );
  }

  if (!res.ok) {
    const detail =
      (parsed && (parsed.detail || parsed.message || parsed.error)) ||
      `Request failed (HTTP ${res.status})`;
    throw new Error(String(detail));
  }

  return parsed as T;
}
