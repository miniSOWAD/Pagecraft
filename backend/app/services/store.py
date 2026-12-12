from __future__ import annotations

import json
import shutil
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException

from app.core.config import settings

_lock = threading.RLock()


def new_id() -> str:
    return uuid.uuid4().hex


def job_path(document_id: str) -> Path:
    # UUID validation prevents path traversal before joining any user input.
    try:
        uuid.UUID(hex=document_id)
    except (ValueError, TypeError):
        raise HTTPException(status_code=404, detail="Document not found.")
    path = settings.data_dir / document_id
    if not path.exists() or not path.is_dir():
        raise HTTPException(status_code=404, detail="Document not found or expired.")
    cutoff = datetime.now(timezone.utc).timestamp() - settings.job_ttl_hours * 3600
    try:
        if path.stat().st_mtime < cutoff:
            shutil.rmtree(path, ignore_errors=True)
            raise HTTPException(status_code=404, detail="This temporary workspace has expired. Upload your files again to start a new one.")
    except OSError:
        raise HTTPException(status_code=404, detail="Document not found or expired.")
    return path


def read_document(document_id: str) -> dict:
    folder = job_path(document_id)
    metadata = folder / "document.json"
    if not metadata.exists():
        raise HTTPException(status_code=404, detail="Document not found or expired.")
    try:
        return json.loads(metadata.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise HTTPException(status_code=500, detail="The document workspace could not be read.")


def write_document(document: dict) -> None:
    folder = job_path(document["id"])
    metadata = folder / "document.json"
    temp_path = folder / "document.json.tmp"
    with _lock:
        temp_path.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
        temp_path.replace(metadata)


def create_document(title: str) -> tuple[dict, Path]:
    document_id = new_id()
    folder = settings.data_dir / document_id
    (folder / "pages").mkdir(parents=True, exist_ok=True)
    (folder / "sources").mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat()
    document = {
        "id": document_id,
        "title": title[:120] or "Untitled document",
        "created_at": now,
        "updated_at": now,
        "pages": [],
    }
    write_document(document)
    return document, folder


def public_document(document: dict) -> dict:
    pages = []
    for index, page in enumerate(document.get("pages", []), start=1):
        pages.append({
            "id": page["id"],
            "index": index,
            "label": page.get("label") or f"Page {index}",
            "source_name": page.get("source_name", "Added page"),
            "source_type": page.get("source_type", "page"),
            "source_page": page.get("source_page", 1),
            "width": page.get("width", 595),
            "height": page.get("height", 842),
            "preview_url": f"/api/v1/documents/{document['id']}/pages/{page['id']}/preview",
            "thumbnail_url": f"/api/v1/documents/{document['id']}/pages/{page['id']}/thumbnail",
        })
    return {
        "id": document["id"],
        "title": document["title"],
        "created_at": document["created_at"],
        "updated_at": document["updated_at"],
        "page_count": len(pages),
        "pages": pages,
    }


def cleanup_expired_jobs() -> int:
    removed = 0
    cutoff = datetime.now(timezone.utc).timestamp() - settings.job_ttl_hours * 3600
    for folder in settings.data_dir.iterdir():
        if not folder.is_dir():
            continue
        try:
            if folder.stat().st_mtime < cutoff:
                shutil.rmtree(folder, ignore_errors=True)
                removed += 1
        except OSError:
            continue
    return removed
