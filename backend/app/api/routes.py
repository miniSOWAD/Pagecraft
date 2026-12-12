from __future__ import annotations

import hmac
import re
import shutil
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

import fitz
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Header, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response

from app.core.config import settings
from app.schemas.documents import CreatePageIn, DeletePageRangeIn, DeletePagesIn, RenameDocumentIn, ReorderPagesIn
from app.services.conversion import (
    _save_pdf_page,
    convert_file_to_pages,
    create_text_page_pdf,
    safe_filename,
    validate_upload_bytes,
)
from app.services.store import (
    cleanup_expired_jobs,
    create_document,
    delete_asset,
    delete_workspace,
    get_asset_bytes,
    is_object_storage_enabled,
    new_id,
    public_document,
    put_asset_file,
    read_document,
    write_document,
)

router = APIRouter(prefix="/documents", tags=["documents"])
maintenance_router = APIRouter(prefix="/maintenance", tags=["maintenance"])


_IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _check_page_limit(current: int, incoming: int) -> None:
    if current + incoming > settings.max_pages_per_document:
        raise HTTPException(
            status_code=413,
            detail=f"This workspace supports up to {settings.max_pages_per_document} pages per PDF.",
        )


def _persist_page_files(document_id: str, page_dir: Path, pages: list[dict]) -> list[str]:
    uploaded: list[str] = []
    try:
        for page in pages:
            for field, content_type in (
                ("pdf_file", "application/pdf"),
                ("thumb_file", "image/jpeg"),
                ("preview_file", "image/jpeg"),
            ):
                filename = page[field]
                if filename in uploaded:
                    continue
                put_asset_file(document_id, page_dir / filename, content_type)
                uploaded.append(filename)
        return uploaded
    except Exception:
        for filename in uploaded:
            delete_asset(document_id, filename)
        raise


async def _save_and_convert_uploads(
    files: list[UploadFile],
    document_id: str,
    existing_page_count: int = 0,
) -> list[dict]:
    if not files:
        raise HTTPException(status_code=400, detail="Choose at least one file to add.")
    if len(files) > settings.max_files_per_request:
        raise HTTPException(
            status_code=413,
            detail=f"Add up to {settings.max_files_per_request} files at a time.",
        )

    total_bytes = 0
    created_pages: list[dict] = []
    persisted_assets: list[str] = []

    # All conversion inputs and intermediates are request-scoped local files.
    # Only final page PDFs and previews are copied to private object storage.
    with tempfile.TemporaryDirectory(prefix="pagecraft-convert-", dir=settings.temp_dir) as temp_name:
        root = Path(temp_name)
        source_dir = root / "sources"
        page_dir = root / "pages"
        source_dir.mkdir(parents=True, exist_ok=True)
        page_dir.mkdir(parents=True, exist_ok=True)

        try:
            for upload in files:
                original_name = safe_filename(upload.filename)
                content = await upload.read(settings.max_file_bytes + 1)
                if len(content) > settings.max_file_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"{original_name} is larger than {settings.max_file_bytes // (1024 * 1024)} MB.",
                    )
                total_bytes += len(content)
                if total_bytes > settings.max_total_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"The total upload size cannot exceed {settings.max_total_bytes // (1024 * 1024)} MB at a time.",
                    )
                try:
                    validate_upload_bytes(original_name, content)
                except ValueError as exc:
                    raise HTTPException(status_code=422, detail=str(exc)) from exc

                remaining_pages = settings.max_pages_per_document - existing_page_count - len(created_pages)
                if remaining_pages <= 0:
                    raise HTTPException(
                        status_code=413,
                        detail=f"This workspace supports up to {settings.max_pages_per_document} pages per PDF.",
                    )

                source_path = source_dir / f"{uuid.uuid4().hex}_{original_name}"
                source_path.write_bytes(content)
                try:
                    pages = await run_in_threadpool(
                        convert_file_to_pages,
                        source_path,
                        original_name,
                        page_dir,
                        remaining_pages,
                    )
                except Exception as exc:
                    detail = str(exc) if isinstance(exc, ValueError) else (
                        f"{original_name}: conversion failed. Try saving it again and uploading a fresh copy."
                    )
                    status_code = (
                        413
                        if isinstance(exc, ValueError)
                        and "only " in str(exc)
                        and "fit in this workspace" in str(exc)
                        else 422
                    )
                    raise HTTPException(status_code=status_code, detail=detail) from exc
                finally:
                    source_path.unlink(missing_ok=True)

                _persist_page_files(document_id, page_dir, pages)
                for page in pages:
                    for field in ("pdf_file", "thumb_file", "preview_file"):
                        if page[field] not in persisted_assets:
                            persisted_assets.append(page[field])
                created_pages.extend(pages)

            return created_pages
        except Exception:
            # A failed multi-file insert must not leave new page assets behind.
            for filename in persisted_assets:
                delete_asset(document_id, filename)
            raise


