# Pagecraft — PDF Studio

## https://pagecraftorg.netlify.app

Pagecraft turns mixed files into one editable, page-based PDF workspace. Upload images, TXT, DOCX, PPTX, and existing PDFs; inspect page previews; insert new pages; rearrange pages individually or in groups; then export the finished PDF.

## Product workflow

1. **Upload** one or multiple supported files in a single batch.
2. **Convert** files into a page-by-page workspace with thumbnails and a larger preview.
3. **Arrange** pages individually or move selected groups together.
4. **Insert** more files after the active page, or add a text page or blank page.
5. **Remove** selected pages (the workspace always keeps at least one page).
6. **Export** the current page order as one PDF. When the download response finishes, the backend deletes the complete temporary workspace.

There is no sign-up, account system, user database, or document history. Each workspace uses a random UUID as a temporary capability token. The browser can restore a workspace only while its temporary files still exist. After export, the editor returns to the start screen and clears its session pointer.

**Editing scope:** imported PDF, Word, PowerPoint, and image pages are preserved as rendered pages; this release rearranges, inserts, and removes pages rather than editing text or objects inside imported pages. Users can add their own new text pages or blank pages.

## Stack

- **Frontend:** Next.js 16, React 19, TypeScript, CSS, Lucide icons.
- **Backend:** FastAPI, PyMuPDF, Pillow, ReportLab, python-docx, python-pptx, boto3.
- **Cloud storage:** private Neon Object Storage bucket (S3-compatible). No Neon PostgreSQL database is required.
- **Local development:** temporary local folders; no cloud credentials needed.
- **Production:** FastAPI Cloud Hobby + Neon Object Storage + Netlify Free, within each provider's published free allowances.

DOCX/PPTX conversion uses LibreOffice when available (included in the local Docker image). FastAPI Cloud's standard Python build does not install the Docker image's OS packages, so the deployed backend uses the included Python fallbacks unless a LibreOffice-compatible runtime is separately provided. Those fallbacks preserve readable text, basic tables, pictures and slide text, but may not reproduce complex original layouts perfectly.

## Run locally

### Backend

Python 3.12 is recommended.

```bash
cd backend
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1

# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env   # Windows PowerShell
# cp .env.example .env   # macOS / Linux
uvicorn app.main:app --reload --port 8000
```

Local development defaults to `STORAGE_BACKEND=local`, so Neon is not required to run tests or develop locally. API documentation is at `http://localhost:8000/docs`.

### Frontend

In another terminal:

```bash
cd frontend
npm install
npm run dev
```

Use Node.js 22. Open `http://localhost:3000`.

### Docker Compose

From the repository root:

```bash
docker compose up --build
```

The frontend runs at `http://localhost:3000`; the API runs at `http://localhost:8000`. Docker Compose uses local temporary storage. The backend Docker image includes LibreOffice and fonts for higher-fidelity document conversion.

## Free deployment architecture

| Component | Service | Purpose |
|---|---|---|
| Frontend | Netlify Free | Next.js website |
| API | FastAPI Cloud Hobby | PDF conversion and temporary session API |
| Temporary files | Neon Object Storage Free | Private storage shared across replicas |
| Relational database | **Not used** | No accounts or permanent document records |

The free plans have quotas and are not unlimited. FastAPI Cloud currently lists 180 Nano replica-hours and 5 GB outbound data per billing period for Hobby. The Hobby runtime is 0.1 CPU / 500 MiB per replica and scales to zero. Neon Free currently lists 5 GB Object Storage per project and 5 GB public network transfer shared across project products. If a free quota is exhausted, the service may become unavailable until its reset; do not upgrade or enable a paid plan if the hard $0 budget is non-negotiable. Check provider pricing before launch because allowances can change.

### 1. Create Neon Object Storage (no Postgres needed)

