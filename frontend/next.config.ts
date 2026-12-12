import type { NextConfig } from "next";

const DEFAULT_API_ORIGIN = "http://localhost:8000";
const configuredBackend = process.env.API_INTERNAL_URL?.trim() || DEFAULT_API_ORIGIN;
const backend = configuredBackend.replace(/\/+$/, "").replace(/\/api\/v1$/i, "") || DEFAULT_API_ORIGIN;

const nextConfig: NextConfig = {
  poweredByHeader: false,
  // Keep Netlify's adapter in its native Next.js build mode; Docker opts into standalone output.
  ...(process.env.DOCKER_BUILD === "1" ? { output: "standalone" as const } : {}),
  compress: true,
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${backend}/api/v1/:path*` }];
  },
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        { key: "X-Frame-Options", value: "SAMEORIGIN" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" }
      ]
    }];
  }
};

export default nextConfig;