@router.post("/merge")
async def merge_pdfs(files: Annotated[list[UploadFile], File(...)]) -> dict:
    """Create one workspace by joining two or more uploaded PDF files in order."""
    if len(files) < 2:
        raise HTTPException(status_code=400, detail="Choose at least two PDF files to merge.")

    filenames = [safe_filename(upload.filename) for upload in files]
    non_pdf = [name for name in filenames if Path(name).suffix.lower() != ".pdf"]
    if non_pdf:
        raise HTTPException(status_code=422, detail=f"Only PDF files can be merged. Unsupported file: {non_pdf[0]}")

    title = Path(filenames[0]).stem
    if len(filenames) > 1:
        title = f"{title} + {len(filenames) - 1} more"

    document = create_document(title)
    try:
        try:
            await run_in_threadpool(cleanup_expired_jobs)
        except Exception:
            pass
        pages = await _save_and_convert_uploads(files, document["id"])
        document["pages"] = pages
        document["updated_at"] = _now()
        write_document(document)
        return {"document": public_document(document), "message": "Your PDFs have been merged in the selected order."}
    except Exception:
        delete_workspace(document["id"])
        raise


@router.post("/preview")
async def create_preview(files: Annotated[list[UploadFile], File(...)]) -> dict:
    if not files:
        raise HTTPException(status_code=400, detail="Choose at least one file to get started.")
    first_name = safe_filename(files[0].filename)
    title = Path(first_name).stem
    if len(files) > 1:
        title = f"{title} + {len(files) - 1} more"

    document = create_document(title)
    try:
        # Opportunistic cleanup keeps abandoned sessions from occupying free storage.
        # A scheduled workflow also invokes the protected maintenance endpoint.
        try:
            await run_in_threadpool(cleanup_expired_jobs)
        except Exception:
            pass
        pages = await _save_and_convert_uploads(files, document["id"])
        document["pages"] = pages
        document["updated_at"] = _now()
        write_document(document)
        return {"document": public_document(document), "message": "Your document is ready to review."}
    except Exception:
        delete_workspace(document["id"])
        raise


@router.get("/{document_id}")
def get_document(document_id: str) -> dict:
    return {"document": public_document(read_document(document_id))}


@router.get("/{document_id}/preview")
def preview_document_pdf(document_id: str) -> Response:
    """Return the current assembled PDF without deleting the temporary workspace."""
    document = read_document(document_id)
    merged = fitz.open()
    try:
        for page in document["pages"]:
            page_bytes = get_asset_bytes(document_id, page["pdf_file"])
            source = fitz.open(stream=page_bytes, filetype="pdf")
            try:
                merged.insert_pdf(source)
            finally:
                source.close()
        merged.set_metadata({
            "title": document["title"],
            "author": "Pagecraft",
            "creator": "Pagecraft PDF Studio",
        })
        pdf_bytes = merged.tobytes(garbage=4, deflate=True)
    except Exception as exc:
        raise HTTPException(status_code=500, detail="The PDF preview could not be generated. Please try again.") from exc
    finally:
        merged.close()

    safe_title = re.sub(r"[^A-Za-z0-9_-]+", "-", document["title"]).strip("-") or "pagecraft-document"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f'inline; filename="{safe_title[:80]}-preview.pdf"',
        },
    )


