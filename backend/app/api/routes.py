from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

import fitz
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from app.core.config import settings
from app.schemas.documents import CreatePageIn, DeletePagesIn, RenameDocumentIn, ReorderPagesIn
from app.services.conversion import create_text_page_pdf, convert_file_to_pages, safe_filename, validate_upload_bytes
from app.services.store import create_document, job_path, public_document, read_document, write_document

router = APIRouter(prefix="/documents", tags=["documents"])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _check_page_limit(current: int, incoming: int) -> None:
    if current + incoming > settings.max_pages_per_document:
        raise HTTPException(status_code=413, detail=f"This workspace supports up to {settings.max_pages_per_document} pages per PDF.")


async def _save_and_convert_uploads(files: list[UploadFile], document_id: str, existing_page_count: int = 0) -> list[dict]:
    if not files:
        raise HTTPException(status_code=400, detail="Choose at least one file to add.")
    if len(files) > settings.max_files_per_request:
        raise HTTPException(status_code=413, detail=f"Add up to {settings.max_files_per_request} files at a time.")
    folder = job_path(document_id)
    source_dir = folder / "sources"
    page_dir = folder / "pages"
    source_dir.mkdir(parents=True, exist_ok=True)
    page_dir.mkdir(parents=True, exist_ok=True)
    existing_artifacts = set(page_dir.iterdir())
    total_bytes = 0
    created_pages: list[dict] = []
    try:
        for upload in files:
            original_name = safe_filename(upload.filename)
            content = await upload.read(settings.max_file_bytes + 1)
            if len(content) > settings.max_file_bytes:
                raise HTTPException(status_code=413, detail=f"{original_name} is larger than {settings.max_file_bytes // (1024 * 1024)} MB.")
            total_bytes += len(content)
            if total_bytes > settings.max_total_bytes:
                raise HTTPException(status_code=413, detail=f"The total upload size cannot exceed {settings.max_total_bytes // (1024 * 1024)} MB at a time.")
            try:
                validate_upload_bytes(original_name, content)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            source_path = source_dir / f"{__import__('uuid').uuid4().hex}_{original_name}"
            source_path.write_bytes(content)
            remaining_pages = settings.max_pages_per_document - existing_page_count - len(created_pages)
            if remaining_pages <= 0:
                source_path.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail=f"This workspace supports up to {settings.max_pages_per_document} pages per PDF.")
            try:
                pages = await run_in_threadpool(convert_file_to_pages, source_path, original_name, page_dir, remaining_pages)
            except Exception as exc:
                detail = str(exc) if isinstance(exc, ValueError) else f"{original_name}: conversion failed. Try saving it again and uploading a fresh copy."
                status_code = 413 if isinstance(exc, ValueError) and "only " in str(exc) and "fit in this workspace" in str(exc) else 422
                raise HTTPException(status_code=status_code, detail=detail) from exc
            finally:
                source_path.unlink(missing_ok=True)
            created_pages.extend(pages)
            if len(created_pages) > settings.max_pages_per_document:
                raise HTTPException(status_code=413, detail=f"This workspace supports up to {settings.max_pages_per_document} pages per PDF.")
        return created_pages
    except Exception:
        # An interrupted multi-file insert must not leave orphaned page assets behind.
        for artifact in page_dir.iterdir():
            if artifact not in existing_artifacts and artifact.is_file():
                artifact.unlink(missing_ok=True)
        raise


@router.post("/preview")
async def create_preview(files: Annotated[list[UploadFile], File(...)]) -> dict:
    if not files:
        raise HTTPException(status_code=400, detail="Choose at least one file to get started.")
    first_name = safe_filename(files[0].filename)
    title = Path(first_name).stem
    if len(files) > 1:
        title = f"{title} + {len(files) - 1} more"
    document, _ = create_document(title)
    try:
        pages = await _save_and_convert_uploads(files, document["id"])
        document["pages"] = pages
        document["updated_at"] = _now()
        write_document(document)
        return {"document": public_document(document), "message": "Your document is ready to review."}
    except Exception:
        import shutil
        shutil.rmtree(job_path(document["id"]), ignore_errors=True)
        raise


