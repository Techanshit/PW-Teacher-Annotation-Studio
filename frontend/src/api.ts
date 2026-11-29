declare global {
  interface Window {
    __BACKEND_URL__?: string;
  }
}

export function apiUrl(path: string): string {
  if (path.startsWith('http://') || path.startsWith('https://')) {
    return path;
  }

  const envBackend = (import.meta as any).env?.VITE_BACKEND_URL;
  const customBackend = (typeof window !== 'undefined' && window.__BACKEND_URL__) || envBackend;

  if (customBackend) {
    const base = customBackend.replace(/\/+$/, '');
    const cleanPath = path.startsWith('/') ? path : `/${path}`;
    return `${base}${cleanPath}`;
  }

  if (typeof window !== 'undefined' && window.location.hostname.endsWith('github.io')) {
    const tunnel = 'https://trance-communications-deputy-bus.trycloudflare.com';
    return `${tunnel}${path}`;
  }

  return path;
}

export async function parseJsonResponse<T = any>(res: Response): Promise<T> {
  const rawText = await res.text();
  if (!rawText || !rawText.trim()) {
    if (!res.ok) {
      throw new Error(
        `Backend returned an empty error response (HTTP ${res.status}). Make sure the FastAPI server is running on port 8000.`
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
