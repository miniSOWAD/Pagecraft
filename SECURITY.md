# Security and document handling

- Pagecraft does not require user accounts in this first release. Each workspace receives a cryptographically random UUID and is intended to be used as an unguessable temporary workspace handle.
- Uploads are constrained by extension, basic format validation, file size, request count, and page count. DOCX/PPTX conversion is run as a separate LibreOffice process with a timeout.
- Original uploaded source files are deleted after conversion. Rendered page PDFs and previews remain in the temporary workspace for editing/export and are removed when the workspace is deleted or expires.
- Workspace expiry is checked on access and expired folders are also removed when the API starts. Default lifetime is eight hours.
- For a public production deployment, run the backend as a non-root user, use a private persistent volume or private object storage, add rate limiting and per-IP quotas at the reverse proxy, and monitor disk usage. Do not expose the temporary storage directory as static files.
- For multi-instance deployments, use a shared private storage backend and a cleanup worker; local container filesystems are not shared between replicas.
- Keep the Next.js `/api/v1` rewrite in place so the browser calls the frontend origin. Configure the rewrite's backend destination in the frontend build environment.
