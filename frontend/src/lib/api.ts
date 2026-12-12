const configuredApiOrigin = (process.env.NEXT_PUBLIC_API_URL || "").trim().replace(/\/+$/, "");

// Local development can continue using the Next.js same-origin rewrite. On
// Netlify, set NEXT_PUBLIC_API_URL to call FastAPI Cloud directly so larger
// multipart uploads do not pass through the frontend hosting proxy.
export const API_ROOT = configuredApiOrigin ? `${configuredApiOrigin}/api/v1` : "/api/v1";

export function apiAssetUrl(path: string): string {
  if (/^https?:\/\//i.test(path)) return path;
  return configuredApiOrigin ? `${configuredApiOrigin}${path.startsWith("/") ? path : `/${path}`}` : path;
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_ROOT}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...init?.headers,
    },
  });

  if (!response.ok) {
    let message = `Request failed (${response.status}).`;
    try {
      const payload = await response.json();
      const detail = payload?.detail;
      message = Array.isArray(detail) ? detail.map((item: { msg?: string }) => item.msg).join(" ") : detail || payload?.message || message;
    } catch {
      // Keep the useful HTTP status when the server returns plain text.
    }
    throw new Error(message);
  }

  return response.json() as Promise<T>;
}
