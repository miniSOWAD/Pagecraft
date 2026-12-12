from __future__ import annotations

import io

import fitz
from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation
from pptx.util import Inches
from docx import Document

from app.core.config import settings
from app.main import app


def make_pdf() -> bytes:
    document = fitz.open()
    for text in ("First source page", "Second source page"):
        page = document.new_page()
        page.insert_text((72, 90), text, fontsize=20)
    data = document.tobytes()
    document.close()
    return data


def make_docx() -> bytes:
    document = Document()
    document.add_heading("Pagecraft DOCX sample", level=1)
    document.add_paragraph("This is a sample document paragraph.")
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def make_pptx() -> bytes:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[5])
    box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1))
    box.text = "Pagecraft PPTX sample"
    stream = io.BytesIO()
    presentation.save(stream)
    return stream.getvalue()


def make_image() -> bytes:
    image = Image.new("RGB", (500, 300), "#dce8ff")
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def test_document_create_reorder_insert_delete_and_export(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path / "jobs")
    settings.data_dir.mkdir(parents=True)
    client = TestClient(app)

    response = client.post("/api/v1/documents/preview", files=[
        ("files", ("slides.pptx", make_pptx(), "application/vnd.openxmlformats-officedocument.presentationml.presentation")),
        ("files", ("picture.png", make_image(), "image/png")),
        ("files", ("notes.txt", b"Line one\nLine two", "text/plain")),
        ("files", ("report.docx", make_docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")),
        ("files", ("existing.pdf", make_pdf(), "application/pdf")),
    ])
    assert response.status_code == 200, response.text
    document = response.json()["document"]
    assert document["page_count"] >= 6
    doc_id = document["id"]

    first_page = document["pages"][0]
    thumb = client.get(first_page["thumbnail_url"])
    assert thumb.status_code == 200
    assert thumb.headers["content-type"].startswith("image/jpeg")

    # Add a text page in the middle of the document.
    added = client.post(f"/api/v1/documents/{doc_id}/pages", json={
        "position": 1,
        "page_type": "text",
        "title": "Inserted note",
        "content": "A new page between the existing pages.",
    })
    assert added.status_code == 200, added.text
    after_add = added.json()["document"]
    assert after_add["page_count"] == document["page_count"] + 1
    inserted_id = after_add["pages"][1]["id"]

    blank_added = client.post(f"/api/v1/documents/{doc_id}/pages", json={
        "position": 2,
        "page_type": "blank",
        "title": "Blank page",
        "content": "",
    })
    assert blank_added.status_code == 200, blank_added.text
    assert blank_added.json()["document"]["page_count"] == document["page_count"] + 2

    # Reorder a group as one operation.
    ordered_ids = [page["id"] for page in blank_added.json()["document"]["pages"]]
    reordered_ids = ordered_ids[2:4] + ordered_ids[:2] + ordered_ids[4:]
    reordered = client.put(f"/api/v1/documents/{doc_id}/pages/order", json={"page_ids": reordered_ids})
    assert reordered.status_code == 200, reordered.text
    assert [page["id"] for page in reordered.json()["document"]["pages"]] == reordered_ids

    deleted = client.request("DELETE", f"/api/v1/documents/{doc_id}/pages", json={"page_ids": [inserted_id]})
    assert deleted.status_code == 200, deleted.text

    exported = client.get(f"/api/v1/documents/{doc_id}/export")
    assert exported.status_code == 200
    assert exported.headers["content-type"] == "application/pdf"
    pdf = fitz.open(stream=exported.content, filetype="pdf")
    assert pdf.page_count == document["page_count"] + 1
    pdf.close()

    # The successful export response must erase the temporary workspace.
    expired = client.get(f"/api/v1/documents/{doc_id}")
    assert expired.status_code == 404



def test_merge_pdfs_range_trim_and_non_destructive_preview(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path / "jobs")
    settings.data_dir.mkdir(parents=True)
    client = TestClient(app)

    merged = client.post("/api/v1/documents/merge", files=[
        ("files", ("first.pdf", make_pdf(), "application/pdf")),
        ("files", ("second.pdf", make_pdf(), "application/pdf")),
    ])
    assert merged.status_code == 200, merged.text
    document = merged.json()["document"]
    assert document["page_count"] == 4
    assert [page["source_name"] for page in document["pages"]] == [
        "first.pdf", "first.pdf", "second.pdf", "second.pdf",
    ]
    document_id = document["id"]

    # A full-PDF preview renders the combined document without deleting the workspace.
    preview = client.get(f"/api/v1/documents/{document_id}/preview")
    assert preview.status_code == 200
    assert preview.headers["content-type"] == "application/pdf"
    preview_pdf = fitz.open(stream=preview.content, filetype="pdf")
    assert preview_pdf.page_count == 4
    preview_pdf.close()
    assert client.get(f"/api/v1/documents/{document_id}").status_code == 200

    # Invalid ranges are rejected without changing the workspace.
    reversed_range = client.request("DELETE", f"/api/v1/documents/{document_id}/pages/range", json={
        "from_page": 3,
        "to_page": 2,
    })
    assert reversed_range.status_code == 422
    entire_document = client.request("DELETE", f"/api/v1/documents/{document_id}/pages/range", json={
        "from_page": 1,
        "to_page": 4,
    })
    assert entire_document.status_code == 422

    # Remove pages n=2 through m=3, inclusive.
    trimmed = client.request("DELETE", f"/api/v1/documents/{document_id}/pages/range", json={
        "from_page": 2,
        "to_page": 3,
    })
    assert trimmed.status_code == 200, trimmed.text
    trimmed_document = trimmed.json()["document"]
    assert trimmed.json()["deleted_count"] == 2
    assert trimmed_document["page_count"] == 2
    assert [page["index"] for page in trimmed_document["pages"]] == [1, 2]

    # The updated complete preview reflects the deleted pages and keeps the workspace alive.
    updated_preview = client.get(f"/api/v1/documents/{document_id}/preview")
    assert updated_preview.status_code == 200
    updated_pdf = fitz.open(stream=updated_preview.content, filetype="pdf")
    assert updated_pdf.page_count == 2
    updated_pdf.close()
    assert client.get(f"/api/v1/documents/{document_id}").status_code == 200

    # Pages can still be inserted after trimming and appear in the refreshed preview.
    added = client.post(f"/api/v1/documents/{document_id}/pages", json={
        "position": 1,
        "page_type": "blank",
        "title": "New middle page",
        "content": "",
    })
    assert added.status_code == 200, added.text
    final_preview = client.get(f"/api/v1/documents/{document_id}/preview")
    final_pdf = fitz.open(stream=final_preview.content, filetype="pdf")
    assert final_pdf.page_count == 3
    final_pdf.close()


def test_merge_requires_two_pdf_files(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path / "jobs")
    settings.data_dir.mkdir(parents=True)
    client = TestClient(app)

    one_file = client.post("/api/v1/documents/merge", files=[
        ("files", ("only.pdf", make_pdf(), "application/pdf")),
    ])
    assert one_file.status_code == 400

    mixed_files = client.post("/api/v1/documents/merge", files=[
        ("files", ("first.pdf", make_pdf(), "application/pdf")),
        ("files", ("notes.txt", b"not a PDF", "text/plain")),
    ])
    assert mixed_files.status_code == 422

def test_validation_and_last_page_protection(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path / "jobs")
    settings.data_dir.mkdir(parents=True)
    client = TestClient(app)
    bad = client.post("/api/v1/documents/preview", files=[("files", ("nope.exe", b"no", "application/octet-stream"))])
    assert bad.status_code == 422

    created = client.post("/api/v1/documents/preview", files=[("files", ("one.png", make_image(), "image/png"))])
    doc = created.json()["document"]
    blocked = client.request("DELETE", f"/api/v1/documents/{doc['id']}/pages", json={"page_ids": [doc["pages"][0]["id"]]})
    assert blocked.status_code == 422


def test_docx_and_pptx_fallbacks_without_libreoffice(tmp_path, monkeypatch):
    from app.services import conversion

    monkeypatch.setattr(settings, "data_dir", tmp_path / "jobs")
    settings.data_dir.mkdir(parents=True)
    monkeypatch.setattr(conversion, "_find_libreoffice", lambda: None)
    client = TestClient(app)
    response = client.post("/api/v1/documents/preview", files=[
        ("files", ("native.docx", make_docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")),
        ("files", ("native.pptx", make_pptx(), "application/vnd.openxmlformats-officedocument.presentationml.presentation")),
    ])
    assert response.status_code == 200, response.text
    assert response.json()["document"]["page_count"] >= 2


def test_failed_batch_insert_rolls_back_new_page_assets(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path / "jobs")
    settings.data_dir.mkdir(parents=True)
    client = TestClient(app)
    created = client.post("/api/v1/documents/preview", files=[
        ("files", ("starter.png", make_image(), "image/png")),
    ])
    assert created.status_code == 200, created.text
    document = created.json()["document"]
    page_dir = settings.data_dir / document["id"] / "pages"
    original_assets = set(page_dir.iterdir())

    failed = client.post(f"/api/v1/documents/{document['id']}/pages/insert", files=[
        ("files", ("good.png", make_image(), "image/png")),
        ("files", ("bad.exe", b"not an allowed file", "application/octet-stream")),
    ], data={"position": "1"})
    assert failed.status_code == 422
    assert set(page_dir.iterdir()) == original_assets

    restored = client.get(f"/api/v1/documents/{document['id']}")
    assert restored.status_code == 200
    assert restored.json()["document"]["page_count"] == 1


class _FakeS3Body:
    def __init__(self, data: bytes):
        self._data = data

    def read(self) -> bytes:
        return self._data


class _FakeS3Paginator:
    def __init__(self, client):
        self.client = client

    def paginate(self, Bucket: str, Prefix: str):
        from datetime import datetime, timezone
        contents = [
            {"Key": key, "LastModified": datetime.now(timezone.utc)}
            for key in self.client.objects
            if key.startswith(Prefix)
        ]
        yield {"Contents": contents}


class _FakeS3:
    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def put_object(self, Bucket: str, Key: str, Body, **kwargs):
        self.objects[Key] = Body.read() if hasattr(Body, "read") else bytes(Body)

    def get_object(self, Bucket: str, Key: str):
        if Key not in self.objects:
            from botocore.exceptions import ClientError
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": _FakeS3Body(self.objects[Key])}

    def delete_object(self, Bucket: str, Key: str):
        self.objects.pop(Key, None)

    def delete_objects(self, Bucket: str, Delete: dict, **kwargs):
        for item in Delete["Objects"]:
            self.objects.pop(item["Key"], None)

    def get_paginator(self, operation: str):
        assert operation == "list_objects_v2"
        return _FakeS3Paginator(self)


def test_object_storage_backend_and_export_cleanup(monkeypatch):
    from app.services import store

    fake = _FakeS3()
    monkeypatch.setattr(settings, "storage_backend", "s3")
    monkeypatch.setattr(settings, "s3_endpoint_url", "https://storage.example")
    monkeypatch.setattr(settings, "s3_access_key_id", "fake-access")
    monkeypatch.setattr(settings, "s3_secret_access_key", "fake-secret")
    monkeypatch.setattr(settings, "s3_region", "ap-southeast-1")
    monkeypatch.setattr(settings, "s3_bucket", "pagecraft-test")
    monkeypatch.setattr(store, "_s3_client", lambda: fake)

    client = TestClient(app)
    created = client.post("/api/v1/documents/preview", files=[
        ("files", ("sample.png", make_image(), "image/png")),
    ])
    assert created.status_code == 200, created.text
    document = created.json()["document"]
    assert any(key.startswith(f"pagecraft/workspaces/{document['id']}/") for key in fake.objects)

    preview = client.get(document["pages"][0]["preview_url"])
    assert preview.status_code == 200
    assert preview.headers["content-type"].startswith("image/jpeg")

    exported = client.get(f"/api/v1/documents/{document['id']}/export")
    assert exported.status_code == 200
    assert exported.content.startswith(b"%PDF")
    assert not any(key.startswith(f"pagecraft/workspaces/{document['id']}/") for key in fake.objects)