1. Create a Neon Free project in **AWS Asia Pacific (Singapore)** if that region is offered for Object Storage in your console.
2. Open **Connect → Storage** and enable/create an Object Storage bucket named `pagecraft-temp`.
3. Keep the bucket private. Do not enable public read access.
4. Create a credential with `storage:read` and `storage:write` scopes.
5. Copy the S3 endpoint, access key ID, secret access key, and region. The secret is shown only when created/revealed; store it securely.

Neon's Object Storage S3 settings use these environment variables:

```env
AWS_ENDPOINT_URL_S3=https://YOUR-BRANCH.storage.c-1.ap-southeast-1.aws.neon.tech
AWS_ACCESS_KEY_ID=nak_live_...
AWS_SECRET_ACCESS_KEY=nsk_live_...
AWS_REGION=ap-southeast-1
S3_BUCKET_NAME=pagecraft-temp
```

Use the exact endpoint and region shown in your Neon Storage connection panel. Neon Object Storage is only the file store; Pagecraft does not open a Postgres connection.

### 2. Deploy the FastAPI backend

FastAPI Cloud Hobby currently has a $0/month tier with no credit card required, but resource quotas apply. Deploy only the `backend` application directory.

1. Install Python 3.12 and the FastAPI CLI locally:

   ```bash
   python -m pip install "fastapi[standard]"
   ```

2. Open PowerShell at the repository root, then:

   ```powershell
   cd backend
   fastapi login
   fastapi deploy
   ```

3. Select your Hobby team and create the Pagecraft app when prompted.
4. In FastAPI Cloud app settings, set these non-secret environment variables:

   ```env
   APP_NAME=Pagecraft API
   APP_ENV=production
   STORAGE_BACKEND=s3
   OBJECT_KEY_PREFIX=pagecraft/workspaces
   AWS_REGION=ap-southeast-1
   S3_BUCKET_NAME=pagecraft-temp
   MAX_FILES_PER_REQUEST=10
   MAX_FILE_MB=15
   MAX_TOTAL_MB=40
   MAX_PAGES_PER_DOCUMENT=100
   JOB_TTL_MINUTES=120
   CONVERSION_TIMEOUT_SECONDS=60
   CORS_ORIGINS=https://YOUR-SITE.netlify.app
   ```

5. Add these as **secrets**, not plain text:

   - `AWS_ENDPOINT_URL_S3`
   - `AWS_ACCESS_KEY_ID`
   - `AWS_SECRET_ACCESS_KEY`
   - `CLEANUP_TOKEN` (generate a long random value; used only by the scheduled cleanup action)

6. Redeploy after setting the variables. Confirm `https://YOUR-API.fastapicloud.dev/health` returns `{"status":"ok",...}`.

FastAPI Cloud's standard deployment installs Python dependencies from `pyproject.toml`/`requirements.txt`. The backend is configured with `app.main:app` in `pyproject.toml`. The local Dockerfile is for local self-hosting and is not required for `fastapi deploy`.

### 3. Deploy the Next.js frontend on Netlify

1. Import the GitHub repository into Netlify.
2. The root `netlify.toml` configures `frontend` as the base directory and `npm run build` as the build command.
3. Add the Netlify environment variable `API_INTERNAL_URL` with the origin of the deployed FastAPI Cloud API, for example `https://YOUR-API.fastapicloud.dev` (no `/api/v1` suffix).
4. Add `NEXT_PUBLIC_API_URL` to Netlify with the FastAPI Cloud origin (for example, `https://YOUR-API.fastapicloud.dev`, no `/api/v1` suffix), then deploy/redeploy. The browser calls FastAPI Cloud directly; this avoids sending large multipart uploads through the Netlify proxy.
5. Set `CORS_ORIGINS` in FastAPI Cloud to your exact Netlify site origin. Add your custom domain too if you use one, separated by a comma. Leave `API_INTERNAL_URL` unset in production unless you intentionally want the Next.js rewrite fallback.

### 4. Configure automatic cleanup for abandoned sessions

