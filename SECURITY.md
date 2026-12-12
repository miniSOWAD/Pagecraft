# Security and temporary document handling

- Pagecraft has no registered-user system. A workspace is addressed by a cryptographically random UUIDv4 and the ID acts as a temporary bearer capability. Keep it private; anyone who obtains it may access that active workspace.
- Production storage must be a private S3-compatible bucket. Do not enable public-read access and never expose Neon storage credentials to the browser or frontend build.
- Original uploads are validated by extension, basic file structure, image decoding, request count, per-file size, total request size, and maximum page count. Treat uploaded documents as untrusted input.
- Original source uploads are request-scoped and removed after conversion. Rendered page PDFs and previews remain in the private temporary workspace only while the user edits.
- The final PDF is streamed from a request-scoped temporary file. After the response body completes, a Starlette background task removes the workspace objects and the local export temp directory.
- Abandoned workspaces expire after `JOB_TTL_MINUTES` (default 120). The protected `/api/v1/maintenance/cleanup` endpoint is called by the included GitHub Actions workflow hourly. The cleanup endpoint returns 404 unless `CLEANUP_TOKEN` is configured and matches the `X-Cleanup-Token` header.
- The app does not store documents in PostgreSQL, and it does not require `DATABASE_URL`.
- Production uses S3-compatible shared storage because FastAPI Cloud can scale to zero and run multiple replicas. Local disk is supported only for development and local Docker Compose.
- The included Python DOCX/PPTX converters are best-effort if LibreOffice is unavailable; do not assume they preserve every advanced Office layout.
- Resource limits are configured conservatively for the FastAPI Cloud Hobby instance. Increasing limits may cause memory exhaustion or exceed provider quotas.
- Add a CDN/API rate limiter and abuse controls before operating a high-traffic public conversion service. The current random workspace IDs are not a substitute for rate limiting.
- Keep all secrets in the FastAPI Cloud secret manager and GitHub Actions secrets. Never commit `.env`, Neon S3 credentials, or `CLEANUP_TOKEN`.
