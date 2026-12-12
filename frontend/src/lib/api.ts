export const API_ROOT = "/api/v1";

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
