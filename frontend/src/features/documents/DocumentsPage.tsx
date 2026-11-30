import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  Cpu,
  Download,
  ExternalLink,
  FileCheck2,
  FilePlus2,
  FileText,
  FolderInput,
  History,
  Link2,
  Plus,
  ScanText,
  Search,
  ShieldCheck,
  Tags,
  Trash2,
} from "lucide-react";
import { api } from "../../api/client";
import { Modal } from "../../components/Modal";
import { DocumentItem } from "../../types";
import { DocumentUploadModal } from "./DocumentUploadModal";
import { FamilyFolderImportModal } from "./FamilyFolderImportModal";
import { KeywordRulesEditor } from "./KeywordRulesEditor";
import { PdfViewer } from "./PdfViewer";

interface Props {
  vaultOnline: boolean;
  initialDocumentId?: number | null;
  onOpenApplication: (appId: number) => void;
  onAnalyzeDocument?: (docId: number) => void;
}

const DOCX_MIME_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
const XLSX_MIME_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const PNG_MIME_TYPE = "image/png";
const JPEG_MIME_TYPE = "image/jpeg";
const isImageMime = (mime?: string) => mime === PNG_MIME_TYPE || mime === JPEG_MIME_TYPE;

const DOC_CATEGORIES = [
  "Office Action",
  "Filing",
  "Quotation",
  "Invoice",
  "Receipt",
  "Email",
  "Draft",
  "Assignment",
  "Correspondence",
  "Prior Art",
  "Sequence Listing",
  "Other",
];

function renderSnippet(snippet: string) {
  const parts = snippet.split(/(\[\[MATCH\]\].*?\[\[\/MATCH\]\])/g);
  return parts.map((part, i) => {
    if (part.startsWith("[[MATCH]]") && part.endsWith("[[/MATCH]]")) {
      const inner = part.slice("[[MATCH]]".length, -("[[/MATCH]]".length));
      return (
        <mark key={i} className="rounded bg-amber-200/80 px-0.5 font-semibold text-slate-900">
          {inner}
        </mark>
      );
    }
    return <span key={i}>{part}</span>;
  });
}

