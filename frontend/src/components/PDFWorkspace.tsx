"use client";

import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CloudUpload,
  Copy,
  Download,
  Eye,
  Files,
  Scissors,
  File,
  FileImage,
  FileText,
  FileType2,
  GripVertical,
  Images,
  LoaderCircle,
  LockKeyhole,
  Menu,
  MoreHorizontal,
  Move,
  Plus,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
  X,
  ZoomIn,
} from "lucide-react";
import { ChangeEvent, DragEvent, useEffect, useMemo, useRef, useState } from "react";
import { apiRequest, apiAssetUrl, API_ROOT } from "@/lib/api";

type Page = {
  id: string;
  index: number;
  label: string;
  source_name: string;
  source_type: string;
  source_page: number;
  width: number;
  height: number;
  preview_url: string;
  thumbnail_url: string;
};

type DocumentState = {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  page_count: number;
  pages: Page[];
};

type DocumentResponse = { document: DocumentState };
type CreateResponse = { document: DocumentState; message?: string };
type Phase = "home" | "converting" | "editor";

const ACCEPTED = ".pdf,.png,.jpg,.jpeg,.webp,.gif,.bmp,.tif,.tiff,.txt,.docx,.pptx";
const MAX_FILE_SIZE = 15 * 1024 * 1024;
const MAX_FILES = 10;
const CONVERTING_STEPS = ["Reading your files", "Building page previews", "Putting your workspace together"];

function formatBytes(bytes: number) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function extensionOf(file: File) {
  return file.name.split(".").pop()?.toLowerCase() || "file";
}

function FileGlyph({ extension }: { extension: string }) {
  if (["png", "jpg", "jpeg", "webp", "gif", "bmp", "tif", "tiff"].includes(extension)) return <FileImage size={18} />;
  if (extension === "pdf") return <FileType2 size={18} />;
  if (extension === "pptx") return <Images size={18} />;
  if (["docx", "txt"].includes(extension)) return <FileText size={18} />;
  return <File size={18} />;
}

function extensionColor(extension: string) {
  if (extension === "pdf") return "file-blue";
  if (extension === "pptx") return "file-orange";
  if (["docx", "txt"].includes(extension)) return "file-violet";
  return "file-green";
}

async function readError(error: unknown) {
  return error instanceof Error ? error.message : "Something went wrong. Please try again.";
}