@router.get("/{document_id}")
def get_document(document_id: str) -> dict:
    return {"document": public_document(read_document(document_id))}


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
    folder = job_path(document_id)
    page_dir = folder / "pages"
    raw_pdf = folder / f"manual-{__import__('uuid').uuid4().hex}.pdf"
    try:
        create_text_page_pdf(raw_pdf, payload.title, payload.content, blank=payload.page_type == "blank")
        pdf = fitz.open(raw_pdf)
        try:
            # Manual pages are single-page A4 pages by design.
            if pdf.page_count != 1:
                raise ValueError("Could not create the page.")
            from app.services.conversion import _save_pdf_page
            page = _save_pdf_page(raw_pdf, 0, page_dir, payload.title or ("Blank page" if payload.page_type == "blank" else "Text page"), payload.page_type, 1)
        finally:
            pdf.close()
    except Exception as exc:
        raise HTTPException(status_code=500, detail="The new page could not be created.") from exc
    finally:
        raw_pdf.unlink(missing_ok=True)
    page["label"] = payload.title.strip()[:42] or ("Blank page" if payload.page_type == "blank" else "Text page")
    page["source_name"] = page["label"]
    document["pages"].insert(payload.position, page)
    document["updated_at"] = _now()
    write_document(document)
    return {"document": public_document(document), "inserted_count": 1}


@router.delete("/{document_id}/pages")
def delete_pages(document_id: str, payload: DeletePagesIn) -> dict:
    document = read_document(document_id)
    selected = set(payload.page_ids)
    existing = {page["id"] for page in document["pages"]}
    if not selected or not selected.issubset(existing):
        raise HTTPException(status_code=422, detail="One or more selected pages are no longer in this document.")
    if len(selected) >= len(existing):
        raise HTTPException(status_code=422, detail="A document must contain at least one page.")
    folder = job_path(document_id)
    remaining = []
    for page in document["pages"]:
        if page["id"] in selected:
            (folder / "pages" / page["pdf_file"]).unlink(missing_ok=True)
            (folder / "pages" / page["thumb_file"]).unlink(missing_ok=True)
            (folder / "pages" / page.get("preview_file", "")).unlink(missing_ok=True)
        else:
            remaining.append(page)
    document["pages"] = remaining
    document["updated_at"] = _now()
    write_document(document)
    return {"document": public_document(document), "deleted_count": len(selected)}


@router.get("/{document_id}/pages/{page_id}/preview")
def get_page_preview(document_id: str, page_id: str) -> FileResponse:
    document = read_document(document_id)
    page = next((item for item in document["pages"] if item["id"] == page_id), None)
    if not page:
        raise HTTPException(status_code=404, detail="Page not found.")
    path = job_path(document_id) / "pages" / page.get("preview_file", page["thumb_file"])
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=120"})


@router.get("/{document_id}/pages/{page_id}/thumbnail")
def get_page_thumbnail(document_id: str, page_id: str) -> FileResponse:
    document = read_document(document_id)
    page = next((item for item in document["pages"] if item["id"] == page_id), None)
    if not page:
        raise HTTPException(status_code=404, detail="Page not found.")
    path = job_path(document_id) / "pages" / page["thumb_file"]
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=120"})


@router.get("/{document_id}/export")
def export_pdf(document_id: str) -> FileResponse:
    document = read_document(document_id)
    folder = job_path(document_id)
    output = folder / "final.pdf"
    merged = fitz.open()
    try:
        for page in document["pages"]:
            source = fitz.open(folder / "pages" / page["pdf_file"])
            try:
                merged.insert_pdf(source)
            finally:
                source.close()
        merged.set_metadata({"title": document["title"], "author": "Pagecraft", "creator": "Pagecraft PDF Studio"})
        merged.save(output, garbage=4, deflate=True)
    finally:
        merged.close()
    safe_title = re.sub(r"[^A-Za-z0-9_-]+", "-", document["title"]).strip("-") or "pagecraft-document"
    return FileResponse(output, media_type="application/pdf", filename=f"{safe_title[:80]}.pdf")


@router.delete("/{document_id}")
def delete_document(document_id: str) -> dict:
    import shutil
    folder = job_path(document_id)
    shutil.rmtree(folder, ignore_errors=True)
    return {"deleted": True}