@router.patch("/{document_id}")
def rename_document(document_id: str, payload: RenameDocumentIn) -> dict:
    document = read_document(document_id)
    document["title"] = payload.title.strip() or "Untitled document"
    document["updated_at"] = _now()
    write_document(document)
    return {"document": public_document(document)}


@router.put("/{document_id}/pages/order")
def reorder_pages(document_id: str, payload: ReorderPagesIn) -> dict:
    document = read_document(document_id)
    existing = {page["id"] for page in document["pages"]}
    if len(payload.page_ids) != len(existing) or set(payload.page_ids) != existing:
        raise HTTPException(status_code=422, detail="The page order must include every current page exactly once.")
    lookup = {page["id"]: page for page in document["pages"]}
    document["pages"] = [lookup[page_id] for page_id in payload.page_ids]
    document["updated_at"] = _now()
    write_document(document)
    return {"document": public_document(document)}


@router.post("/{document_id}/pages/insert")
async def insert_files(
    document_id: str,
    files: Annotated[list[UploadFile], File(...)],
    position: Annotated[int, Form(ge=0, le=180)] = 0,
) -> dict:
    document = read_document(document_id)
    if position > len(document["pages"]):
        raise HTTPException(status_code=422, detail="The insertion position is outside this document.")
    pages = await _save_and_convert_uploads(files, document_id, existing_page_count=len(document["pages"]))
    document["pages"][position:position] = pages
    document["updated_at"] = _now()
    write_document(document)
    return {"document": public_document(document), "inserted_count": len(pages)}


@router.post("/{document_id}/pages")
def add_page(document_id: str, payload: CreatePageIn) -> dict:
    document = read_document(document_id)
    _check_page_limit(len(document["pages"]), 1)
    if payload.position > len(document["pages"]):
        raise HTTPException(status_code=422, detail="The insertion position is outside this document.")

    with tempfile.TemporaryDirectory(prefix="pagecraft-manual-", dir=settings.temp_dir) as temp_name:
        root = Path(temp_name)
        page_dir = root / "pages"
        page_dir.mkdir(parents=True, exist_ok=True)
        raw_pdf = root / f"manual-{uuid.uuid4().hex}.pdf"
        try:
            create_text_page_pdf(raw_pdf, payload.title, payload.content, blank=payload.page_type == "blank")
            pdf = fitz.open(raw_pdf)
            try:
                if pdf.page_count != 1:
                    raise ValueError("Could not create the page.")
                page = _save_pdf_page(
                    raw_pdf,
                    0,
                    page_dir,
                    payload.title or ("Blank page" if payload.page_type == "blank" else "Text page"),
                    payload.page_type,
                    1,
                )
            finally:
                pdf.close()
            _persist_page_files(document_id, page_dir, [page])
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=500, detail="The new page could not be created.") from exc

    page["label"] = payload.title.strip()[:42] or ("Blank page" if payload.page_type == "blank" else "Text page")
    page["source_name"] = page["label"]
    document["pages"].insert(payload.position, page)
    document["updated_at"] = _now()
    write_document(document)
    return {"document": public_document(document), "inserted_count": 1}


def _delete_page_ids(document_id: str, document: dict, selected: set[str]) -> dict:
    existing = {page["id"] for page in document["pages"]}
    if not selected or not selected.issubset(existing):
        raise HTTPException(status_code=422, detail="One or more selected pages are no longer in this document.")
    if len(selected) >= len(existing):
        raise HTTPException(status_code=422, detail="A document must contain at least one page.")

    remaining = []
    for page in document["pages"]:
        if page["id"] in selected:
            for field in ("pdf_file", "thumb_file", "preview_file"):
                delete_asset(document_id, page.get(field, ""))
        else:
            remaining.append(page)
    document["pages"] = remaining
    document["updated_at"] = _now()
    write_document(document)
    return {"document": public_document(document), "deleted_count": len(selected)}


@router.delete("/{document_id}/pages/range")
def delete_page_range(document_id: str, payload: DeletePageRangeIn) -> dict:
    document = read_document(document_id)
    if payload.from_page > payload.to_page:
        raise HTTPException(status_code=422, detail="The first page number must be less than or equal to the last page number.")
    if payload.to_page > len(document["pages"]):
        raise HTTPException(status_code=422, detail=f"This document has only {len(document['pages'])} pages.")
    selected = {
        page["id"]
        for page in document["pages"][payload.from_page - 1 : payload.to_page]
    }
    return _delete_page_ids(document_id, document, selected)