export default function PDFWorkspace() {
  const [phase, setPhase] = useState<Phase>("home");
  const [document, setDocument] = useState<DocumentState | null>(null);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [activePageId, setActivePageId] = useState<string | null>(null);
  const [isDraggingOver, setIsDraggingOver] = useState(false);
  const [isBusy, setIsBusy] = useState(false);
  const [busyLabel, setBusyLabel] = useState("Working on your document…");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [statusIndex, setStatusIndex] = useState(0);
  const [addMenuOpen, setAddMenuOpen] = useState(false);
  const [textModalOpen, setTextModalOpen] = useState(false);
  const [moveModalOpen, setMoveModalOpen] = useState(false);
  const [deleteRangeModalOpen, setDeleteRangeModalOpen] = useState(false);
  const [fullPreviewOpen, setFullPreviewOpen] = useState(false);
  const [insertLocationModalOpen, setInsertLocationModalOpen] = useState(false);
  const [insertFileMode, setInsertFileMode] = useState<"all" | "pdf">("all");
  const [insertPosition, setInsertPosition] = useState("0");
  const [deleteFromPage, setDeleteFromPage] = useState("1");
  const [deleteToPage, setDeleteToPage] = useState("1");
  const [deleteRangeError, setDeleteRangeError] = useState("");
  const [movePosition, setMovePosition] = useState("0");
  const [textTitle, setTextTitle] = useState("A new page");
  const [textContent, setTextContent] = useState("");
  const [editingTitle, setEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState("");
  const [previewZoom, setPreviewZoom] = useState(100);
  const [uploadingFiles, setUploadingFiles] = useState<File[]>([]);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const mergeInputRef = useRef<HTMLInputElement>(null);
  const insertInputRef = useRef<HTMLInputElement>(null);
  const mergeInsertInputRef = useRef<HTMLInputElement>(null);
  const dragIdsRef = useRef<string[]>([]);

  const activePage = useMemo(
    () => document?.pages.find((page) => page.id === activePageId) || document?.pages[0] || null,
    [document, activePageId],
  );

  useEffect(() => {
    let active = true;
    const savedId = window.sessionStorage.getItem("pagecraft.activeDocument");
    if (savedId) {
      apiRequest<DocumentResponse>(`/documents/${savedId}`).then((result) => {
        if (!active) return;
        setDocument(result.document);
        setActivePageId(result.document.pages[0]?.id || null);
        setPhase("editor");
      }).catch(() => {
        window.sessionStorage.removeItem("pagecraft.activeDocument");
      });
    }
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (phase !== "converting") return;
    const interval = window.setInterval(() => setStatusIndex((current) => (current + 1) % CONVERTING_STEPS.length), 1250);
    return () => window.clearInterval(interval);
  }, [phase]);

  useEffect(() => {
    if (document) setTitleDraft(document.title);
  }, [document?.title]);

  function updateDocument(next: DocumentState) {
    setDocument(next);
    window.sessionStorage.setItem("pagecraft.activeDocument", next.id);
    setActivePageId((current) => next.pages.some((page) => page.id === current) ? current : next.pages[0]?.id || null);
    setSelectedIds((current) => new Set([...current].filter((id) => next.pages.some((page) => page.id === id))));
  }

  function validateFiles(files: File[]) {
    if (!files.length) return "Choose at least one file.";
    if (files.length > MAX_FILES) return `You can add up to ${MAX_FILES} files at a time.`;
    const oversized = files.find((file) => file.size > MAX_FILE_SIZE);
    if (oversized) return `${oversized.name} is larger than 15 MB.`;
    const totalBytes = files.reduce((total, file) => total + file.size, 0);
    if (totalBytes > 40 * 1024 * 1024) return "The selected files exceed the 40 MB total upload limit.";
    return "";
  }

  async function startProject(files: File[]) {
    const validationError = validateFiles(files);
    if (validationError) {
      setError(validationError);
      return;
    }
    setError("");
    setNotice("");
    setUploadingFiles(files);
    setStatusIndex(0);
    setPhase("converting");
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    try {
      const result = await apiRequest<CreateResponse>("/documents/preview", { method: "POST", body: form });
      setDocument(result.document);
      window.sessionStorage.setItem("pagecraft.activeDocument", result.document.id);
      setActivePageId(result.document.pages[0]?.id || null);
      setSelectedIds(new Set());
      setNotice("Your PDF draft is ready. Reorder pages, insert new content, or export when it feels right.");
      setPhase("editor");
    } catch (requestError) {
      setPhase("home");
      setError(await readError(requestError));
    } finally {
      setUploadingFiles([]);
    }
  }

  async function startMerge(files: File[]) {
    if (files.length < 2) {
      setError("Choose at least two PDF files to merge.");
      return;
    }
    const nonPdf = files.find((file) => extensionOf(file) !== "pdf");
    if (nonPdf) {
      setError(`${nonPdf.name} is not a PDF. The merge tool accepts PDF files only.`);
      return;
    }
    const validationError = validateFiles(files);
    if (validationError) {
      setError(validationError);
      return;
    }
    setError("");
    setNotice("");
    setUploadingFiles(files);
    setStatusIndex(0);
    setPhase("converting");
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    try {
      const result = await apiRequest<CreateResponse>("/documents/merge", { method: "POST", body: form });
      setDocument(result.document);
      window.sessionStorage.setItem("pagecraft.activeDocument", result.document.id);
      setActivePageId(result.document.pages[0]?.id || null);
      setSelectedIds(new Set());
      setNotice("Your PDFs have been merged in the selected order. You can now trim, preview, and add more pages.");
      setPhase("editor");
    } catch (requestError) {
      setPhase("home");
      setError(await readError(requestError));
    } finally {
      setUploadingFiles([]);
    }
  }

  function openInsertLocationModal(mode: "all" | "pdf" = "all") {
    if (!document) return;
    setInsertFileMode(mode);
    setInsertPosition(activePage ? String(activePage.index) : String(document.pages.length));
    setAddMenuOpen(false);
    setInsertLocationModalOpen(true);
  }

  function chooseInsertFiles() {
    setInsertLocationModalOpen(false);
    if (insertFileMode === "pdf") mergeInsertInputRef.current?.click();
    else insertInputRef.current?.click();
  }

  function onMergeInputChange(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files || []);
    event.target.value = "";
    void startMerge(files);
  }

  function onMergeInsertInputChange(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files || []);
    event.target.value = "";
    if (files.length < 2) {
      setError("Choose at least two PDF files to merge into this document.");
      return;
    }
    const nonPdf = files.find((file) => extensionOf(file) !== "pdf");
    if (nonPdf) {
      setError(`${nonPdf.name} is not a PDF. Choose PDF files only.`);
      return;
    }
    void insertFiles(files);
  }

  async function insertFiles(files: File[]) {
    if (!document) return;
    const validationError = validateFiles(files);
    if (validationError) {
      setError(validationError);
      return;
    }
    const position = Math.max(0, Math.min(document.pages.length, Number(insertPosition) || 0));
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    form.append("position", String(position));
    setIsBusy(true);
    setBusyLabel("Adding pages to your document…");
    setError("");
    setNotice("");
    try {
      const result = await apiRequest<CreateResponse & { inserted_count?: number }>(`/documents/${document.id}/pages/insert`, { method: "POST", body: form });
      updateDocument(result.document);
      const newIds = result.document.pages.slice(position, position + (result.inserted_count || files.length)).map((page) => page.id);
      setActivePageId(newIds[0] || result.document.pages[position]?.id || null);
      setNotice(`${result.inserted_count || files.length} ${result.inserted_count === 1 ? "page" : "pages"} inserted at the selected position.`);
    } catch (requestError) {
      setError(await readError(requestError));
    } finally {
      setIsBusy(false);
    }
  }

  async function addManualPage(pageType: "text" | "blank") {
    if (!document) return;
    const currentIndex = document.pages.findIndex((page) => page.id === activePageId);
    const position = currentIndex >= 0 ? currentIndex + 1 : document.pages.length;
    setIsBusy(true);
    setBusyLabel(pageType === "blank" ? "Adding a blank page…" : "Adding your text page…");
    setError("");
    try {
      const result = await apiRequest<CreateResponse & { inserted_count?: number }>(`/documents/${document.id}/pages`, {
        method: "POST",
        body: JSON.stringify({ position, page_type: pageType, title: pageType === "blank" ? "Blank page" : textTitle, content: pageType === "blank" ? "" : textContent }),
      });
      updateDocument(result.document);
      setActivePageId(result.document.pages[position]?.id || null);
      setTextModalOpen(false);
      setTextContent("");
      setNotice(pageType === "blank" ? "Blank page added." : "Text page added.");
    } catch (requestError) {
      setError(await readError(requestError));
    } finally {
      setIsBusy(false);
    }
  }

  async function persistOrder(nextPages: Page[]): Promise<boolean> {
    if (!document) return false;
    const previous = document;
    setDocument({ ...document, pages: nextPages.map((page, index) => ({ ...page, index: index + 1 })) });
    setError("");
    try {
      const result = await apiRequest<DocumentResponse>(`/documents/${document.id}/pages/order`, {
        method: "PUT",
        body: JSON.stringify({ page_ids: nextPages.map((page) => page.id) }),
      });
      updateDocument(result.document);
      setNotice("Page order updated.");
      return true;
    } catch (requestError) {
      setDocument(previous);
      setError(await readError(requestError));
      return false;
    }
  }

  function handleDragStart(event: DragEvent<HTMLDivElement>, pageId: string) {
    if (!document) return;
    const ids = selectedIds.has(pageId) ? document.pages.filter((page) => selectedIds.has(page.id)).map((page) => page.id) : [pageId];
    dragIdsRef.current = ids;
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", pageId);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>, targetId: string) {
    event.preventDefault();
    if (!document) return;
    const dragIds = dragIdsRef.current.length ? dragIdsRef.current : [event.dataTransfer.getData("text/plain")];
    dragIdsRef.current = [];
    if (!dragIds.length || dragIds.includes(targetId)) return;
    const moving = document.pages.filter((page) => dragIds.includes(page.id));
    const remaining = document.pages.filter((page) => !dragIds.includes(page.id));
    const targetIndex = remaining.findIndex((page) => page.id === targetId);
    if (!moving.length || targetIndex < 0) return;
    const reordered = [...remaining.slice(0, targetIndex), ...moving, ...remaining.slice(targetIndex)];
    void persistOrder(reordered);
  }

  async function moveSelected(direction: -1 | 1) {
    if (!document || selectedIds.size === 0) return;
    const reordered = [...document.pages];
    if (direction < 0) {
      for (let index = 1; index < reordered.length; index += 1) {
        if (selectedIds.has(reordered[index].id) && !selectedIds.has(reordered[index - 1].id)) {
          [reordered[index - 1], reordered[index]] = [reordered[index], reordered[index - 1]];
        }
      }
    } else {
      for (let index = reordered.length - 2; index >= 0; index -= 1) {
        if (selectedIds.has(reordered[index].id) && !selectedIds.has(reordered[index + 1].id)) {
          [reordered[index], reordered[index + 1]] = [reordered[index + 1], reordered[index]];
        }
      }
    }
    await persistOrder(reordered);
  }

  function openMoveModal() {
    if (!document || selectedIds.size === 0 || selectedIds.size === document.pages.length) return;
    setMovePosition("0");
    setMoveModalOpen(true);
  }

  async function moveSelectedToPosition() {
    if (!document || selectedIds.size === 0) return;
    const moving = document.pages.filter((page) => selectedIds.has(page.id));
    const remaining = document.pages.filter((page) => !selectedIds.has(page.id));
    const position = Math.max(0, Math.min(remaining.length, Number(movePosition) || 0));
    const reordered = [...remaining.slice(0, position), ...moving, ...remaining.slice(position)];
    const saved = await persistOrder(reordered);
    if (saved) {
      setSelectedIds(new Set());
      setMoveModalOpen(false);
    }
  }

  function toggleSelected(pageId: string, checked: boolean) {
    setSelectedIds((current) => {
      const next = new Set(current);
      if (checked) next.add(pageId);
      else next.delete(pageId);
      return next;
    });
  }

  async function deleteSelected() {
    if (!document || selectedIds.size === 0) return;
    if (document.pages.length <= selectedIds.size) {
      setError("Keep at least one page in your PDF.");
      return;
    }
    if (!window.confirm(`Delete ${selectedIds.size} selected ${selectedIds.size === 1 ? "page" : "pages"}? This cannot be undone.`)) return;
    setIsBusy(true);
    setBusyLabel("Removing selected pages…");
    try {
      const result = await apiRequest<CreateResponse & { deleted_count?: number }>(`/documents/${document.id}/pages`, {
        method: "DELETE",
        body: JSON.stringify({ page_ids: [...selectedIds] }),
      });
      updateDocument(result.document);
      setSelectedIds(new Set());
      setNotice(`${result.deleted_count || 0} pages removed. Review the updated PDF preview.`);
      setFullPreviewOpen(true);
    } catch (requestError) {
      setError(await readError(requestError));
    } finally {
      setIsBusy(false);
    }
  }

  async function deletePageRange() {
    if (!document) return;
    const fromPage = Number(deleteFromPage);
    const toPage = Number(deleteToPage);
    if (!Number.isInteger(fromPage) || !Number.isInteger(toPage) || fromPage < 1 || toPage < 1) {
      setDeleteRangeError("Enter valid page numbers for both the first and last page.");
      return;
    }
    if (fromPage > toPage) {
      setDeleteRangeError("The first page number must be less than or equal to the last page number.");
      return;
    }
    if (toPage > document.page_count) {
      setDeleteRangeError(`This document currently has ${document.page_count} pages.`);
      return;
    }
    if (toPage - fromPage + 1 >= document.page_count) {
      setDeleteRangeError("Keep at least one page in your PDF. Choose a smaller range.");
      return;
    }
    if (!window.confirm(`Delete pages ${fromPage} to ${toPage}? This cannot be undone.`)) return;

    setIsBusy(true);
    setBusyLabel(`Removing pages ${fromPage}–${toPage}…`);
    setError("");
    setDeleteRangeError("");
    setNotice("");
    try {
      const result = await apiRequest<CreateResponse & { deleted_count?: number }>(`/documents/${document.id}/pages/range`, {
        method: "DELETE",
        body: JSON.stringify({ from_page: fromPage, to_page: toPage }),
      });
      updateDocument(result.document);
      setSelectedIds(new Set());
      setDeleteRangeModalOpen(false);
      setNotice(`${result.deleted_count || toPage - fromPage + 1} pages removed. Review the updated PDF below.`);
      setFullPreviewOpen(true);
    } catch (requestError) {
      setDeleteRangeError(await readError(requestError));
    } finally {
      setIsBusy(false);
    }
  }

  async function saveTitle() {
    if (!document) return;
    const nextTitle = titleDraft.trim() || "Untitled document";
    setEditingTitle(false);
    if (nextTitle === document.title) return;
    try {
      const result = await apiRequest<DocumentResponse>(`/documents/${document.id}`, {
        method: "PATCH",
        body: JSON.stringify({ title: nextTitle }),
      });
      updateDocument(result.document);
    } catch (requestError) {
      setError(await readError(requestError));
      setTitleDraft(document.title);
    }
  }

  async function exportPdf() {
    if (!document) return;
    setIsBusy(true);
    setBusyLabel("Preparing your final PDF…");
    setError("");
    try {
      const response = await fetch(`${API_ROOT}/documents/${document.id}/export`);
      if (!response.ok) {
        let message = `Could not export your PDF (${response.status}).`;
        try { const payload = await response.json(); message = payload.detail || message; } catch { /* ignored */ }
        throw new Error(message);
      }
      const blob = await response.blob();
      const disposition = response.headers.get("Content-Disposition") || "";
      const filename = disposition.match(/filename="?([^";]+)"?/i)?.[1] || `${document.title.replace(/[^a-z0-9_-]+/gi, "-")}.pdf`;
      const url = URL.createObjectURL(blob);
      const link = window.document.createElement("a");
      link.href = url;
      link.download = filename;
      window.document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      // The API removes the temporary workspace after the PDF response finishes.
      // Clear the browser's resume pointer immediately so a refresh starts clean.
      window.sessionStorage.removeItem("pagecraft.activeDocument");
      setDocument(null);
      setSelectedIds(new Set());
      setActivePageId(null);
      setPhase("home");
      setNotice("Your PDF download has started. The temporary workspace has been deleted.");
    } catch (requestError) {
      setError(await readError(requestError));
    } finally {
      setIsBusy(false);
    }
  }

  function resetWorkspace() {
    const previousId = document?.id;
    window.sessionStorage.removeItem("pagecraft.activeDocument");
    if (previousId) void apiRequest(`/documents/${previousId}`, { method: "DELETE" }).catch(() => undefined);
    setDocument(null);
    setSelectedIds(new Set());
    setActivePageId(null);
    setPhase("home");
    setError("");
    setNotice("");
    setAddMenuOpen(false);
    setTextModalOpen(false);
    setMoveModalOpen(false);
    setDeleteRangeModalOpen(false);
    setFullPreviewOpen(false);
    setInsertLocationModalOpen(false);
    setPreviewZoom(100);
  }

  function onInputChange(event: ChangeEvent<HTMLInputElement>, insert = false) {
    const files = Array.from(event.target.files || []);
    event.target.value = "";
    if (insert) void insertFiles(files);
    else void startProject(files);
  }

  function onDropUpload(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setIsDraggingOver(false);
    void startProject(Array.from(event.dataTransfer.files || []));
  }

  const pageRangeLabel = selectedIds.size > 0 ? `${selectedIds.size} selected` : `${document?.page_count || 0} pages`;

  if (phase === "converting") {
    return (
      <main className="processing-screen">
        <div className="processing-orbit"><div className="orbit-ring" /><div className="orbit-core"><FileType2 size={34} /></div><span className="orbit-dot orbit-dot-one" /><span className="orbit-dot orbit-dot-two" /></div>
        <span className="eyebrow">PAGECRAFT IS ON IT</span>
        <h1>Making room for<br /><em>your best work.</em></h1>
        <p className="processing-copy">We’re converting your files into a clean, page-by-page workspace.</p>
        <div className="processing-progress"><span /></div>
        <div className="processing-status"><LoaderCircle size={15} className="spin" /> {CONVERTING_STEPS[statusIndex]}</div>
        <div className="processing-files">
          {uploadingFiles.slice(0, 4).map((file) => <div key={`${file.name}-${file.size}`}><span className={`file-glyph ${extensionColor(extensionOf(file))}`}><FileGlyph extension={extensionOf(file)} /></span><span>{file.name}</span><small>{formatBytes(file.size)}</small><CheckCircle2 size={15} /></div>)}
          {uploadingFiles.length > 4 && <p>+ {uploadingFiles.length - 4} more files</p>}
        </div>
      </main>
    );
  }

  if (phase === "editor" && document) {
    return (
      <main className="editor-shell">
        <header className="editor-header">
          <div className="editor-brand-group">
            <button type="button" className="back-home" onClick={resetWorkspace} aria-label="Back to start"><ArrowLeft size={17} /></button>
            <div className="brand-mark small-mark"><span className="brand-fold" />P</div>
            <div className="editor-brand-copy"><strong>pagecraft</strong><span>PDF STUDIO</span></div>
            <span className="header-divider" />
            <div className="doc-title-wrap">
              {editingTitle ? <input autoFocus value={titleDraft} onChange={(event) => setTitleDraft(event.target.value)} onBlur={() => void saveTitle()} onKeyDown={(event) => { if (event.key === "Enter") void saveTitle(); if (event.key === "Escape") { setTitleDraft(document.title); setEditingTitle(false); } }} aria-label="Document title" /> : <button className="doc-title-button" onClick={() => setEditingTitle(true)} title="Rename document">{document.title}<span className="title-pencil">✎</span></button>}
              <span className="doc-saved"><span /> Workspace ready</span>
            </div>
          </div>
          <div className="editor-header-actions">
            <button type="button" className="new-file-button" onClick={resetWorkspace}><Plus size={16} /><span>New PDF</span></button>
            <button type="button" className="new-file-button full-preview-trigger" onClick={() => setFullPreviewOpen(true)} disabled={isBusy}><Eye size={15} /><span>Preview PDF</span></button>
            <button type="button" className="export-button" onClick={() => void exportPdf()} disabled={isBusy}><Download size={16} /> <span>Export PDF</span></button>
          </div>
        </header>

        <div className="editor-toolbar">
          <div className="toolbar-left">
            <div className="toolbar-document-label"><span className="toolbar-pdf-icon"><FileType2 size={15} /></span><span>EDIT DOCUMENT</span></div>
            <span className="toolbar-separator" />
            <span className="page-count-label">{pageRangeLabel}</span>
          </div>
          <div className="toolbar-actions">
            <div className="add-menu-wrap">
              <button type="button" className="toolbar-add-button" onClick={() => setAddMenuOpen((open) => !open)} aria-expanded={addMenuOpen}><Plus size={16} /> Add pages <ChevronDown size={14} /></button>
              {addMenuOpen && <div className="add-menu">
                <button type="button" onClick={() => openInsertLocationModal("all")}><Upload size={16} /><span><strong>Upload files</strong><small>Insert after any page</small></span></button>
                <button type="button" onClick={() => openInsertLocationModal("pdf")}><Files size={16} /><span><strong>Merge PDFs</strong><small>Combine PDFs at any position</small></span></button>
                <button type="button" onClick={() => { setAddMenuOpen(false); setTextModalOpen(true); }}><FileText size={16} /><span><strong>Text page</strong><small>Add a page with your text</small></span></button>
                <button type="button" onClick={() => { setAddMenuOpen(false); void addManualPage("blank"); }}><Plus size={16} /><span><strong>Blank page</strong><small>Add an empty canvas</small></span></button>
              </div>}
            </div>
            <button type="button" className="toolbar-icon-button" onClick={() => void moveSelected(-1)} disabled={selectedIds.size === 0} title="Move selected pages earlier"><ArrowUp size={16} /><span className="toolbar-label">Move up</span></button>
            <button type="button" className="toolbar-icon-button" onClick={() => void moveSelected(1)} disabled={selectedIds.size === 0} title="Move selected pages later"><ArrowDown size={16} /><span className="toolbar-label">Move down</span></button>
            <button type="button" className="toolbar-icon-button" onClick={() => { const pageNumber = activePage?.index || 1; setDeleteFromPage(String(pageNumber)); setDeleteToPage(String(pageNumber)); setDeleteRangeError(""); setDeleteRangeModalOpen(true); }} title="Delete a page range"><Scissors size={16} /><span className="toolbar-label">Trim range</span></button>
            <button type="button" className="toolbar-icon-button danger-icon" onClick={() => void deleteSelected()} disabled={selectedIds.size === 0} title="Delete selected pages"><Trash2 size={16} /><span className="toolbar-label">Delete</span></button>
          </div>
        </div>

        {(error || notice) && <div className={`editor-alert ${error ? "alert-error" : "alert-success"}`} role="status"><span>{error || notice}</span><button type="button" onClick={() => { setError(""); setNotice(""); }} aria-label="Dismiss message"><X size={15} /></button></div>}

        <section className="workspace-grid">
          <aside className="pages-panel">
            <div className="panel-heading"><div><span className="panel-kicker">YOUR DOCUMENT</span><h2>Pages <span>{document.page_count}</span></h2></div><button type="button" className="panel-more" onClick={() => setSelectedIds(selectedIds.size === document.pages.length ? new Set() : new Set(document.pages.map((page) => page.id)))} title="Select all pages"><MoreHorizontal size={19} /></button></div>
            <div className="pages-hint"><GripVertical size={14} /> Drag pages to reorder. Select several to move them together.</div>
            <div className="page-list" aria-label="Document pages">
              {document.pages.map((page) => (
                <div key={page.id} className={`page-card ${activePage?.id === page.id ? "page-card-active" : ""} ${selectedIds.has(page.id) ? "page-card-selected" : ""}`} draggable onDragStart={(event) => handleDragStart(event, page.id)} onDragOver={(event) => event.preventDefault()} onDrop={(event) => handleDrop(event, page.id)} onClick={() => setActivePageId(page.id)}>
                  <label className="page-checkbox" onClick={(event) => event.stopPropagation()}>
                    <input type="checkbox" checked={selectedIds.has(page.id)} onChange={(event) => toggleSelected(page.id, event.target.checked)} aria-label={`Select page ${page.index}`} />
                    <span />
                  </label>
                  <div className="page-thumb-wrap"><span className="page-number">{page.index}</span><img src={apiAssetUrl(page.thumbnail_url)} alt={`Preview of page ${page.index}`} loading="lazy" /></div>
                  <div className="page-card-meta"><strong>{page.label || `Page ${page.index}`}</strong><small>{page.source_name}</small></div>
                  <span className="page-drag-handle"><GripVertical size={15} /></span>
                </div>
              ))}
              <button type="button" className="page-add-card" onClick={() => setAddMenuOpen(true)}><span><Plus size={18} /></span><strong>Add another page</strong><small>Upload, write or start blank</small></button>
            </div>
            <div className="pages-panel-footer"><ShieldCheck size={14} /> Your working files are temporary</div>
          </aside>

          <section className="preview-panel">
            <div className="preview-panel-top"><div><span className="panel-kicker">LIVE PREVIEW</span><strong>{activePage ? `Page ${activePage.index} of ${document.page_count}` : "No page selected"}</strong></div><div className="preview-controls"><button type="button" onClick={() => setPreviewZoom((zoom) => Math.max(70, zoom - 10))} aria-label="Zoom out">−</button><span>{previewZoom}%</span><button type="button" onClick={() => setPreviewZoom((zoom) => Math.min(130, zoom + 10))} aria-label="Zoom in"><ZoomIn size={15} /></button></div></div>
            <div className="paper-stage">
              {activePage ? <div className="paper-frame" style={{ width: `${previewZoom}%` }}><img src={apiAssetUrl(activePage.preview_url)} alt={`Full preview of page ${activePage.index}`} /></div> : <div className="empty-preview"><FileType2 size={34} /><p>Your page preview will appear here.</p></div>}
            </div>
            <div className="preview-bottom"><span><span className="status-dot" /> Preview is up to date</span><span>{activePage ? `${Math.round(activePage.width)} × ${Math.round(activePage.height)} pt` : ""}</span></div>
          </section>

          <aside className="inspector-panel">
            <div className="inspector-heading"><span className="panel-kicker">PAGE DETAILS</span><h2>At a glance</h2></div>
            {activePage ? <div className="details-card">
              <div className="detail-preview"><img src={apiAssetUrl(activePage.thumbnail_url)} alt="Selected page thumbnail" /></div>
              <div className="detail-main"><strong>Page {activePage.index}</strong><span>{activePage.label || "Untitled page"}</span></div>
              <div className="detail-list"><div><span>Original file</span><strong title={activePage.source_name}>{activePage.source_name}</strong></div><div><span>File type</span><strong>{activePage.source_type.toUpperCase()}</strong></div><div><span>Page size</span><strong>{Math.round(activePage.width)} × {Math.round(activePage.height)} pt</strong></div></div>
            </div> : <p className="muted-empty">Choose a page to see its details.</p>}
            <div className="inspector-actions"><span className="panel-kicker">QUICK ACTIONS</span><button type="button" onClick={openMoveModal} disabled={selectedIds.size === 0 || selectedIds.size === document.pages.length}><Move size={15} /> Move selection to…</button><button type="button" onClick={() => void moveSelected(-1)} disabled={selectedIds.size === 0}><ArrowUp size={15} /> Move selection earlier</button><button type="button" onClick={() => void moveSelected(1)} disabled={selectedIds.size === 0}><ArrowDown size={15} /> Move selection later</button><button type="button" onClick={() => { setAddMenuOpen(true); window.scrollTo({ top: 0, behavior: "smooth" }); }}><Plus size={15} /> Insert a new page</button></div>
            <div className="editor-tip"><span><Sparkles size={15} /></span><div><strong>A little page magic</strong><p>Merge PDFs, trim a page range, then insert pages anywhere in the updated document.</p></div></div>
            <div className="privacy-note"><LockKeyhole size={14} /><span>Files are deleted after download. Unfinished workspaces expire after 2 hours.</span></div>
          </aside>
        </section>

        <input ref={insertInputRef} type="file" accept={ACCEPTED} multiple hidden onChange={(event) => onInputChange(event, true)} />
        <input ref={mergeInsertInputRef} type="file" accept=".pdf,application/pdf" multiple hidden onChange={onMergeInsertInputChange} />
        <input ref={fileInputRef} type="file" accept={ACCEPTED} multiple hidden onChange={(event) => onInputChange(event)} />
      <input ref={mergeInputRef} type="file" accept=".pdf,application/pdf" multiple hidden onChange={onMergeInputChange} />

        {insertLocationModalOpen && document && <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setInsertLocationModalOpen(false); }}><section className="text-page-modal" role="dialog" aria-modal="true" aria-labelledby="insert-location-title"><div className="modal-top"><span className="modal-icon">{insertFileMode === "pdf" ? <Files size={18} /> : <Upload size={18} />}</span><button type="button" onClick={() => setInsertLocationModalOpen(false)} aria-label="Close"><X size={19} /></button></div><span className="panel-kicker">INSERT PAGES</span><h2 id="insert-location-title">Choose where pages belong.</h2><p>{insertFileMode === "pdf" ? "Select two or more PDFs. Their pages will be combined in the order you choose and inserted together." : "Choose a position, then select one or more files to add to your PDF."}</p><label>Insert position<select value={insertPosition} onChange={(event) => setInsertPosition(event.target.value)}><option value="0">At the beginning (before page 1)</option>{document.pages.map((page) => <option key={page.id} value={page.index}>After page {page.index} · {page.label}</option>)}</select></label><div className="modal-footer"><span>{document.page_count} current pages</span><button type="button" className="export-button" onClick={chooseInsertFiles}><Upload size={15} /> Choose {insertFileMode === "pdf" ? "PDFs" : "files"}</button></div></section></div>}

        {deleteRangeModalOpen && document && <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setDeleteRangeModalOpen(false); }}><section className="text-page-modal" role="dialog" aria-modal="true" aria-labelledby="delete-range-title"><div className="modal-top"><span className="modal-icon"><Scissors size={18} /></span><button type="button" onClick={() => setDeleteRangeModalOpen(false)} aria-label="Close"><X size={19} /></button></div><span className="panel-kicker">TRIM YOUR PDF</span><h2 id="delete-range-title">Remove a page range.</h2><p>Enter the first page (n) and last page (m). Both page numbers are included in the deletion.</p><div className="range-inputs"><label>From page (n)<input type="number" min="1" max={document.page_count} value={deleteFromPage} onChange={(event) => setDeleteFromPage(event.target.value)} /></label><label>To page (m)<input type="number" min="1" max={document.page_count} value={deleteToPage} onChange={(event) => setDeleteToPage(event.target.value)} /></label></div><div className="range-note">Current document: {document.page_count} pages. At least one page must remain.</div>{deleteRangeError && <div className="range-error" role="alert">{deleteRangeError}</div>}<div className="modal-footer"><span>Deleted pages cannot be restored</span><button type="button" className="export-button" onClick={() => void deletePageRange()} disabled={isBusy}><Scissors size={15} /> Delete range</button></div></section></div>}

        {fullPreviewOpen && document && <div className="modal-backdrop preview-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setFullPreviewOpen(false); }}><section className="full-preview-modal" role="dialog" aria-modal="true" aria-labelledby="full-preview-title"><header className="full-preview-header"><div><span className="panel-kicker">CURRENT DOCUMENT</span><h2 id="full-preview-title">{document.title}</h2><span>{document.page_count} pages · Updated PDF preview</span></div><div className="full-preview-actions"><button type="button" className="new-file-button" onClick={() => { setFullPreviewOpen(false); openInsertLocationModal("all"); }}><Plus size={15} /><span>Insert pages</span></button><button type="button" className="export-button" onClick={() => setFullPreviewOpen(false)}><X size={15} /><span>Close preview</span></button></div></header><iframe key={`${document.id}-${document.updated_at}`} className="full-pdf-frame" title="Full PDF preview" src={apiAssetUrl(`${API_ROOT}/documents/${document.id}/preview?updated=${encodeURIComponent(document.updated_at)}`)} /></section></div>}

        {textModalOpen && <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setTextModalOpen(false); }}><section className="text-page-modal" role="dialog" aria-modal="true" aria-labelledby="text-page-title"><div className="modal-top"><span className="modal-icon"><FileText size={18} /></span><button type="button" onClick={() => setTextModalOpen(false)} aria-label="Close"><X size={19} /></button></div><span className="panel-kicker">INSERT CONTENT</span><h2 id="text-page-title">Give this page a purpose.</h2><p>Add a simple text page right after the page you have selected.</p><label>Page heading<input value={textTitle} onChange={(event) => setTextTitle(event.target.value)} maxLength={120} placeholder="e.g. Notes and references" /></label><label>Your content<textarea value={textContent} onChange={(event) => setTextContent(event.target.value)} rows={7} maxLength={12000} placeholder="Write anything you want to add to the PDF…" /></label><div className="modal-footer"><span>{textContent.length.toLocaleString()} / 12,000</span><button type="button" className="export-button" onClick={() => void addManualPage("text")} disabled={isBusy || (!textTitle.trim() && !textContent.trim())}><Plus size={16} /> Add page</button></div></section></div>}
        {moveModalOpen && document && <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setMoveModalOpen(false); }}><section className="text-page-modal move-page-modal" role="dialog" aria-modal="true" aria-labelledby="move-pages-title"><div className="modal-top"><span className="modal-icon"><Move size={18} /></span><button type="button" onClick={() => setMoveModalOpen(false)} aria-label="Close"><X size={19} /></button></div><span className="panel-kicker">REORDER PAGES</span><h2 id="move-pages-title">Move this group together.</h2><p>{selectedIds.size} selected {selectedIds.size === 1 ? "page" : "pages"} will keep their current order. Choose where the group should land.</p><label>Place selected pages<select value={movePosition} onChange={(event) => setMovePosition(event.target.value)}><option value="0">At the beginning</option>{document.pages.filter((page) => !selectedIds.has(page.id)).map((page, index) => <option key={page.id} value={index + 1}>After page {page.index} · {page.label}</option>)}</select></label><div className="modal-footer"><span>{selectedIds.size} pages selected</span><button type="button" className="export-button" onClick={() => void moveSelectedToPosition()} disabled={isBusy}><Move size={15} /> Move pages</button></div></section></div>}

        {isBusy && <div className="busy-overlay"><LoaderCircle className="spin" size={20} /><span>{busyLabel}</span></div>}
      </main>
    );
  }

  return (
    <main className="landing-shell">
      <header className="site-header">
        <div className="site-header-inner">
          <a href="#top" className="brand-lockup" aria-label="Pagecraft home"><span className="brand-mark"><span className="brand-fold" />P</span><span className="brand-name">pagecraft</span><span className="brand-divider" /><span className="brand-product">PDF STUDIO</span></a>
          <nav className="desktop-nav" aria-label="Main navigation"><a href="#how-it-works">How it works</a><a href="#features">Why Pagecraft</a><a href="#privacy">Privacy first</a></nav>
          <button type="button" className="header-start-button" onClick={() => fileInputRef.current?.click()}>Create a PDF <ArrowRight size={15} /></button>
        </div>
      </header>

      {notice && <div className="landing-alert alert-success" role="status"><span>{notice}</span><button type="button" onClick={() => setNotice("")} aria-label="Dismiss message"><X size={15} /></button></div>}

      <section className="hero-section" id="top">
        <div className="hero-copy">
          <div className="hero-kicker"><span className="kicker-sparkle"><Sparkles size={13} /></span> YOUR FILES. YOUR FLOW. ONE BEAUTIFUL PDF.</div>
          <h1>Make every page<br />fall <em>into place.</em></h1>
          <p className="hero-description">Bring your images, documents, slides and notes together. Shape the story page by page, then export a PDF that’s ready to share.</p>
          <div className="hero-benefits"><span><Check size={14} /> No account needed</span><span><Check size={14} /> Arrange pages your way</span><span><Check size={14} /> Free to get started</span></div>
        </div>
        <div className="hero-art" aria-label="Illustration of an organized PDF document">
          <div className="art-orbit orbit-a" /><div className="art-orbit orbit-b" />
          <div className="floating-tag tag-top"><span className="tag-dot" /> All in one place</div>
          <div className="document-stack stack-back"><span /><span /><span /></div>
          <div className="document-stack stack-middle"><span /><span /><span /><span /></div>
          <div className="document-sheet"><div className="sheet-header"><span className="sheet-logo">P.</span><span className="sheet-menu">•••</span></div><div className="sheet-cover-art"><div className="cover-circle" /><div className="cover-line cover-line-one" /><div className="cover-line cover-line-two" /><div className="cover-line cover-line-three" /></div><div className="sheet-content"><i /><i /><i /><i /></div><div className="sheet-page-no">01 / 08</div></div>
          <div className="floating-tag tag-bottom"><CheckCircle2 size={14} /> Looks just right</div>
          <div className="art-spark spark-one">✳</div><div className="art-spark spark-two">✦</div>
        </div>
      </section>

      <section className="upload-section" aria-label="Upload files">
        <div className={`upload-card ${isDraggingOver ? "upload-card-active" : ""}`} onDragEnter={(event) => { event.preventDefault(); setIsDraggingOver(true); }} onDragOver={(event) => event.preventDefault()} onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node)) setIsDraggingOver(false); }} onDrop={onDropUpload}>
          <div className="upload-icon-wrap"><CloudUpload size={25} strokeWidth={1.8} /></div>
          <div className="upload-heading"><h2>Start with your files.</h2><p>Drop them here, or browse from your device.</p></div>
          <div className="upload-button-row"><button type="button" className="upload-primary-button" onClick={() => fileInputRef.current?.click()}><Plus size={17} /> Create PDF <ArrowRight size={15} /></button><button type="button" className="upload-merge-button" onClick={() => mergeInputRef.current?.click()}><Files size={16} /> Merge PDFs</button></div>
          <div className="upload-formats"><span>WE WORK WITH</span><i className="format-pill format-pdf">PDF</i><i className="format-pill format-doc">DOCX</i><i className="format-pill format-ppt">PPTX</i><i className="format-pill format-txt">TXT</i><i className="format-pill format-image">JPG · PNG · WEBP</i></div>
          <div className="upload-limit">Up to 10 files · 15 MB per file · 40 MB total</div>
        </div>
        {error && <div className="landing-alert" role="alert"><span>{error}</span><button type="button" onClick={() => setError("")}><X size={15} /></button></div>}
        <div className="upload-footnote"><LockKeyhole size={14} /> Your files stay private. They are deleted after download; unfinished workspaces expire after 2 hours.</div>
      </section>

      <section className="workflow-section" id="how-it-works">
        <div className="section-heading"><span className="section-kicker">A BETTER WAY TO BUILD A PDF</span><h2>From scattered files<br />to a <em>finished story.</em></h2><p>Everything you need to get your pages in the right order, without the complicated software.</p></div>
        <div className="workflow-steps"><article className="workflow-step"><span className="step-number">01</span><div className="step-icon step-blue"><Upload size={19} /></div><h3>Bring it all together</h3><p>Upload documents, slides, pictures and text files—even in one mixed batch.</p><div className="step-visual upload-mini"><span><FileText size={16} /> report.docx</span><span><Images size={16} /> slides.pptx</span><span><FileImage size={16} /> photos.jpg</span></div></article><article className="workflow-step"><span className="step-number">02</span><div className="step-icon step-lilac"><Move size={19} /></div><h3>Make it yours</h3><p>See every page, move one or many at once, and insert more content wherever it belongs.</p><div className="step-visual page-mini"><i /><i className="mini-active" /><i /><i /><span><ArrowRight size={13} /></span></div></article><article className="workflow-step"><span className="step-number">03</span><div className="step-icon step-mint"><Download size={19} /></div><h3>Take it with you</h3><p>Export your arranged pages into a single, ready-to-share PDF file.</p><div className="step-visual export-mini"><span className="mini-pdf-icon">PDF</span><strong>your-document.pdf</strong><CheckCircle2 size={18} /></div></article></div>
      </section>

      <section className="feature-strip" id="features"><div className="feature-strip-copy"><span className="section-kicker">MADE FOR THE WAY YOU WORK</span><h2>Small details.<br /><em>Big difference.</em></h2></div><div className="feature-item"><span><Move size={17} /></span><div><strong>Move pages in groups</strong><p>Select several pages and drag them together into a new place.</p></div></div><div className="feature-item"><span><Plus size={17} /></span><div><strong>Merge and insert</strong><p>Combine PDFs, then place new files, blank pages or text anywhere.</p></div></div><div className="feature-item"><span><ShieldCheck size={17} /></span><div><strong>Privacy by default</strong><p>No account required. Temporary workspaces clear themselves.</p></div></div></section>

      <footer className="site-footer" id="privacy"><a href="#top" className="footer-brand"><span className="brand-mark"><span className="brand-fold" />P</span><strong>pagecraft</strong></a><span>Thoughtfully put together, page by page.</span><span className="footer-privacy"><LockKeyhole size={13} /> Files are deleted after download; unfinished workspaces expire after 2 hours</span><span className="footer-copyright">© {new Date().getFullYear()} Pagecraft</span></footer>
      <input ref={fileInputRef} type="file" accept={ACCEPTED} multiple hidden onChange={(event) => onInputChange(event)} />
      <input ref={mergeInputRef} type="file" accept=".pdf,application/pdf" multiple hidden onChange={onMergeInputChange} />
    </main>
  );
}
