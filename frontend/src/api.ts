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
