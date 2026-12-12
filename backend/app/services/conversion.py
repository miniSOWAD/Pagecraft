from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Iterable
from xml.sax.saxutils import escape

import fitz
from PIL import Image, ImageOps
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image as RLImage,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.core.config import settings
from app.services.store import new_id

ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".txt", ".docx", ".pptx"}
FONT_REGULAR = "PagecraftSans"
FONT_BOLD = "PagecraftSans-Bold"


def _register_fonts() -> None:
    if FONT_REGULAR in pdfmetrics.getRegisteredFontNames():
        return
    candidates = [
        ("/usr/share/fonts/truetype/freefont/FreeSans.ttf", "/usr/share/fonts/truetype/freefont/FreeSans.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
        ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ]
    for regular, bold in candidates:
        if Path(regular).exists():
            pdfmetrics.registerFont(TTFont(FONT_REGULAR, regular))
            pdfmetrics.registerFont(TTFont(FONT_BOLD, bold if Path(bold).exists() else regular))
            return
    # Built-in fonts are a safe last resort, although their Unicode coverage is limited.
    pdfmetrics.registerFontFamily("Helvetica", normal="Helvetica", bold="Helvetica-Bold")


def _styles() -> dict[str, ParagraphStyle]:
    _register_fonts()
    regular = FONT_REGULAR if FONT_REGULAR in pdfmetrics.getRegisteredFontNames() else "Helvetica"
    bold = FONT_BOLD if FONT_BOLD in pdfmetrics.getRegisteredFontNames() else "Helvetica-Bold"
    return {
        "body": ParagraphStyle("PagecraftBody", fontName=regular, fontSize=10, leading=15, textColor=colors.HexColor("#243247"), spaceAfter=7),
        "heading": ParagraphStyle("PagecraftHeading", fontName=bold, fontSize=20, leading=25, textColor=colors.HexColor("#17243B"), spaceBefore=8, spaceAfter=12),
        "subheading": ParagraphStyle("PagecraftSubheading", fontName=bold, fontSize=14, leading=19, textColor=colors.HexColor("#263B56"), spaceBefore=8, spaceAfter=7),
        "small": ParagraphStyle("PagecraftSmall", fontName=regular, fontSize=8, leading=11, textColor=colors.HexColor("#758398")),
        "center": ParagraphStyle("PagecraftCenter", fontName=regular, fontSize=10, leading=15, alignment=TA_CENTER, textColor=colors.HexColor("#243247")),
    }


def safe_filename(name: str | None) -> str:
    raw = Path(name or "upload").name
    cleaned = re.sub(r"[^A-Za-z0-9._ -]", "_", raw).strip(" .")
    return (cleaned or "upload")[:140]


def validate_upload_bytes(filename: str, content: bytes) -> None:
    extension = Path(filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise ValueError(f"{filename}: unsupported file type. Use PDF, image, TXT, DOCX, or PPTX.")
    if not content:
        raise ValueError(f"{filename}: the file is empty.")
    if extension == ".pdf" and not content[:1024].lstrip().startswith(b"%PDF"):
        raise ValueError(f"{filename}: this does not look like a valid PDF file.")
    if extension in {".docx", ".pptx"}:
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                required = "word/document.xml" if extension == ".docx" else "ppt/presentation.xml"
                if required not in archive.namelist():
                    raise ValueError
        except (zipfile.BadZipFile, ValueError):
            raise ValueError(f"{filename}: this {extension[1:].upper()} file appears to be invalid.")
    if extension in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}:
        try:
            with Image.open(io.BytesIO(content)) as image:
                image.verify()
        except Exception:
            raise ValueError(f"{filename}: this image could not be opened.")


def _find_libreoffice() -> str | None:
    if settings.libreoffice_bin and Path(settings.libreoffice_bin).exists():
        return settings.libreoffice_bin
    return shutil.which("libreoffice") or shutil.which("soffice")


def _libreoffice_to_pdf(source: Path, out_dir: Path) -> Path | None:
    binary = _find_libreoffice()
    if not binary:
        return None
    profile = out_dir / f"lo-profile-{uuid.uuid4().hex}"
    profile_uri = profile.resolve().as_uri()
    try:
        completed = subprocess.run(
            [binary, "--headless", "--nologo", "--nodefault", "--nolockcheck", "--norestore",
             f"-env:UserInstallation={profile_uri}", "--convert-to", "pdf", "--outdir", str(out_dir), str(source)],
            capture_output=True,
            text=True,
            timeout=settings.conversion_timeout_seconds,
            check=False,
        )
        output = out_dir / f"{source.stem}.pdf"
        if completed.returncode == 0 and output.exists() and output.stat().st_size > 0:
            return output
    except (subprocess.TimeoutExpired, OSError):
        pass
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    return None


def _save_pdf_page(source_pdf: Path, page_number: int, page_dir: Path, source_name: str, source_type: str, source_page: int) -> dict:
    src = fitz.open(source_pdf)
    try:
        page = src.load_page(page_number)
        page_doc = fitz.open()
        page_doc.insert_pdf(src, from_page=page_number, to_page=page_number)
        page_id = new_id()
        pdf_name = f"{page_id}.pdf"
        thumb_name = f"{page_id}-thumb.jpg"
        preview_name = f"{page_id}-preview.jpg"
        page_doc.save(page_dir / pdf_name, garbage=3, deflate=True)
        thumb_pix = page.get_pixmap(matrix=fitz.Matrix(0.36, 0.36), alpha=False)
        thumb_pix.save(page_dir / thumb_name)
        preview_pix = page.get_pixmap(matrix=fitz.Matrix(0.9, 0.9), alpha=False)
        preview_pix.save(page_dir / preview_name)
        item = {
            "id": page_id,
            "label": f"{Path(source_name).stem[:42]} · {source_page}",
            "source_name": source_name,
            "source_type": source_type,
            "source_page": source_page,
            "pdf_file": pdf_name,
            "thumb_file": thumb_name,
            "preview_file": preview_name,
            "width": round(page.rect.width, 2),
            "height": round(page.rect.height, 2),
        }
        page_doc.close()
        return item
    finally:
        src.close()


def _image_to_pdf(source: Path, output: Path) -> Path:
    with Image.open(source) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
        page_width, page_height = A4
        image_width, image_height = image.size
        max_width, max_height = page_width - 36 * mm, page_height - 36 * mm
        scale = min(max_width / image_width, max_height / image_height)
        target_w, target_h = image_width * scale, image_height * scale
        pdf = fitz.open()
        page = pdf.new_page(width=page_width, height=page_height)
        rect = fitz.Rect((page_width - target_w) / 2, (page_height - target_h) / 2, (page_width + target_w) / 2, (page_height + target_h) / 2)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG", optimize=True)
        page.insert_image(rect, stream=buffer.getvalue())
        pdf.save(output, garbage=3, deflate=True)
        pdf.close()
    return output


def _text_to_pdf(source: Path, output: Path) -> Path:
    text = source.read_bytes().decode("utf-8-sig", errors="replace")
    styles = _styles()
    story = [Paragraph(escape(source.stem), styles["heading"]), Spacer(1, 4)]
    for paragraph in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if paragraph.strip():
            # Break very long unbroken strings so reportlab can wrap them.
            story.append(Paragraph(escape(paragraph), styles["body"], bulletText=None))
        else:
            story.append(Spacer(1, 5))
    doc = SimpleDocTemplate(str(output), pagesize=A4, rightMargin=22 * mm, leftMargin=22 * mm, topMargin=20 * mm, bottomMargin=20 * mm, title=source.stem)
    doc.build(story)
    return output


def _docx_fallback_to_pdf(source: Path, output: Path) -> Path:
    from docx import Document
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    from docx.table import Table as DocxTable
    from docx.text.paragraph import Paragraph as DocxParagraph

    document = Document(source)
    styles = _styles()
    story: list = []
    body = document.element.body
    for child in body.iterchildren():
        if isinstance(child, CT_P):
            paragraph = DocxParagraph(child, document)
            value = paragraph.text.strip()
            if not value:
                story.append(Spacer(1, 4))
                continue
            style_name = (paragraph.style.name or "").lower() if paragraph.style else ""
            style = styles["heading"] if "title" in style_name or "heading 1" in style_name else styles["subheading"] if "heading" in style_name else styles["body"]
            if style is styles["body"] and ("list bullet" in style_name or "list number" in style_name):
                value = "• " + value
            story.append(Paragraph(escape(value), style))
        elif isinstance(child, CT_Tbl):
            table = DocxTable(child, document)
            rows = [[Paragraph(escape(cell.text), styles["small"]) for cell in row.cells] for row in table.rows]
            if rows:
                rendered = Table(rows, repeatRows=1, hAlign="LEFT")
                rendered.setStyle(TableStyle([
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#DCE3EB")),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F1F5F9")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                    ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]))
                story.extend([Spacer(1, 6), rendered, Spacer(1, 8)])
    if not story:
        story.append(Paragraph("This document contains no readable text.", styles["body"]))
    doc = SimpleDocTemplate(str(output), pagesize=A4, rightMargin=20 * mm, leftMargin=20 * mm, topMargin=18 * mm, bottomMargin=18 * mm, title=source.stem)
    doc.build(story)
    return output


def _pptx_fallback_to_pdf(source: Path, output: Path) -> Path:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    presentation = Presentation(source)
    width = presentation.slide_width / 914400 * 72
    height = presentation.slide_height / 914400 * 72
    c = canvas.Canvas(str(output), pagesize=(width, height), pageCompression=1)
    regular = FONT_REGULAR if FONT_REGULAR in pdfmetrics.getRegisteredFontNames() else "Helvetica"
    for slide in presentation.slides:
        bg = slide.background.fill
        c.setFillColor(colors.white)
        c.rect(0, 0, width, height, fill=1, stroke=0)
        for shape in sorted(slide.shapes, key=lambda item: (item.top, item.left)):
            x = shape.left / 914400 * 72
            y_top = shape.top / 914400 * 72
            w = shape.width / 914400 * 72
            h = shape.height / 914400 * 72
            y = height - y_top - h
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                try:
                    stream = io.BytesIO(shape.image.blob)
                    c.drawImage(ImageReader(stream), x, y, width=w, height=h, preserveAspectRatio=True, anchor="c", mask="auto")
                except Exception:
                    continue
            elif getattr(shape, "has_table", False):
                table = shape.table
                rows = [[cell.text.replace("\n", " ") for cell in row.cells] for row in table.rows]
                col_widths = [w / max(1, len(table.columns))] * max(1, len(table.columns))
                row_heights = [h / max(1, len(table.rows))] * max(1, len(table.rows))
                c.setStrokeColor(colors.HexColor("#CBD5E1"))
                for ri, row in enumerate(rows):
                    for ci, value in enumerate(row):
                        xx = x + sum(col_widths[:ci])
                        yy = height - y_top - sum(row_heights[:ri + 1])
                        c.rect(xx, yy, col_widths[ci], row_heights[ri], fill=0, stroke=1)
                        c.setFont(regular, 8)
                        c.setFillColor(colors.HexColor("#243247"))
                        c.drawString(xx + 5, yy + row_heights[ri] / 2 - 3, value[:80])
            elif getattr(shape, "has_text_frame", False) and shape.text.strip():
                text = shape.text.strip().replace("\x0b", "\n")
                lines = text.splitlines()
                font_size = 18
                try:
                    first = shape.text_frame.paragraphs[0]
                    if first.runs and first.runs[0].font.size:
                        font_size = max(7, min(38, first.runs[0].font.size.pt))
                except Exception:
                    pass
                c.saveState()
                c.setFillColor(colors.HexColor("#22324A"))
                text_obj = c.beginText(x + 5, height - y_top - font_size - 4)
                text_obj.setFont(regular, font_size)
                leading = font_size * 1.35
                for line in lines:
                    # Basic clipping keeps text inside its source shape on the fallback renderer.
                    text_obj.textLine(line[:160])
                c.drawText(text_obj)
                c.restoreState()
            elif getattr(shape, "has_text_frame", False):
                continue
        c.showPage()
    c.save()
    return output


def create_text_page_pdf(output: Path, title: str, content: str, blank: bool = False) -> Path:
    if blank:
        pdf = fitz.open()
        pdf.new_page(width=A4[0], height=A4[1])
        pdf.set_metadata({"title": title or "Blank page", "creator": "Pagecraft PDF Studio"})
        pdf.save(output, garbage=3, deflate=True)
        pdf.close()
        return output
    styles = _styles()
    story = []
    if title.strip():
        story.append(Paragraph(escape(title.strip()), styles["heading"]))
    for paragraph in content.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if paragraph.strip():
            story.append(Paragraph(escape(paragraph), styles["body"]))
        else:
            story.append(Spacer(1, 6))
    doc = SimpleDocTemplate(str(output), pagesize=A4, rightMargin=22 * mm, leftMargin=22 * mm, topMargin=22 * mm, bottomMargin=22 * mm, title=title or "Text page")
    doc.build(story)
    return output


def convert_file_to_pages(source: Path, original_name: str, page_dir: Path, max_pages: int | None = None) -> list[dict]:
    extension = source.suffix.lower()
    page_dir.mkdir(parents=True, exist_ok=True)
    intermediate_dir = page_dir.parent / f"convert-{uuid.uuid4().hex}"
    intermediate_dir.mkdir(parents=True, exist_ok=True)
    try:
        pdf_path: Path
        if extension == ".pdf":
            pdf_path = source
        elif extension in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}:
            pdf_path = _image_to_pdf(source, intermediate_dir / "converted.pdf")
        elif extension == ".txt":
            pdf_path = _libreoffice_to_pdf(source, intermediate_dir) or _text_to_pdf(source, intermediate_dir / "converted.pdf")
        elif extension in {".docx", ".pptx"}:
            converted = _libreoffice_to_pdf(source, intermediate_dir)
            if converted:
                pdf_path = converted
            elif extension == ".docx":
                pdf_path = _docx_fallback_to_pdf(source, intermediate_dir / "converted.pdf")
            else:
                pdf_path = _pptx_fallback_to_pdf(source, intermediate_dir / "converted.pdf")
        else:
            raise ValueError(f"{original_name}: unsupported file type.")

        pdf = fitz.open(pdf_path)
        try:
            if pdf.page_count == 0:
                raise ValueError(f"{original_name}: no pages were produced from this file.")
            if max_pages is not None and pdf.page_count > max_pages:
                raise ValueError(f"{original_name}: this file has {pdf.page_count} pages, but only {max_pages} more page(s) fit in this workspace.")
            pages = []
            for index in range(pdf.page_count):
                pages.append(_save_pdf_page(pdf_path, index, page_dir, original_name, extension.lstrip("."), index + 1))
            return pages
        finally:
            pdf.close()
    except fitz.FileDataError as exc:
        raise ValueError(f"{original_name}: the document could not be converted to PDF.") from exc
    finally:
        shutil.rmtree(intermediate_dir, ignore_errors=True)


def create_single_page_bundle(pdf_path: Path, page_dir: Path, label: str, source_type: str = "text") -> dict:
    pages = convert_file_to_pages(pdf_path, label, page_dir)
    if len(pages) != 1:
        raise ValueError("A manually added page must render as exactly one page.")
    return pages[0]
