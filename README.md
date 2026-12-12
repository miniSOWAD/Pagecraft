# Pagecraft — PDF Studio

Pagecraft turns mixed files into one editable, page-based PDF workspace. Upload images, TXT, DOCX, PPTX, and existing PDFs; inspect the page previews; insert new pages; rearrange pages individually or in groups; then export the finished PDF.

## Product workflow

1. **Upload** one or multiple supported files in a single batch.
2. **Convert** the files into a page-by-page workspace with thumbnails and a larger preview.
3. **Arrange** pages by dragging a page or a selected group. The Move up / Move down controls and the Move selection to… destination picker also work on touch devices.
4. **Insert** more files after the active page, or add a new text page or a blank page.
5. **Remove** selected pages (the workspace always keeps at least one page).
6. **Export** the current page order as one PDF.

The editor restores the active document after a refresh in the same browser tab. There is no sign-up or account requirement. Temporary workspaces expire after eight hours by default.

**Editing scope:** imported PDF, Word, PowerPoint, and image pages are preserved as rendered pages; this first release rearranges, inserts, and removes pages rather than editing text or objects inside an imported page. Users can add their own new text pages or blank pages.

## Stack

- **Frontend:** Next.js 16.5.1, React 19.3.1, TypeScript, CSS, Lucide icons.
- **Backend:** FastAPI, PyMuPDF, Pillow, ReportLab, python-docx, python-pptx.
- **High-fidelity conversion:** LibreOffice is included in the backend Docker image and is used for DOCX/PPTX (and TXT) to PDF conversion when available. A Python fallback is included for environments without LibreOffice; the fallback is intentionally best-effort and may not reproduce every complex Word/PowerPoint layout.
- **Storage:** temporary local workspace folders; no database or authentication needed for the first version.

The frontend follows the same-origin `/api/v1` proxy pattern used by the supplied reference frontend. The browser never needs the backend's public origin in client-side code.

## Run locally

### 1. Start the backend

Python 3.11+ is required. LibreOffice is recommended for the closest visual match when converting DOCX/PPTX.

```bash
cd backend
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1

# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8000
```

The API is available at `http://localhost:8000`; interactive API documentation is at `http://localhost:8000/docs`.

### 2. Start the frontend

Open a second terminal:

```bash
cd frontend
cp .env.example .env.local
npm install
npm run dev
```

Use Node.js 20.9 or newer (Node 22 is recommended), then open `http://localhost:3000`.

`API_INTERNAL_URL` is a server-side Next.js rewrite destination. Leave it set to `http://localhost:8000` for local development. For production builds, set it in the frontend build environment (Next.js records the rewrite destination during build). Do not change the browser API base from `/api/v1` to the backend's external URL.

## Deploy with Netlify + a FastAPI host

The root `netlify.toml` sets the frontend base directory to `frontend`, build command to `npm run build`, and publish directory to `.next`. Netlify automatically detects Next.js and applies its maintained adapter; only the included Docker build enables standalone output. Add `API_INTERNAL_URL` as a Netlify build environment variable with the origin of your deployed FastAPI service (for example, `https://your-api-host.example`). Next.js writes the rewrite destination during the build, so this variable must be present when Netlify builds the site.

Deploy the `backend` folder separately to a Python/FastAPI host. Set its start command to `uvicorn app.main:app --host 0.0.0.0 --port 8000` (or use the included Dockerfile). Set `DATA_DIR` to a persistent writable directory and keep it private. When running the frontend and API on separate origins, the browser still calls the frontend's `/api/v1` path; the Next.js rewrite proxies to the backend.

For a production deployment, use persistent storage and rate limiting as described in [SECURITY.md](./SECURITY.md).

## Docker Compose

From the project root:

```bash
docker compose up --build
```

The frontend runs on `http://localhost:3000`, the API on `http://localhost:8000`, and temporary documents are stored in a Docker volume. The API container installs LibreOffice Writer/Impress and Noto/DejaVu fonts for document conversion.

## Supported input

| Type | Handling |
|---|---|
| PDF | Existing pages are retained and split into individually reorderable page units. |
| JPG / JPEG / PNG / WEBP / GIF / BMP / TIF / TIFF | One centered, proportionally scaled PDF page per image. |
| TXT | Converted into paginated text. |
| DOCX | Converted using LibreOffice when installed; otherwise a text/table-oriented fallback is used. |
| PPTX | Converted using LibreOffice when installed; otherwise a basic slide fallback is used. |

## Limits and temporary storage

Defaults are configurable in `backend/.env`:

- 20 files per upload/insert request.
- 30 MB per file; 100 MB total per request.
- 180 pages per document.
- 8-hour workspace lifetime (`JOB_TTL_HOURS`).

The API deletes temporary source uploads after conversion and removes expired workspace folders at startup. The current version stores active workspaces on local disk; for a horizontally scaled production deployment, configure persistent shared storage and a scheduled expiry worker or move document assets to private object storage. Add proxy-level rate limiting and an upload quota before exposing the service to untrusted high-volume traffic.

## API routes

All routes use `/api/v1`.

| Method | Route | Purpose |
|---|---|---|
| POST | `/documents/preview` | Create a workspace from one or more files. |
| GET | `/documents/{id}` | Restore/read a workspace. |
| PATCH | `/documents/{id}` | Rename the document. |
| PUT | `/documents/{id}/pages/order` | Save a complete page order (supports group moves). |
| POST | `/documents/{id}/pages/insert` | Convert and insert one or more files at a page index. |
| POST | `/documents/{id}/pages` | Add a text or blank page. |
| DELETE | `/documents/{id}/pages` | Remove one or more selected pages. |
| GET | `/documents/{id}/pages/{page_id}/preview` | Retrieve a larger page preview. |
| GET | `/documents/{id}/pages/{page_id}/thumbnail` | Retrieve a page thumbnail. |
| GET | `/documents/{id}/export` | Download the final merged PDF. |
| DELETE | `/documents/{id}` | Delete a workspace immediately. |
| GET | `/health` | Health check. |

## Tests

```bash
cd backend
pip install -r requirements.txt pytest
PYTHONPATH=. pytest
```

Tests cover mixed-file conversion, preview generation, manual page insertion, group reordering, page deletion, export, invalid uploads, and last-page protection.