Successful PDF exports delete their workspace automatically after the response body finishes sending. A two-hour TTL also covers abandoned workspaces and interrupted downloads. GitHub Actions checks for expired workspaces hourly, so an abandoned workspace is normally removed within roughly 2–3 hours of the last edit (scheduler delays can occur).

FastAPI Cloud scales to zero, so cleanup cannot depend on a permanently running background task. The repository therefore includes `.github/workflows/pagecraft-cleanup.yml`, which asks the API to remove expired workspaces every hour.

In GitHub, open **Settings → Secrets and variables → Actions → New repository secret**, then add:

- `PAGECRAFT_API_URL` = your FastAPI Cloud origin, e.g. `https://YOUR-API.fastapicloud.dev`
- `PAGECRAFT_CLEANUP_TOKEN` = the exact value configured as FastAPI Cloud's `CLEANUP_TOKEN`

The workflow uses a short two-minute job timeout and supports manual execution with **Actions → Pagecraft temporary workspace cleanup → Run workflow**. Until those secrets are configured, the scheduled workflow intentionally fails closed and cannot delete anything.

### 5. Verify the live app

- Upload mixed PDF, DOCX, PPTX, TXT, and image files.
- Reorder a single page and a multi-page selection.
- Insert more than one file and add text/blank pages.
- Export a PDF and confirm it opens correctly.
- Confirm the workspace is no longer available after download.
- Leave a draft untouched for two hours and confirm that the next hourly cleanup run expires it.

## Temporary file lifecycle and privacy

- Original uploads are processed in request-scoped temporary folders and removed when conversion ends.
- Converted page PDFs, thumbnails, previews and workspace metadata are stored under a random private object prefix.
- The workspace ID is a 128-bit random UUIDv4 handle and acts as an unregistered user's temporary capability. Do not share it.
- A successful export streams the final PDF to the browser. A response background task deletes the complete workspace after the response body is sent.
- If a user closes the tab or a transfer fails, the workspace becomes eligible for deletion after the two-hour TTL and is removed on the next hourly cleanup run.
- `DELETE /api/v1/documents/{id}` also deletes a workspace immediately.
- No source file or generated PDF is intended to be retained as a user document after export.

## Resource limits

Defaults are intentionally conservative for the FastAPI Cloud Hobby Nano instance:

- 10 files per upload/insert request.
- 15 MB per file; 40 MB total per request.
- 100 pages per workspace.
- 2-hour workspace lifetime, extended whenever the user makes an edit.
- 60-second conversion timeout (where an external converter is available).

These limits are configurable, but increasing them on a 500 MiB / 0.1 CPU instance can cause slow conversions or out-of-memory failures. Large/complex documents should be split into smaller batches.

## API routes

All routes use `/api/v1`.

| Method | Route | Purpose |
|---|---|---|
| POST | `/documents/preview` | Create a temporary workspace from files. |
| GET | `/documents/{id}` | Restore/read a workspace. |
| PATCH | `/documents/{id}` | Rename the document. |
| PUT | `/documents/{id}/pages/order` | Save a complete page order. |
| POST | `/documents/{id}/pages/insert` | Convert and insert one or more files. |
| POST | `/documents/{id}/pages` | Add a text or blank page. |
| DELETE | `/documents/{id}/pages` | Remove selected pages. |
| GET | `/documents/{id}/pages/{page_id}/preview` | Retrieve a page preview. |
| GET | `/documents/{id}/pages/{page_id}/thumbnail` | Retrieve a page thumbnail. |
| GET | `/documents/{id}/export` | Download PDF; deletes workspace after response completion. |
| DELETE | `/documents/{id}` | Delete a workspace immediately. |
| POST | `/maintenance/cleanup` | Protected cleanup of expired workspaces (requires `X-Cleanup-Token`). |
| GET | `/health` | Health check. |

## Tests

```bash
cd backend
pip install -r requirements.txt pytest
PYTHONPATH=. pytest -q
```

Tests cover mixed-file conversion, manual page insertion, group reordering, deletion, export, validation, last-page protection, and automatic deletion after a completed export.
