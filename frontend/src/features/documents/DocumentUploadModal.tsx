import React, { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, FileUp, Link2 } from "lucide-react";
import { api } from "../../api/client";
import { Modal } from "../../components/Modal";

interface Props {
  open: boolean;
  onClose: () => void;
  families: any[];
  applications: any[];
  vaultOnline: boolean;
  onUploaded: (docId: number) => void;
  defaultFamilyId?: number | null;
  defaultApplicationId?: number | null;
}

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

export const DocumentUploadModal: React.FC<Props> = ({
  open,
  onClose,
  families,
  applications,
  vaultOnline,
  onUploaded,
  defaultFamilyId,
  defaultApplicationId,
}) => {
  const [file, setFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [title, setTitle] = useState("");
  const [documentType, setDocumentType] = useState("Office Action");
  const [documentDate, setDocumentDate] = useState("");
  const [tags, setTags] = useState("");
  const [notes, setNotes] = useState("");
  const [isConfidential, setIsConfidential] = useState(true);
  const [excludeFromAiIndex, setExcludeFromAiIndex] = useState(false);
  const [forceOcr, setForceOcr] = useState(false);
  const [selectedFamilies, setSelectedFamilies] = useState<number[]>([]);
  const [selectedApps, setSelectedApps] = useState<number[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [duplicateInfo, setDuplicateInfo] = useState<any | null>(null);

  useEffect(() => {
    if (!open) return;
    setFile(null);
    setTitle("");
    setDocumentType("Office Action");
    setDocumentDate("");
    setTags("");
    setNotes("");
    setIsConfidential(true);
    setExcludeFromAiIndex(false);
    setForceOcr(false);
    setSelectedFamilies(defaultFamilyId ? [defaultFamilyId] : []);
    setSelectedApps(defaultApplicationId ? [defaultApplicationId] : []);
    setError(null);
    setDuplicateInfo(null);
  }, [open, defaultFamilyId, defaultApplicationId]);

  const handleSelectFile = (f: File | null) => {
    if (!f) return;
    setFile(f);
    setDuplicateInfo(null);
    setError(null);
    if (!title.trim()) {
      setTitle(f.name.replace(/\.(pdf|docx|xlsx|png|jpe?g)$/i, "").replace(/_/g, " "));
    }
  };

  const toggleId = (list: number[], id: number, setter: (v: number[]) => void) => {
    setter(list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);
  };

  const doUpload = async (linkExistingOnDuplicate = false) => {
    if (!file) {
      setError("Please select or drop a PDF, Word (.docx), Excel (.xlsx), or image (.png/.jpg) file.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("title", title.trim() || file.name);
      fd.append("document_type", documentType);
      if (documentDate) fd.append("document_date", documentDate);
      if (tags.trim()) fd.append("tags", tags.trim());
      if (notes.trim()) fd.append("notes", notes.trim());
      fd.append("is_confidential", String(isConfidential));
      fd.append("exclude_from_ai_index", String(excludeFromAiIndex));
      fd.append("force_ocr", String(forceOcr));
      fd.append("family_ids_json", JSON.stringify(selectedFamilies));
      fd.append("application_ids_json", JSON.stringify(selectedApps));
      fd.append("link_existing_on_duplicate", String(linkExistingOnDuplicate));

      const res = await api.uploadDocument(fd);
      onUploaded(res.document.id);
      onClose();
    } catch (err: any) {
      if (err?.status === 409 && err?.detail?.error === "duplicate_file") {
        setDuplicateInfo(err.detail);
      } else {
        setError(err.message || "Document upload failed.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Upload Document to Local Vault"
      subtitle="Supports PDF (.pdf), Word (.docx), Excel (.xlsx), and PNG/JPG images stored unchanged with SHA-256 verification and local OCR/text indexing."
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          doUpload(false);
        }}
        className="space-y-4"
      >
        {!vaultOnline && (
          <div className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
            <span>
              <strong>Vault Offline:</strong> Document uploads are safely blocked until your external Document Vault is connected.
            </span>
          </div>
        )}

        {error && (
          <div className="flex items-center gap-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700 ring-1 ring-rose-200">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {duplicateInfo && (
          <div className="space-y-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
            <div className="font-semibold">Identical File Detected (SHA-256 Match)</div>
            <div>{duplicateInfo.message}</div>
            <button
              type="button"
              onClick={() => doUpload(true)}
              disabled={submitting}
              className="inline-flex items-center gap-1.5 rounded-lg bg-amber-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-800"
            >
              <Link2 className="h-3.5 w-3.5" /> Link Existing Document #{duplicateInfo.existing_document_id} Instead (No Duplicate File)
            </button>
          </div>
        )}

        {/* Drag & Drop Zone */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragActive(false);
            const dropped = e.dataTransfer.files?.[0] || null;
            handleSelectFile(dropped);
          }}
          className={`flex flex-col items-center justify-center rounded-xl border-2 border-dashed p-5 text-center transition ${
            dragActive ? "border-teal-600 bg-teal-50/60" : "border-slate-300 bg-slate-50/70"
          }`}
        >
          <FileUp className="h-7 w-7 text-teal-700" />
          <div className="mt-2 text-xs font-medium text-slate-700">
            {file ? (
              <span className="inline-flex items-center gap-1 text-emerald-700">
                <CheckCircle2 className="h-4 w-4" /> Selected: {file.name} ({(file.size / 1024).toFixed(1)} KB)
              </span>
            ) : (
              "Drag & drop a PDF, Word (.docx), Excel (.xlsx), or PNG/JPG file here"
            )}
          </div>
          <label className="mt-2.5 cursor-pointer rounded-lg border border-slate-300 bg-white px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100">
            Browse File
            <input
              type="file"
              accept=".pdf,.docx,.xlsx,.png,.jpg,.jpeg,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,image/png,image/jpeg"
              className="hidden"
              onChange={(e) => handleSelectFile(e.target.files?.[0] || null)}
            />
          </label>
        </div>

        {/* Metadata */}
        <div className="grid grid-cols-2 gap-3">
          <div className="col-span-2">
            <label className="block text-xs font-medium text-slate-700">Document Title</label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              required
              placeholder="e.g., Fictional USPTO Non-Final Office Action"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Category</label>
            <select
              value={documentType}
              onChange={(e) => {
                const val = e.target.value;
                setDocumentType(val);
                if (val === "Sequence Listing") setExcludeFromAiIndex(true);
              }}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            >
              {DOC_CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Document Date</label>
            <input
              type="date"
              value={documentDate}
              onChange={(e) => setDocumentDate(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-medium text-slate-700">Tags (comma-separated)</label>
            <input
              type="text"
              value={tags}
              onChange={(e) => setTags(e.target.value)}
              placeholder="e.g., 35USC103, hydrolase"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Notes</label>
            <input
              type="text"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Optional summary notes"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
            />
          </div>
        </div>

        {/* Multi-Family & Multi-Application Linking */}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="rounded-lg border border-slate-200 p-2.5">
            <div className="mb-1.5 text-xs font-semibold text-slate-700">Link to Patent Families</div>
            <div className="max-h-28 space-y-1 overflow-y-auto text-xs">
              {families.map((f) => (
                <label key={f.id} className="flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={selectedFamilies.includes(f.id)}
                    onChange={() => toggleId(selectedFamilies, f.id, setSelectedFamilies)}
                  />
                  <span className="font-mono font-semibold text-teal-800">{f.internal_ref}</span>
                  <span className="truncate text-slate-600">{f.short_name || f.title}</span>
                </label>
              ))}
            </div>
          </div>

          <div className="rounded-lg border border-slate-200 p-2.5">
            <div className="mb-1.5 text-xs font-semibold text-slate-700">
              Link to Multiple Applications <span className="font-normal text-slate-400">(1 file, N links)</span>
            </div>
            <div className="max-h-28 space-y-1 overflow-y-auto text-xs">
              {applications.map((a) => (
                <label key={a.id} className="flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={selectedApps.includes(a.id)}
                    onChange={() => toggleId(selectedApps, a.id, setSelectedApps)}
                  />
                  <span className="font-semibold text-slate-800">{a.family_internal_ref}</span>
                  <span className="rounded bg-slate-100 px-1 text-[10px] font-bold">{a.jurisdiction_code}</span>
                  <span className="truncate font-mono text-[11px] text-slate-600">
                    {a.application_number || `#${a.id}`}
                  </span>
                </label>
              ))}
            </div>
          </div>
        </div>

        {/* Local Extraction & Confidentiality Options */}
        <div className="flex flex-wrap gap-4 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-700">
          <label className="inline-flex cursor-pointer items-center gap-1.5">
            <input
              type="checkbox"
              checked={forceOcr}
              onChange={(e) => setForceOcr(e.target.checked)}
            />
            Force Local Apple Vision OCR on all pages
          </label>
          <label className="inline-flex cursor-pointer items-center gap-1.5">
            <input
              type="checkbox"
              checked={excludeFromAiIndex}
              onChange={(e) => setExcludeFromAiIndex(e.target.checked)}
            />
            Exclude from AI index (e.g., raw sequence listings)
          </label>
          <label className="inline-flex cursor-pointer items-center gap-1.5">
            <input
              type="checkbox"
              checked={isConfidential}
              onChange={(e) => setIsConfidential(e.target.checked)}
            />
            Confidential
          </label>
        </div>

        <div className="flex justify-end gap-2 pt-1">
          <button type="button" onClick={onClose} className="rounded-lg border px-3 py-1.5 text-xs">
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting || !vaultOnline || !file}
            className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-40"
          >
            {submitting ? "Storing, Hashing & Running Local OCR..." : "Store in Local Vault"}
          </button>
        </div>
      </form>
    </Modal>
  );
};