@router.delete("/{document_id}/pages")
def delete_pages(document_id: str, payload: DeletePagesIn) -> dict:
    document = read_document(document_id)
    return _delete_page_ids(document_id, document, set(payload.page_ids))


@router.get("/{document_id}/pages/{page_id}/preview")
def get_page_preview(document_id: str, page_id: str) -> Response:
    document = read_document(document_id)
    page = next((item for item in document["pages"] if item["id"] == page_id), None)
    if not page:
        raise HTTPException(status_code=404, detail="Page not found.")
    data = get_asset_bytes(document_id, page.get("preview_file", page["thumb_file"]))
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


@router.get("/{document_id}/pages/{page_id}/thumbnail")
def get_page_thumbnail(document_id: str, page_id: str) -> Response:
    document = read_document(document_id)
    page = next((item for item in document["pages"] if item["id"] == page_id), None)
    if not page:
        raise HTTPException(status_code=404, detail="Page not found.")
    data = get_asset_bytes(document_id, page["thumb_file"])
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


def _cleanup_after_download(document_id: str, export_dir: str) -> None:
    # Starlette runs this BackgroundTask only after the FileResponse body finishes.
    # Even if the client disconnects, TTL cleanup handles any remaining workspace.
    try:
        delete_workspace(document_id)
    finally:
        shutil.rmtree(export_dir, ignore_errors=True)


@router.get("/{document_id}/export")
def export_pdf(document_id: str, background_tasks: BackgroundTasks) -> FileResponse:
    document = read_document(document_id)
    export_dir = tempfile.mkdtemp(prefix=f"pagecraft-export-{document_id[:8]}-", dir=settings.temp_dir)
    root = Path(export_dir)
    output = root / "final.pdf"
    merged = fitz.open()
    try:
        for index, page in enumerate(document["pages"], start=1):
            page_bytes = get_asset_bytes(document_id, page["pdf_file"])
            page_path = root / f"page-{index:04d}.pdf"
            page_path.write_bytes(page_bytes)
            source = fitz.open(page_path)
            try:
                merged.insert_pdf(source)
            finally:
                source.close()
        merged.set_metadata({
            "title": document["title"],
            "author": "Pagecraft",
            "creator": "Pagecraft PDF Studio",
        })
        merged.save(output, garbage=4, deflate=True)
    except Exception as exc:
        shutil.rmtree(export_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail="The final PDF could not be generated. Please try again.") from exc
    finally:
        merged.close()

    safe_title = re.sub(r"[^A-Za-z0-9_-]+", "-", document["title"]).strip("-") or "pagecraft-document"
    background_tasks.add_task(_cleanup_after_download, document_id, export_dir)
    return FileResponse(
        output,
        media_type="application/pdf",
        filename=f"{safe_title[:80]}.pdf",
        background=background_tasks,
        headers={"Cache-Control": "private, no-store", "X-Pagecraft-Workspace-Deleted": "after-download"},
    )


@router.delete("/{document_id}")
def delete_document(document_id: str) -> dict:
    # The workspace ID is a random UUID and acts as the unregistered user's
    # temporary bearer capability. Deletion is idempotent.
    delete_workspace(document_id)
    return {"deleted": True}


def _require_cleanup_secret(x_cleanup_token: str | None = Header(default=None)) -> None:
    if not settings.cleanup_token:
        raise HTTPException(status_code=404, detail="Not found.")
    if not x_cleanup_token or not hmac.compare_digest(x_cleanup_token, settings.cleanup_token):
        raise HTTPException(status_code=404, detail="Not found.")


@maintenance_router.post("/cleanup", dependencies=[Depends(_require_cleanup_secret)])
def cleanup_abandoned_workspaces() -> dict:
    removed = cleanup_expired_jobs()
    return {"deleted_workspaces": removed, "ttl_minutes": settings.job_ttl_minutes}