export const DocumentsPage: React.FC<Props> = ({
  vaultOnline,
  initialDocumentId,
  onOpenApplication,
  onAnalyzeDocument,
}) => {
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(initialDocumentId || null);
  const [detail, setDetail] = useState<DocumentItem | null>(null);
  const [viewerPage, setViewerPage] = useState<number>(1);
  const [inspectorTab, setInspectorTab] = useState<"viewer" | "metadata" | "text" | "versions">("viewer");

  const [families, setFamilies] = useState<any[]>([]);
  const [applications, setApplications] = useState<any[]>([]);

  // Search & filters
  const [searchInput, setSearchInput] = useState("");
  const [activeQuery, setActiveQuery] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [familyFilter, setFamilyFilter] = useState("");
  const [appFilter, setAppFilter] = useState("");
  const [ocrOnly, setOcrOnly] = useState(false);
  const [latestOnly, setLatestOnly] = useState(true);

  const [uploadOpen, setUploadOpen] = useState(false);
  const [importModalOpen, setImportModalOpen] = useState(false);
  const [keywordModalOpen, setKeywordModalOpen] = useState(false);
  const [versionModalOpen, setVersionModalOpen] = useState(false);
  const [versionFile, setVersionFile] = useState<File | null>(null);
  const [versionNotes, setVersionNotes] = useState("");
  const [versionForceOcr, setVersionForceOcr] = useState(false);

  const [linkAppId, setLinkAppId] = useState("");
  const [linkFamId, setLinkFamId] = useState("");
  const [editForm, setEditForm] = useState({
    title: "",
    document_type: "",
    document_date: "",
    tags: "",
    notes: "",
  });

  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [verifyAllReport, setVerifyAllReport] = useState<any | null>(null);
  const [busyAction, setBusyAction] = useState(false);

  const loadList = async (preserveId?: number | null) => {
    const [docs, fams, apps] = await Promise.all([
      api.getDocuments({
        q: activeQuery || undefined,
        document_type: typeFilter || undefined,
        family_id: familyFilter ? Number(familyFilter) : undefined,
        application_id: appFilter ? Number(appFilter) : undefined,
        latest_only: latestOnly,
        ocr_only: ocrOnly,
      }),
      api.getFamilies(),
      api.getApplications(),
    ]);
    setDocuments(docs);
    setFamilies(fams);
    setApplications(apps);
    const nextId = preserveId ?? selectedId;
    if (nextId && docs.some((d) => d.id === nextId)) {
      setSelectedId(nextId);
    } else if (docs.length > 0 && (!nextId || !docs.some((d) => d.id === nextId))) {
      setSelectedId(docs[0].id);
      setViewerPage(docs[0].matched_page || 1);
    } else if (docs.length === 0) {
      setSelectedId(null);
      setDetail(null);
    }
  };

  const loadDetail = async (id: number) => {
    const d = await api.getDocumentDetail(id);
    setDetail(d);
    setEditForm({
      title: d.title || "",
      document_type: d.document_type || "Other",
      document_date: d.document_date || "",
      tags: d.tags || "",
      notes: d.notes || "",
    });
  };

  useEffect(() => {
    loadList(initialDocumentId);
  }, [activeQuery, typeFilter, familyFilter, appFilter, ocrOnly, latestOnly]);

  useEffect(() => {
    if (initialDocumentId) {
      setSelectedId(initialDocumentId);
    }
  }, [initialDocumentId]);

  useEffect(() => {
    if (selectedId !== null) {
      loadDetail(selectedId).catch(() => {});
    }
  }, [selectedId]);

  const handleVerifySingle = async () => {
    if (!detail) return;
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await api.verifyDocument(detail.id);
      setStatusMsg(
        res.valid
          ? `SHA-256 Verified OK (${res.actual_sha256.slice(0, 16)}... · ${res.actual_size} bytes)`
          : `Integrity Alert: ${res.issue}`
      );
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const handleVerifyAll = async () => {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const rep = await api.verifyAllDocuments();
      setVerifyAllReport(rep);
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  };

  const handleRunOcr = async () => {
    if (!detail) return;
    setErrorMsg(null);
    setStatusMsg(null);
    setBusyAction(true);
    try {
      const updated = await api.runDocumentOcr(detail.id, true);
      setDetail(updated);
      setStatusMsg(
        `Local Apple Vision OCR completed (${updated.extraction_method}, ${updated.chunk_count} text chunks indexed).`
      );
      await loadList(detail.id);
    } catch (err: any) {
      setErrorMsg(err.message);
    } finally {
      setBusyAction(false);
    }
  };

  const handleOpenExternal = async () => {
    if (!detail) return;
    setErrorMsg(null);
    setStatusMsg(null);
    setBusyAction(true);
    try {
      const res =
        detail.mime_type === DOCX_MIME_TYPE
          ? await api.openDocumentInWord(detail.id)
          : await api.openDocumentExternal(detail.id);
      setStatusMsg(`Opened '${res.original_filename}' locally in ${res.opened_with}.`);
    } catch (err: any) {
      setErrorMsg(err.message || "Failed to open document externally.");
    } finally {
      setBusyAction(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Local Document Vault & Full-Text Search</h1>
          <p className="text-sm text-slate-500">
            Stored locally on external SSD · Local Apple Vision OCR & SQLite FTS5 Search · Zero external transmission
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            onClick={() => setKeywordModalOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <Tags className="h-4 w-4 text-teal-700" /> Type Keywords
          </button>
          <button
            onClick={() => setImportModalOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-teal-300 bg-teal-50 px-3 py-2 text-xs font-semibold text-teal-800 hover:bg-teal-100"
          >
            <FolderInput className="h-4 w-4" /> Import Family Folder
          </button>
          <button
            onClick={handleVerifyAll}
            disabled={!vaultOnline}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"
          >
            <ShieldCheck className="h-4 w-4 text-teal-700" /> Verify All SHA-256
          </button>
          <button
            onClick={() => setUploadOpen(true)}
            disabled={!vaultOnline}
            title={!vaultOnline ? "Reconnect external Document Vault before uploading" : "Upload PDF or Word (.docx)"}
            className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-40"
          >
            <FilePlus2 className="h-4 w-4" /> Upload File
          </button>
        </div>
      </div>

      {/* Search & Filters */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          setActiveQuery(searchInput.trim());
        }}
        className="flex flex-wrap items-center gap-2.5 rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm"
      >
        <div className="relative min-w-[240px] flex-1">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Full-text search across PDF, Word (.docx), Excel (.xlsx), Image & OCR content..."
            className="w-full rounded-lg border border-slate-300 py-1.5 pl-9 pr-3 text-xs focus:border-teal-600 focus:outline-none"
          />
        </div>
        <button
          type="submit"
          className="rounded-lg bg-slate-900 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
        >
          Search
        </button>
        {activeQuery && (
          <button
            type="button"
            onClick={() => {
              setSearchInput("");
              setActiveQuery("");
            }}
            className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs text-slate-600 hover:bg-slate-50"
          >
            Clear
          </button>
        )}

        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
        >
          <option value="">All Categories</option>
          {DOC_CATEGORIES.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>

        <select
          value={familyFilter}
          onChange={(e) => setFamilyFilter(e.target.value)}
          className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
        >
          <option value="">All Families</option>
          {families.map((f) => (
            <option key={f.id} value={f.id}>
              {f.internal_ref}
            </option>
          ))}
        </select>

        <select
          value={appFilter}
          onChange={(e) => setAppFilter(e.target.value)}
          className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
        >
          <option value="">All Applications</option>
          {applications.map((a) => (
            <option key={a.id} value={a.id}>
              [{a.jurisdiction_code}] {a.application_number || `#${a.id}`}
            </option>
          ))}
        </select>

        <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-slate-700">
          <input type="checkbox" checked={ocrOnly} onChange={(e) => setOcrOnly(e.target.checked)} />
          OCR Only
        </label>
        <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-slate-700">
          <input type="checkbox" checked={latestOnly} onChange={(e) => setLatestOnly(e.target.checked)} />
          Latest Versions
        </label>
      </form>

      {statusMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-medium text-emerald-900">
          <FileCheck2 className="h-4 w-4 shrink-0 text-emerald-700" />
          <span>{statusMsg}</span>
        </div>
      )}

      {errorMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-900">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-700" />
          <span>{errorMsg}</span>
        </div>
      )}

      {verifyAllReport && (
        <div
          className={`rounded-xl border px-4 py-3 text-xs ${
            verifyAllReport.all_valid
              ? "border-emerald-200 bg-emerald-50 text-emerald-900"
              : "border-rose-200 bg-rose-50 text-rose-900"
          }`}
        >
          <strong>Vault SHA-256 Audit:</strong> {verifyAllReport.valid_count} / {verifyAllReport.total_documents} files verified intact
          {verifyAllReport.invalid_count > 0 && ` (${verifyAllReport.invalid_count} mismatched or missing!)`}.
        </div>
      )}

      {/* Split Workspace: Document List + Viewer/Inspector */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Left: Document List */}
        <div className="space-y-2.5 lg:col-span-5">
          {documents.length === 0 ? (
            <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-xs text-slate-500">
              No matching documents found.
            </div>
          ) : (
            documents.map((d) => {
              const selected = d.id === selectedId;
              return (
                <button
                  key={d.id}
                  type="button"
                  onClick={() => {
                    setSelectedId(d.id);
                    setViewerPage(d.matched_page || 1);
                    setStatusMsg(null);
                    setErrorMsg(null);
                  }}
                  className={`w-full rounded-xl border p-3.5 text-left text-xs transition ${
                    selected
                      ? "border-teal-600 bg-teal-50/40 ring-1 ring-teal-500"
                      : "border-slate-200 bg-white hover:border-teal-300"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-start gap-2 font-semibold text-slate-900">
                      <FileText className="mt-0.5 h-4 w-4 shrink-0 text-teal-700" />
                      <span>{d.title}</span>
                    </div>
                    <span className="shrink-0 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-700">
                      v{d.version_number}
                    </span>
                  </div>

                  <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px]">
                    <span className="rounded bg-slate-900 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                      {d.document_type}
                    </span>
                    {d.ocr_applied ? (
                      <span className="inline-flex items-center gap-1 rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-semibold text-indigo-700 ring-1 ring-indigo-200">
                        <ScanText className="h-3 w-3" /> Local Vision OCR
                      </span>
                    ) : (
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">
                        {d.extraction_method === "skipped_ai_excluded"
                          ? "AI Excluded"
                          : d.mime_type === DOCX_MIME_TYPE
                          ? "Word (.docx)"
                          : d.mime_type === XLSX_MIME_TYPE
                          ? "Excel (.xlsx)"
                          : isImageMime(d.mime_type)
                          ? "Image (PNG/JPG)"
                          : d.mime_type === "application/pdf"
                          ? "Native PDF"
                          : "Text / Email"}
                      </span>
                    )}
                    <span className="text-slate-500">
                      {d.page_count ? `${d.page_count}p · ` : ""}
                      {(d.file_size_bytes / 1024).toFixed(1)} KB
                    </span>
                  </div>

                  {d.links.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1">
                      {d.links.map((l) => (
                        <span
                          key={l.id}
                          className="rounded bg-teal-50 px-1.5 py-0.5 text-[10px] font-medium text-teal-800 ring-1 ring-teal-200"
                        >
                          {l.label}
                        </span>
                      ))}
                    </div>
                  )}

                  {d.snippet && (
                    <div className="mt-2 rounded border border-amber-200 bg-amber-50/70 p-2 text-[11px] leading-relaxed text-slate-700">
                      {d.matched_page && (
                        <span className="mr-1.5 rounded bg-amber-200 px-1 py-0.5 font-mono text-[10px] font-bold text-amber-950">
                          p.{d.matched_page}
                        </span>
                      )}
                      {renderSnippet(d.snippet)}
                    </div>
                  )}
                </button>
              );
            })
          )}
        </div>

        {/* Right: Integrated Viewer & Inspector */}
        <div className="lg:col-span-7">
          {!detail ? (
            <div className="rounded-xl border border-slate-200 bg-white p-10 text-center text-xs text-slate-400">
              Select a document on the left to inspect its PDF pages, metadata, OCR text, and version history.
            </div>
          ) : (
            <div className="space-y-4">
              {/* Document Header Card */}
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-base font-semibold text-slate-900">{detail.title}</h2>
                      <span className="rounded bg-teal-700 px-2 py-0.5 font-mono text-[11px] font-bold text-white">
                        v{detail.version_number} {detail.is_latest_version ? "(Latest)" : "(Historical)"}
                      </span>
                    </div>
                    <div className="mt-1 font-mono text-[11px] text-slate-500">
                      Vault Path: {detail.vault_relative_path}
                    </div>
                    {detail.original_source_path && (
                      <div className="mt-0.5 font-mono text-[10px] text-slate-500">
                        Original Path: {detail.original_source_path}
                      </div>
                    )}
                    <div className="mt-0.5 font-mono text-[10px] text-slate-400">
                      SHA-256: {detail.sha256_hash}
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {detail.mime_type === DOCX_MIME_TYPE && (
                      <button
                        type="button"
                        onClick={handleOpenExternal}
                        disabled={!vaultOnline || busyAction}
                        className="inline-flex items-center gap-1 rounded-lg border border-blue-300 bg-blue-50 px-2.5 py-1 text-[11px] font-semibold text-blue-800 hover:bg-blue-100 disabled:opacity-40"
                      >
                        <ExternalLink className="h-3.5 w-3.5" /> Open in Word
                      </button>
                    )}
                    {detail.mime_type === XLSX_MIME_TYPE && (
                      <button
                        type="button"
                        onClick={handleOpenExternal}
                        disabled={!vaultOnline || busyAction}
                        className="inline-flex items-center gap-1 rounded-lg border border-emerald-300 bg-emerald-50 px-2.5 py-1 text-[11px] font-semibold text-emerald-800 hover:bg-emerald-100 disabled:opacity-40"
                      >
                        <ExternalLink className="h-3.5 w-3.5" /> Open in Excel
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={handleVerifySingle}
                      disabled={!vaultOnline}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                    >
                      <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" /> Verify SHA-256
                    </button>
                    <button
                      type="button"
                      onClick={handleRunOcr}
                      disabled={
                        !vaultOnline ||
                        busyAction ||
                        (detail.mime_type !== "application/pdf" && !isImageMime(detail.mime_type))
                      }
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                    >
                      <ScanText className="h-3.5 w-3.5 text-indigo-600" /> {busyAction ? "Running OCR..." : "Re-Run Local OCR"}
                    </button>
                    {onAnalyzeDocument && (
                      <button
                        type="button"
                        onClick={() => onAnalyzeDocument(detail.id)}
                        disabled={!vaultOnline || detail.exclude_from_ai_index}
                        title={
                          detail.exclude_from_ai_index
                            ? "Excluded from AI indexing by document setting"
                            : "Open in Local LM Studio AI workspace"
                        }
                        className="inline-flex items-center gap-1 rounded-lg border border-teal-300 bg-teal-50 px-2.5 py-1 text-[11px] font-semibold text-teal-800 hover:bg-teal-100 disabled:opacity-40"
                      >
                        <Cpu className="h-3.5 w-3.5" /> Analyze with Local AI
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => {
                        setVersionFile(null);
                        setVersionNotes("");
                        setVersionForceOcr(false);
                        setVersionModalOpen(true);
                      }}
                      disabled={!vaultOnline}
                      className="inline-flex items-center gap-1 rounded-lg bg-teal-700 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-teal-800 disabled:opacity-40"
                    >
                      <Plus className="h-3.5 w-3.5" /> New Version
                    </button>
                  </div>
                </div>

                {/* Inspector Tabs */}
                <div className="mt-4 flex flex-wrap gap-1 border-t border-slate-100 pt-2">
                  {[
                    {
                      id: "viewer",
                      label:
                        detail.mime_type === "application/pdf"
                          ? "PDF Viewer"
                          : detail.mime_type === DOCX_MIME_TYPE
                          ? "Word Draft"
                          : detail.mime_type === XLSX_MIME_TYPE
                          ? "Spreadsheet (.xlsx)"
                          : isImageMime(detail.mime_type)
                          ? "Image Preview"
                          : "Correspondence",
                    },
                    { id: "metadata", label: `Metadata & Links (${detail.links.length})` },
                    { id: "text", label: "Extracted / OCR Text" },
                    { id: "versions", label: `Versions (${detail.versions?.length || 1})` },
                  ].map((t) => (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => setInspectorTab(t.id as any)}
                      className={`rounded-md px-3 py-1.5 text-xs font-semibold ${
                        inspectorTab === t.id
                          ? "bg-teal-50 text-teal-800 ring-1 ring-teal-200"
                          : "text-slate-600 hover:bg-slate-100"
                      }`}
                    >
                      {t.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* TAB: INTEGRATED VIEWER */}
              {inspectorTab === "viewer" && (
                detail.mime_type === "application/pdf" ? (
                  <PdfViewer
                    documentId={detail.id}
                    title={detail.title}
                    pageCount={detail.page_count}
                    initialPage={viewerPage}
                    vaultOnline={vaultOnline}
                    sha256={detail.sha256_hash}
                  />
                ) : detail.mime_type === DOCX_MIME_TYPE ? (
                  <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <div className="text-sm font-semibold text-slate-900">
                          Word Draft (.docx) — Stored Unchanged in Vault
                        </div>
                        <div className="mt-0.5 font-mono text-[10px] text-slate-500">
                          File: {detail.original_filename} · SHA-256: {detail.sha256_hash}
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={handleOpenExternal}
                          disabled={!vaultOnline || busyAction}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-blue-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-800 disabled:opacity-40"
                        >
                          <ExternalLink className="h-3.5 w-3.5" /> Open in Word
                        </button>
                        <a
                          href={`/api/documents/${detail.id}/file?download=1`}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          <Download className="h-3.5 w-3.5" /> Download .docx
                        </a>
                      </div>
                    </div>
                    <pre className="max-h-[520px] overflow-auto whitespace-pre-wrap rounded-lg border border-slate-200 bg-slate-50 p-4 font-sans text-xs leading-relaxed text-slate-800">
                      {detail.extracted_text || "No readable paragraph or table text found in this Word document."}
                    </pre>
                  </div>
                ) : detail.mime_type === XLSX_MIME_TYPE ? (
                  <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <div className="text-sm font-semibold text-slate-900">
                          Excel Spreadsheet (.xlsx) — Stored Unchanged in Vault
                        </div>
                        <div className="mt-0.5 font-mono text-[10px] text-slate-500">
                          File: {detail.original_filename} · SHA-256: {detail.sha256_hash}
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={handleOpenExternal}
                          disabled={!vaultOnline || busyAction}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-40"
                        >
                          <ExternalLink className="h-3.5 w-3.5" /> Open in Excel
                        </button>
                        <a
                          href={`/api/documents/${detail.id}/file?download=1`}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          <Download className="h-3.5 w-3.5" /> Download .xlsx
                        </a>
                      </div>
                    </div>
                    <pre className="max-h-[520px] overflow-auto whitespace-pre-wrap rounded-lg border border-slate-200 bg-slate-50 p-4 font-mono text-xs leading-relaxed text-slate-800">
                      {detail.extracted_text || "No readable cell values extracted from this workbook."}
                    </pre>
                  </div>
                ) : isImageMime(detail.mime_type) ? (
                  <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <div className="text-sm font-semibold text-slate-900">
                          Image / Figure ({detail.mime_type})
                        </div>
                        <div className="mt-0.5 font-mono text-[10px] text-slate-500">
                          File: {detail.original_filename} · SHA-256: {detail.sha256_hash}
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={handleOpenExternal}
                          disabled={!vaultOnline || busyAction}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                        >
                          <ExternalLink className="h-3.5 w-3.5" /> Open in Preview
                        </button>
                        <a
                          href={`/api/documents/${detail.id}/file?download=1`}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          <Download className="h-3.5 w-3.5" /> Download Image
                        </a>
                      </div>
                    </div>
                    {vaultOnline ? (
                      <div className="flex max-h-[460px] items-center justify-center overflow-auto rounded-lg border border-slate-200 bg-slate-50 p-3">
                        <img
                          src={`/api/documents/${detail.id}/file`}
                          alt={detail.title}
                          className="max-h-[420px] rounded object-contain shadow-sm"
                        />
                      </div>
                    ) : (
                      <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
                        Connect external Document Vault to render image preview.
                      </div>
                    )}
                    {detail.extracted_text && (
                      <div className="mt-3">
                        <div className="mb-1 text-[11px] font-semibold text-slate-700">
                          Local Apple Vision OCR Text from Image
                        </div>
                        <pre className="max-h-40 overflow-auto whitespace-pre-wrap rounded-lg border border-slate-200 bg-slate-50 p-3 font-mono text-xs text-slate-800">
                          {detail.extracted_text}
                        </pre>
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                    <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span className="font-semibold text-slate-900">
                        Archived Correspondence Viewer ({detail.mime_type})
                      </span>
                      <span className="font-mono text-[10px] text-slate-500">
                        SHA-256: {detail.sha256_hash}
                      </span>
                    </div>
                    <pre className="max-h-[520px] overflow-auto whitespace-pre-wrap rounded-lg border border-slate-200 bg-slate-50 p-4 font-mono text-xs leading-relaxed text-slate-800">
                      {detail.extracted_text || "No email text stored."}
                    </pre>
                  </div>
                )
              )}

              {/* TAB: METADATA, MULTI-APP LINKS & LM STUDIO READINESS */}
              {inspectorTab === "metadata" && (
                <div className="space-y-4">
                  <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                    <h3 className="mb-3 text-sm font-semibold text-slate-900">Document Metadata</h3>
                    <form
                      onSubmit={async (e) => {
                        e.preventDefault();
                        setErrorMsg(null);
                        try {
                          const updated = await api.updateDocument(detail.id, {
                            ...editForm,
                            document_date: editForm.document_date || null,
                          });
                          setDetail(updated);
                          setStatusMsg("Document metadata updated.");
                          await loadList(detail.id);
                        } catch (err: any) {
                          setErrorMsg(err.message);
                        }
                      }}
                      className="space-y-3 text-xs"
                    >
                      <div>
                        <label className="block font-medium text-slate-700">Title</label>
                        <input
                          type="text"
                          value={editForm.title}
                          onChange={(e) => setEditForm({ ...editForm, title: e.target.value })}
                          disabled={!vaultOnline}
                          className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm disabled:bg-slate-100"
                        />
                      </div>
                      <div className="grid grid-cols-2 gap-3">
                        <div>
                          <label className="block font-medium text-slate-700">Category</label>
                          <select
                            value={editForm.document_type}
                            onChange={(e) => setEditForm({ ...editForm, document_type: e.target.value })}
                            disabled={!vaultOnline}
                            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm disabled:bg-slate-100"
                          >
                            {DOC_CATEGORIES.map((c) => (
                              <option key={c} value={c}>
                                {c}
                              </option>
                            ))}
                            {editForm.document_type && !DOC_CATEGORIES.includes(editForm.document_type) && (
                              <option value={editForm.document_type}>{editForm.document_type}</option>
                            )}
                          </select>
                        </div>
                        <div>
                          <label className="block font-medium text-slate-700">Document Date</label>
                          <input
                            type="date"
                            value={editForm.document_date}
                            onChange={(e) => setEditForm({ ...editForm, document_date: e.target.value })}
                            disabled={!vaultOnline}
                            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm disabled:bg-slate-100"
                          />
                        </div>
                      </div>
                      <div>
                        <label className="block font-medium text-slate-700">Tags</label>
                        <input
                          type="text"
                          value={editForm.tags}
                          onChange={(e) => setEditForm({ ...editForm, tags: e.target.value })}
                          disabled={!vaultOnline}
                          className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 disabled:bg-slate-100"
                        />
                      </div>
                      <div className="flex justify-end">
                        <button
                          type="submit"
                          disabled={!vaultOnline}
                          className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-40"
                        >
                          Save Metadata
                        </button>
                      </div>
                    </form>
                  </div>

                  {/* Multi-Application / Family Links */}
                  <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                    <h3 className="mb-1 flex items-center gap-1.5 text-sm font-semibold text-slate-900">
                      <Link2 className="h-4 w-4 text-teal-700" /> Associated Families & Applications (Single Vault File)
                    </h3>
                    <p className="mb-3 text-xs text-slate-500">
                      Associate this single stored PDF with multiple patent families or applications without creating duplicate files.
                    </p>
                    <div className="mb-4 space-y-2">
                      {detail.links.map((l) => (
                        <div
                          key={l.id}
                          className="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
                        >
                          <div>
                            {l.entity_type === "patent_application" ? (
                              <button
                                type="button"
                                onClick={() => onOpenApplication(l.entity_id)}
                                className="font-semibold text-teal-800 hover:underline"
                              >
                                {l.sublabel ? `${l.sublabel} · ` : ""}
                                {l.label}
                              </button>
                            ) : (
                              <span className="font-semibold text-slate-800">{l.label}</span>
                            )}
                          </div>
                          <button
                            type="button"
                            disabled={!vaultOnline}
                            onClick={async () => {
                              try {
                                const updated = await api.removeDocumentLink(detail.id, l.id);
                                setDetail(updated);
                                await loadList(detail.id);
                              } catch (err: any) {
                                setErrorMsg(err.message);
                              }
                            }}
                            className="text-slate-400 hover:text-rose-600 disabled:opacity-40"
                            title="Remove association (keeps file)"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      ))}
                    </div>

                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                      <select
                        value={linkFamId}
                        onChange={(e) => setLinkFamId(e.target.value)}
                        disabled={!vaultOnline}
                        className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                      >
                        <option value="">Select family to link...</option>
                        {families.map((f) => (
                          <option key={f.id} value={f.id}>
                            {f.internal_ref} — {f.short_name || f.title}
                          </option>
                        ))}
                      </select>
                      <select
                        value={linkAppId}
                        onChange={(e) => setLinkAppId(e.target.value)}
                        disabled={!vaultOnline}
                        className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                      >
                        <option value="">Select application to link...</option>
                        {applications.map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.family_internal_ref} · [{a.jurisdiction_code}] {a.application_number || `#${a.id}`}
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        disabled={!vaultOnline || (!linkFamId && !linkAppId)}
                        onClick={async () => {
                          try {
                            const updated = await api.addDocumentLinks(detail.id, {
                              family_ids: linkFamId ? [Number(linkFamId)] : [],
                              application_ids: linkAppId ? [Number(linkAppId)] : [],
                            });
                            setDetail(updated);
                            setLinkFamId("");
                            setLinkAppId("");
                            await loadList(detail.id);
                          } catch (err: any) {
                            setErrorMsg(err.message);
                          }
                        }}
                        className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-40"
                      >
                        + Link Without Duplicating
                      </button>
                    </div>
                  </div>

                  {/* Future Local AI Readiness */}
                  <div className="flex items-center justify-between rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-xs">
                    <div className="flex items-center gap-2 text-slate-700">
                      <Cpu className="h-4 w-4 text-teal-700" />
                      <span>
                        <strong>Local AI Index Readiness (Phase 5 LM Studio):</strong>{" "}
                        {detail.exclude_from_ai_index
                          ? "Excluded from AI indexing by user setting."
                          : `${detail.chunk_count} page-cited text chunk(s) prepared locally.`}
                      </span>
                    </div>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                        detail.lm_studio_ready
                          ? "bg-emerald-100 text-emerald-800"
                          : "bg-slate-200 text-slate-700"
                      }`}
                    >
                      {detail.lm_studio_ready ? "Local RAG Ready" : "Not Indexed"}
                    </span>
                  </div>
                </div>
              )}

              {/* TAB: EXTRACTED / OCR TEXT */}
              {inspectorTab === "text" && (
                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                  <div className="mb-3 flex items-center justify-between text-xs">
                    <span className="font-semibold text-slate-900">
                      Extracted Text ({detail.extraction_method || "native_pdf"})
                    </span>
                    <span className="text-slate-500">
                      Cached in SQLite FTS5 — searchable & readable even when Vault is offline
                    </span>
                  </div>
                  <pre className="max-h-[520px] overflow-auto whitespace-pre-wrap rounded-lg border border-slate-200 bg-slate-50 p-4 font-mono text-xs leading-relaxed text-slate-800">
                    {detail.extracted_text || "No text extracted."}
                  </pre>
                </div>
              )}

              {/* TAB: VERSION HISTORY */}
              {inspectorTab === "versions" && (
                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                  <div className="mb-3 flex items-center justify-between">
                    <div>
                      <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
                        <History className="h-4 w-4 text-teal-700" /> Version History (Originals Preserved)
                      </h3>
                      <p className="text-xs text-slate-500">
                        Uploading a new version never overwrites or deletes prior PDF files in the Vault.
                      </p>
                    </div>
                  </div>
                  <div className="space-y-2.5">
                    {(detail.versions || []).map((v) => (
                      <div
                        key={v.id}
                        className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3 text-xs ${
                          v.is_latest_version ? "border-emerald-200 bg-emerald-50/40" : "border-slate-200 bg-slate-50"
                        }`}
                      >
                        <div>
                          <div className="flex items-center gap-2 font-semibold text-slate-900">
                            <span>Version {v.version_number}</span>
                            <span
                              className={`rounded-full px-2 py-0.5 text-[10px] ${
                                v.is_latest_version
                                  ? "bg-emerald-100 text-emerald-800"
                                  : "bg-slate-200 text-slate-700"
                              }`}
                            >
                              {v.is_latest_version ? "Latest" : "Original Preserved"}
                            </span>
                            <span className="font-mono font-normal text-slate-600">{v.original_filename}</span>
                          </div>
                          <div className="mt-1 font-mono text-[10px] text-slate-500">
                            Path: {v.vault_relative_path} · SHA-256: {v.sha256_hash.slice(0, 18)}...
                          </div>
                          {v.notes && <div className="mt-0.5 text-[11px] text-slate-600">Notes: {v.notes}</div>}
                        </div>
                        {v.id !== detail.id && (
                          <button
                            type="button"
                            onClick={() => {
                              setSelectedId(v.id);
                              setViewerPage(1);
                              setInspectorTab("viewer");
                            }}
                            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
                          >
                            View v{v.version_number}
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Upload New Document Modal */}
      <DocumentUploadModal
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        families={families}
        applications={applications}
        vaultOnline={vaultOnline}
        onUploaded={async (newDocId) => {
          setInspectorTab("viewer");
          setViewerPage(1);
          setStatusMsg("Document stored locally in Document Vault, SHA-256 verified, and indexed.");
          await loadList(newDocId);
          setSelectedId(newDocId);
        }}
      />

      {/* Import Patent Family Folder Modal */}
      <FamilyFolderImportModal
        open={importModalOpen}
        onClose={() => setImportModalOpen(false)}
        families={families}
        vaultOnline={vaultOnline}
        defaultFamilyId={familyFilter ? Number(familyFilter) : undefined}
        onImported={async (rep) => {
          setStatusMsg(
            `Imported ${rep.counts.imported_count} file(s) from '${rep.folder_path}' into ${rep.family.internal_ref} (pre-import verified backup created).`
          );
          const firstDocId = rep.imported_documents[0]?.id;
          await loadList(firstDocId);
          if (firstDocId) {
            setSelectedId(firstDocId);
          }
        }}
        onOpenDocument={(docId) => {
          setSelectedId(docId);
          setInspectorTab("viewer");
        }}
        onOpenApplication={onOpenApplication}
      />

      {/* Document Type Keyword Rules Modal */}
      <Modal
        open={keywordModalOpen}
        onClose={() => setKeywordModalOpen(false)}
        title="Configure Document-Type Keywords"
        subtitle="Control how folder import auto-classifies files into Invoices, Quotations, Emails, Drafts, Office Actions, and Receipts."
        maxWidthClass="max-w-2xl"
      >
        <KeywordRulesEditor compact onSaved={() => setKeywordModalOpen(false)} />
      </Modal>

      {/* Upload New Version Modal */}
      <Modal
        open={versionModalOpen}
        onClose={() => setVersionModalOpen(false)}
        title={`Upload New Version of "${detail?.title || ""}"`}
        subtitle="Preserves the original v1+ files untouched in the Vault."
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!detail || !versionFile) return;
            setErrorMsg(null);
            setBusyAction(true);
            try {
              const fd = new FormData();
              fd.append("file", versionFile);
              if (versionNotes.trim()) fd.append("notes", versionNotes.trim());
              fd.append("force_ocr", String(versionForceOcr));
              const res = await api.uploadDocumentVersion(detail.id, fd);
              setVersionModalOpen(false);
              setStatusMsg(`Uploaded v${res.version_number} (original versions preserved).`);
              await loadList(res.id);
              setSelectedId(res.id);
            } catch (err: any) {
              setErrorMsg(err.message);
            } finally {
              setBusyAction(false);
            }
          }}
          className="space-y-3"
        >
          <div>
            <label className="block text-xs font-medium text-slate-700">New File (.pdf, .docx, .xlsx, .png, .jpg)</label>
            <input
              type="file"
              accept=".pdf,.docx,.xlsx,.png,.jpg,.jpeg,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,image/png,image/jpeg"
              required
              onChange={(e) => setVersionFile(e.target.files?.[0] || null)}
              className="mt-1 w-full text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Version Notes</label>
            <input
              type="text"
              value={versionNotes}
              onChange={(e) => setVersionNotes(e.target.value)}
              placeholder="e.g., Corrected claims amendment PDF"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={versionForceOcr}
              onChange={(e) => setVersionForceOcr(e.target.checked)}
            />
            Force Local Apple Vision OCR
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setVersionModalOpen(false)} className="rounded-lg border px-3 py-1.5 text-xs">
              Cancel
            </button>
            <button
              type="submit"
              disabled={!versionFile || busyAction}
              className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white disabled:opacity-40"
            >
              {busyAction ? "Uploading Version..." : "Upload New Version"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
