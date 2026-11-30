import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  CopyCheck,
  FileText,
  FolderInput,
  FolderOpen,
  Search,
  ShieldCheck,
  Tags,
} from "lucide-react";
import { api } from "../../api/client";
import { Modal } from "../../components/Modal";
import {
  FolderImportCommitReport,
  FolderImportPreviewFile,
  FolderImportPreviewResponse,
  FolderSubfolderMapping,
} from "../../types";
import { KeywordRulesEditor } from "./KeywordRulesEditor";

interface Props {
  open: boolean;
  onClose: () => void;
  families: any[];
  vaultOnline: boolean;
  defaultFamilyId?: number | null;
  onImported: (report: FolderImportCommitReport) => void;
  onOpenDocument?: (docId: number) => void;
  onOpenApplication?: (appId: number) => void;
}

const APP_TYPE_OPTIONS = [
  { value: "national_phase", label: "PCT National / Regional Phase" },
  { value: "provisional", label: "Provisional (First Filing)" },
  { value: "direct_non_provisional", label: "Direct Non-Provisional (First Filing)" },
  { value: "pct", label: "PCT International" },
  { value: "continuation", label: "Continuation" },
  { value: "divisional", label: "Divisional" },
  { value: "cip", label: "Continuation-in-Part" },
];

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function describeMappingShort(
  m: FolderSubfolderMapping,
  preview: FolderImportPreviewResponse | null
): string {
  if (m.mode === "family") return `Whole family (${preview?.family.internal_ref || "Family"})`;
  if (m.mode === "excluded") return "Excluded folder";
  if (m.mode === "existing") {
    const app = preview?.existing_applications.find((a) => a.id === m.existing_application_id);
    return app
      ? `[${app.jurisdiction_code}] ${app.application_number || app.title || `#${app.id}`}`
      : "Select existing app";
  }
  if (m.mode === "same_as") {
    return m.same_as_subfolder ? `Same as ${m.same_as_subfolder}` : "Pick target folder";
  }
  return `New [${m.new_jurisdiction_code || "Pick Jur."}] ${m.new_application_type || "Confirm Type"}`;
}

export const FamilyFolderImportModal: React.FC<Props> = ({
  open,
  onClose,
  families,
  vaultOnline,
  defaultFamilyId,
  onImported,
  onOpenDocument,
  onOpenApplication,
}) => {
  const [familyId, setFamilyId] = useState<string>("");
  const [folderPath, setFolderPath] = useState<string>("");
  const [preview, setPreview] = useState<FolderImportPreviewResponse | null>(null);
  const [mappings, setMappings] = useState<FolderSubfolderMapping[]>([]);
  const [files, setFiles] = useState<FolderImportPreviewFile[]>([]);
  const [report, setReport] = useState<FolderImportCommitReport | null>(null);

  const [showKeywordModal, setShowKeywordModal] = useState(false);
  const [pickingFolder, setPickingFolder] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    setReport(null);
    setPreview(null);
    setMappings([]);
    setFiles([]);
    setFolderPath("");
    if (defaultFamilyId) {
      setFamilyId(String(defaultFamilyId));
    } else if (families.length > 0 && !familyId) {
      setFamilyId(String(families[0].id));
    }
  }, [open, defaultFamilyId, families]);

  const handleBrowseFolder = async () => {
    setErrorMsg(null);
    setPickingFolder(true);
    try {
      const res = await api.pickImportFolder();
      if (!res.cancelled && res.folder_path) {
        setFolderPath(res.folder_path);
      }
    } catch (err: any) {
      setErrorMsg(err.message || "Could not open folder chooser. Paste the folder path manually.");
    } finally {
      setPickingFolder(false);
    }
  };

  const runPreview = async () => {
    if (!familyId) {
      setErrorMsg("Select the target Patent Family first.");
      return;
    }
    if (!folderPath.trim()) {
      setErrorMsg("Select or enter the patent family folder path to scan.");
      return;
    }
    setErrorMsg(null);
    setScanning(true);
    setReport(null);
    try {
      const res: FolderImportPreviewResponse = await api.previewFolderImport({
        family_id: Number(familyId),
        folder_path: folderPath.trim(),
      });
      setPreview(res);
      setMappings(res.subfolder_mappings || []);
      setFiles(res.files || []);
    } catch (err: any) {
      setErrorMsg(err.message || "Folder preview scan failed.");
    } finally {
      setScanning(false);
    }
  };

  const mappingByName = new Map(mappings.map((m) => [m.subfolder_name, m]));

  const resolveMappingRoot = (
    subfolderName: string
  ): { root: FolderSubfolderMapping | null; error: string | null } => {
    const visited = new Set<string>();
    let curName = subfolderName;
    while (curName) {
      if (visited.has(curName)) {
        return { root: null, error: `Circular 'Same application as' chain at '${curName}'` };
      }
      visited.add(curName);
      const m = mappingByName.get(curName);
      if (!m) {
        return { root: null, error: `Missing folder target '${curName}'` };
      }
      if (m.mode !== "same_as") {
        return { root: m, error: null };
      }
      if (!m.same_as_subfolder) {
        return { root: null, error: `Choose target folder for '${m.subfolder_name}'` };
      }
      curName = m.same_as_subfolder;
    }
    return { root: null, error: "Invalid folder mapping" };
  };

  const getSubfolderSummaryLabel = (subfolderName: string): string => {
    const m = mappingByName.get(subfolderName);
    if (!m || !preview) return `Family (${preview?.family.internal_ref || "Family"})`;
    if (m.mode === "excluded") return "Excluded folder (will skip)";
    if (m.mode === "same_as") {
      const resolved = resolveMappingRoot(subfolderName);
      if (resolved.error) return `Folder map → ${resolved.error}`;
      if (resolved.root) {
        return `Same as ${m.same_as_subfolder} → ${describeMappingShort(resolved.root, preview)}`;
      }
    }
    return `Folder map → ${describeMappingShort(m, preview)}`;
  };

  const isRowFolderExcluded = (row: FolderImportPreviewFile): boolean => {
    if (row.link_mode !== "subfolder" || !row.subfolder_name) return false;
    const m = mappingByName.get(row.subfolder_name);
    return m?.mode === "excluded";
  };

  const includedFiles = files.filter((f) => f.include && !isRowFolderExcluded(f));

  const validateMappingsBeforeCommit = (): string[] => {
    const issues: string[] = [];
    const activeCreateRoots = new Set<string>();

    for (const f of includedFiles) {
      if (f.link_mode !== "subfolder" || !f.subfolder_name) continue;
      const directM = mappingByName.get(f.subfolder_name);
      if (!directM) {
        issues.push(`Missing mapping for '${f.subfolder_name}'.`);
        continue;
      }
      const resolved = resolveMappingRoot(f.subfolder_name);
      if (resolved.error) {
        issues.push(resolved.error);
        continue;
      }
      const rootM = resolved.root!;
      if (rootM.mode === "excluded") {
        issues.push(
          `Folder '${f.subfolder_name}' uses 'Same application as' excluded folder '${rootM.subfolder_name}'.`
        );
      } else if (rootM.mode === "existing" && !rootM.existing_application_id) {
        issues.push(`Select an existing application for '${rootM.subfolder_name}'.`);
      } else if (rootM.mode === "create_new") {
        activeCreateRoots.add(rootM.subfolder_name);
      }
    }

    for (const rootName of activeCreateRoots) {
      const m = mappingByName.get(rootName)!;
      if (!m.new_jurisdiction_code) {
        issues.push(`Choose a jurisdiction for '${m.subfolder_name}'.`);
      }
      if (m.requires_type_confirmation && (!m.type_confirmed || !m.new_application_type)) {
        issues.push(
          `Confirm the application type for first-filing folder '${m.subfolder_name}' (drives 12-month priority deadline).`
        );
      } else if (!m.new_application_type) {
        issues.push(`Choose an application type for '${m.subfolder_name}'.`);
      }
    }
    return Array.from(new Set(issues));
  };

  const mappingValidationIssues = preview ? validateMappingsBeforeCommit() : [];

  const handleChangeSubfolderMode = (idx: number, nextMode: FolderSubfolderMapping["mode"]) => {
    const targetSub = mappings[idx].subfolder_name;
    const prevMode = mappings[idx].mode;
    const nextMappings = [...mappings];
    const current = { ...nextMappings[idx], mode: nextMode };
    if (nextMode === "same_as" && !current.same_as_subfolder) {
      const candidate = mappings.find(
        (other) => other.subfolder_name !== targetSub && other.mode !== "excluded" && other.mode !== "family"
      );
      current.same_as_subfolder = candidate?.subfolder_name || null;
    }
    if (nextMode === "create_new" && !current.new_application_type && !current.requires_type_confirmation) {
      current.new_application_type = current.suggested_application_type || "national_phase";
    }
    nextMappings[idx] = current;
    setMappings(nextMappings);

    if (nextMode === "excluded") {
      setFiles(
        files.map((f) =>
          f.subfolder_name === targetSub ? { ...f, include: false } : f
        )
      );
    } else if (prevMode === "excluded") {
      setFiles(
        files.map((f) =>
          f.subfolder_name === targetSub && f.status === "new" ? { ...f, include: true } : f
        )
      );
    }
  };

  const handleConfirmImport = async () => {
    if (!preview) return;
    setErrorMsg(null);
    if (includedFiles.length === 0) {
      setErrorMsg("Select at least one non-excluded file to import.");
      return;
    }
    if (mappingValidationIssues.length > 0) {
      setErrorMsg(mappingValidationIssues[0]);
      return;
    }

    setCommitting(true);
    try {
      const res: FolderImportCommitReport = await api.commitFolderImport({
        family_id: preview.family.id,
        folder_path: preview.folder_path,
        subfolder_mappings: mappings.map((m) => ({
          subfolder_name: m.subfolder_name,
          mode: m.mode,
          existing_application_id: m.mode === "existing" ? m.existing_application_id : null,
          same_as_subfolder: m.mode === "same_as" ? m.same_as_subfolder || null : null,
          new_jurisdiction_code: m.mode === "create_new" ? m.new_jurisdiction_code : null,
          new_application_type: m.mode === "create_new" ? m.new_application_type : null,
          new_title: m.mode === "create_new" ? m.new_title : null,
          requires_type_confirmation: Boolean(m.requires_type_confirmation),
          type_confirmed: Boolean(m.type_confirmed),
        })),
        files: files.map((f) => ({
          relative_path: f.relative_path,
          subfolder_name: f.subfolder_name,
          status: f.status,
          include: f.include && !isRowFolderExcluded(f),
          document_type: f.document_type,
          document_date: f.document_date || null,
          link_mode: f.link_mode,
          link_application_id: f.link_mode === "application" ? f.link_application_id : null,
        })),
      });
      setReport(res);
      onImported(res);
    } catch (err: any) {
      setErrorMsg(err.message || "Folder import failed.");
    } finally {
      setCommitting(false);
    }
  };

  return (
    <>
      <Modal
        open={open}
        onClose={() => {
          if (!committing) onClose();
        }}
        title="Import Patent Family Folder"
        subtitle="Read-only preview first. Nothing is written until you confirm; confirmed imports create a verified backup first and never move or modify source files."
        maxWidthClass="max-w-6xl"
      >
        <div className="space-y-4">
          {!vaultOnline && (
            <div className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
              <span>
                <strong>Document Vault Offline:</strong> You can still scan and preview a folder read-only,
                but confirming an import requires the external Document Vault drive to be connected.
              </span>
            </div>
          )}

          {errorMsg && (
            <div className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{errorMsg}</span>
            </div>
          )}

          {/* STAGE 3: IMPORT REPORT */}
          {report ? (
            <div className="space-y-4">
              <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4">
                <div className="flex items-center gap-2 text-sm font-semibold text-emerald-900">
                  <CheckCircle2 className="h-5 w-5 text-emerald-600" />
                  Folder Import Completed for {report.family.internal_ref}
                </div>
                <p className="mt-1 text-xs text-emerald-800">
                  Originals in <span className="font-mono">{report.folder_path}</span> were copied without
                  modification, indexed locally (with OCR for scanned PDFs and screenshots), and logged to the audit log.
                  Zero invoices, quotations, or deadline records were auto-created.
                </p>
              </div>

              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <div className="text-[11px] font-medium text-slate-500">Imported Files</div>
                  <div className="mt-0.5 text-lg font-bold text-slate-900">{report.counts.imported_count}</div>
                  <div className="text-[10px] text-slate-500">
                    {report.counts.pdf_imported_count} PDF · {report.counts.docx_imported_count} Word ·{" "}
                    {report.counts.xlsx_imported_count ?? 0} Excel · {report.counts.image_imported_count ?? 0} Image
                  </div>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <div className="text-[11px] font-medium text-slate-500">Local OCR Applied</div>
                  <div className="mt-0.5 text-lg font-bold text-slate-900">{report.counts.ocr_applied_count}</div>
                  <div className="text-[10px] text-slate-500">Scanned PDFs &amp; images indexed</div>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <div className="text-[11px] font-medium text-slate-500">New Applications</div>
                  <div className="mt-0.5 text-lg font-bold text-slate-900">
                    {report.counts.created_applications_count}
                  </div>
                  <div className="text-[10px] text-slate-500">Number &amp; dates blank to verify</div>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <div className="text-[11px] font-medium text-slate-500">Skipped Files</div>
                  <div className="mt-0.5 text-lg font-bold text-slate-900">
                    {report.counts.skipped_duplicates + report.counts.skipped_unsupported + report.counts.skipped_excluded}
                  </div>
                  <div className="text-[10px] text-slate-500">
                    {report.counts.skipped_duplicates} dup · {report.counts.skipped_unsupported} unsup ·{" "}
                    {report.counts.skipped_excluded} excluded
                  </div>
                </div>
              </div>

              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                <div className="flex items-center gap-1.5 font-semibold text-slate-800">
                  <ShieldCheck className="h-4 w-4 text-emerald-600" />
                  Pre-Import Verified Backup Created Before Copying
                </div>
                <div className="mt-1 font-mono text-[11px] text-slate-600">
                  {report.backup.archive_path} (SHA-256: {report.backup.archive_sha256.slice(0, 20)}...)
                </div>
              </div>

              {report.created_applications.length > 0 && (
                <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-3 text-xs">
                  <div className="font-semibold text-amber-950">
                    Newly Created Applications — Next Step: Enter Official Numbers &amp; Filing Dates
                  </div>
                  <div className="mt-2 space-y-1.5">
                    {report.created_applications.map((app) => (
                      <div key={app.id} className="flex items-center justify-between rounded bg-white px-2.5 py-1.5 ring-1 ring-amber-200">
                        <div>
                          <span className="font-semibold text-slate-900">
                            [{app.jurisdiction_code}] {app.title || app.subfolder_name}
                          </span>{" "}
                          <span className="text-slate-500">({app.application_type}) · App # &amp; dates blank</span>
                        </div>
                        {onOpenApplication && (
                          <button
                            type="button"
                            onClick={() => {
                              onClose();
                              onOpenApplication(app.id);
                            }}
                            className="text-xs font-semibold text-teal-700 hover:underline"
                          >
                            Fill in Dates →
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {report.imported_documents.length > 0 && (
                <div className="max-h-60 overflow-y-auto rounded-lg border border-slate-200">
                  <table className="w-full text-left text-xs">
                    <thead className="sticky top-0 bg-slate-100 text-[11px] text-slate-600">
                      <tr>
                        <th className="px-3 py-2">File Name</th>
                        <th className="px-3 py-2">Type</th>
                        <th className="px-3 py-2">Date</th>
                        <th className="px-3 py-2">Extraction</th>
                        <th className="px-3 py-2">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {report.imported_documents.map((d) => (
                        <tr key={d.id}>
                          <td className="px-3 py-2">
                            <div className="font-medium text-slate-900">{d.original_filename}</div>
                            <div className="font-mono text-[10px] text-slate-400">{d.original_source_path}</div>
                          </td>
                          <td className="px-3 py-2 text-slate-700">{d.document_type}</td>
                          <td className="px-3 py-2 text-slate-600">{d.document_date || "—"}</td>
                          <td className="px-3 py-2 text-slate-600">
                            {d.extraction_method}
                            {d.ocr_applied ? " (OCR)" : ""}
                          </td>
                          <td className="px-3 py-2">
                            {onOpenDocument && (
                              <button
                                type="button"
                                onClick={() => {
                                  onClose();
                                  onOpenDocument(d.id);
                                }}
                                className="font-semibold text-teal-700 hover:underline"
                              >
                                Open
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={onClose}
                  className="rounded-lg bg-slate-900 px-4 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
                >
                  Done
                </button>
              </div>
            </div>
          ) : (
            <>
              {/* STAGE 1: FAMILY + FOLDER PICKER BAR */}
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5">
                <div className="grid grid-cols-1 gap-3 md:grid-cols-12">
                  <div className="md:col-span-4">
                    <label className="block text-xs font-semibold text-slate-700">Target Patent Family</label>
                    <select
                      value={familyId}
                      onChange={(e) => {
                        setFamilyId(e.target.value);
                        setPreview(null);
                      }}
                      className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                    >
                      <option value="">Select family...</option>
                      {families.map((f) => (
                        <option key={f.id} value={f.id}>
                          {f.internal_ref} — {f.short_name || f.title}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="md:col-span-6">
                    <label className="block text-xs font-semibold text-slate-700">
                      Family Folder Path (Top-Level Files + Nested Subfolders at Any Depth)
                    </label>
                    <div className="mt-1 flex gap-1.5">
                      <input
                        type="text"
                        value={folderPath}
                        onChange={(e) => setFolderPath(e.target.value)}
                        placeholder="/Users/example/PatentFolders/BIO-001"
                        className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs"
                      />
                      <button
                        type="button"
                        disabled={pickingFolder}
                        onClick={handleBrowseFolder}
                        className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-40"
                      >
                        <FolderOpen className="h-3.5 w-3.5 text-teal-700" />
                        {pickingFolder ? "Choosing..." : "Choose Folder..."}
                      </button>
                    </div>
                  </div>
                  <div className="flex items-end md:col-span-2">
                    <button
                      type="button"
                      disabled={scanning || !familyId || !folderPath.trim()}
                      onClick={runPreview}
                      className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-40"
                    >
                      <Search className="h-3.5 w-3.5" />
                      {scanning ? "Scanning..." : "Preview Scan"}
                    </button>
                  </div>
                </div>
                {families.length === 0 && (
                  <p className="mt-2 text-xs text-amber-700">
                    Create a Patent Family in the Portfolio screen first, then return here to import its folder.
                  </p>
                )}
              </div>

              {/* STAGE 2: READ-ONLY PREVIEW & EDITABLE MAPPINGS */}
              {preview && (
                <div className="space-y-4">
                  {/* Summary Strip + Keyword Rules Trigger */}
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-3.5 py-2.5 text-xs">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 font-semibold text-emerald-800">
                        {preview.summary.new_count} New
                      </span>
                      <span className="rounded-full bg-amber-100 px-2.5 py-0.5 font-semibold text-amber-800">
                        {preview.summary.duplicate_count} Duplicate
                        {(preview.summary.in_import_duplicate_count || 0) > 0
                          ? ` (${preview.summary.in_import_duplicate_count} in this import)`
                          : ""}
                      </span>
                      <span className="rounded-full bg-slate-200 px-2.5 py-0.5 font-semibold text-slate-700">
                        {preview.summary.unsupported_count} Unsupported
                      </span>
                      <span className="text-slate-500">
                        {preview.summary.skipped_hidden_count} hidden/system skipped ·{" "}
                        <strong>{includedFiles.length}</strong> selected to import
                      </span>
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() =>
                          setFiles(
                            files.map((f) =>
                              f.status === "new" && !isRowFolderExcluded(f) ? { ...f, include: true } : f
                            )
                          )
                        }
                        className="rounded border border-slate-300 px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                      >
                        Tick All New
                      </button>
                      <button
                        type="button"
                        onClick={() => setFiles(files.map((f) => ({ ...f, include: false })))}
                        className="rounded border border-slate-300 px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                      >
                        Untick All
                      </button>
                      <button
                        type="button"
                        onClick={() => setShowKeywordModal(true)}
                        className="inline-flex items-center gap-1 rounded border border-teal-300 bg-teal-50 px-2.5 py-1 text-[11px] font-semibold text-teal-800 hover:bg-teal-100"
                      >
                        <Tags className="h-3 w-3" /> Edit Type Keywords
                      </button>
                    </div>
                  </div>

                  {/* In-import Duplicate Banner */}
                  {(preview.summary.in_import_duplicate_count || 0) > 0 && (
                    <div className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-950">
                      <CopyCheck className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
                      <div>
                        <strong>{preview.summary.in_import_duplicate_count} exact duplicate file(s) found within this import</strong>{" "}
                        (identical SHA-256 checksum). The duplicate copies are flagged as{" "}
                        <span className="font-semibold">Duplicate (in this import)</span> and unticked by default so you only store one copy.
                      </div>
                    </div>
                  )}

                  {/* 2a: Folder -> Application Mapping */}
                  {mappings.length > 0 && (
                    <div className="rounded-xl border border-slate-200 bg-white p-3.5">
                      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <h4 className="text-xs font-bold text-slate-900">
                            Folder → Application Mapping (Every Folder With Files at Any Depth)
                          </h4>
                          <p className="text-[11px] text-slate-500">
                            Top-level files link directly to Family <strong>{preview.family.internal_ref}</strong>.
                            Set each folder to Whole family, a new/existing application, <strong>Same application as another folder</strong>, or <strong>Exclude this folder</strong>.
                          </p>
                        </div>
                      </div>
                      <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
                        {mappings.map((m, idx) => {
                          const depth = Math.max(1, m.depth || m.subfolder_name.split("/").length);
                          const indentPx = Math.min((depth - 1) * 18, 54);
                          const needsTypeConfirm =
                            m.mode === "create_new" && m.requires_type_confirmation && !m.type_confirmed;
                          return (
                            <div
                              key={m.subfolder_name}
                              className={`grid grid-cols-1 items-center gap-2 rounded-lg border p-2.5 text-xs md:grid-cols-12 ${
                                m.mode === "excluded"
                                  ? "border-slate-200 bg-slate-100/80 opacity-75"
                                  : needsTypeConfirm
                                  ? "border-amber-400 bg-amber-50/50"
                                  : "border-slate-200 bg-slate-50"
                              }`}
                            >
                              <div className="md:col-span-4" style={{ paddingLeft: `${indentPx}px` }}>
                                <div className="flex items-center gap-1.5 font-mono font-semibold text-slate-900">
                                  {depth > 1 && <span className="text-slate-400">↳</span>}
                                  <span className="break-all">{m.subfolder_name}/</span>
                                </div>
                                <div className="text-[10px] text-slate-500">
                                  {m.supported_file_count} supported of {m.file_count} file(s)
                                  {m.guess_reason ? ` · ${m.guess_reason}` : ""}
                                </div>
                              </div>

                              <div className="md:col-span-3">
                                <select
                                  value={m.mode}
                                  onChange={(e) => handleChangeSubfolderMode(idx, e.target.value as any)}
                                  className="w-full rounded border border-slate-300 bg-white px-2 py-1 text-xs font-medium"
                                >
                                  <option value="family">Whole family ({preview.family.internal_ref})</option>
                                  <option value="create_new">Create new application from folder</option>
                                  <option value="existing">Map to existing application</option>
                                  <option value="same_as">Same application as another folder...</option>
                                  <option value="excluded">Exclude this folder</option>
                                </select>
                              </div>

                              {m.mode === "existing" && (
                                <div className="md:col-span-5">
                                  <select
                                    value={m.existing_application_id ?? ""}
                                    onChange={(e) => {
                                      const next = [...mappings];
                                      next[idx] = {
                                        ...next[idx],
                                        existing_application_id: e.target.value ? Number(e.target.value) : null,
                                      };
                                      setMappings(next);
                                    }}
                                    className="w-full rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                                  >
                                    <option value="">Select existing application...</option>
                                    {preview.existing_applications.map((a) => (
                                      <option key={a.id} value={a.id}>
                                        [{a.jurisdiction_code}] {a.application_number || a.title || `App #${a.id}`} ({a.application_type})
                                      </option>
                                    ))}
                                  </select>
                                </div>
                              )}

                              {m.mode === "same_as" && (
                                <div className="md:col-span-5">
                                  <select
                                    value={m.same_as_subfolder || ""}
                                    onChange={(e) => {
                                      const next = [...mappings];
                                      next[idx] = {
                                        ...next[idx],
                                        same_as_subfolder: e.target.value || null,
                                      };
                                      setMappings(next);
                                    }}
                                    className={`w-full rounded border px-2 py-1 text-xs ${
                                      !m.same_as_subfolder
                                        ? "border-amber-400 bg-amber-50 text-amber-900"
                                        : "border-slate-300 bg-white"
                                    }`}
                                  >
                                    <option value="">Select target folder...</option>
                                    {mappings
                                      .filter((other) => other.subfolder_name !== m.subfolder_name && other.mode !== "excluded")
                                      .map((other) => (
                                        <option key={other.subfolder_name} value={other.subfolder_name}>
                                          {other.subfolder_name}/ ({describeMappingShort(other, preview)})
                                        </option>
                                      ))}
                                  </select>
                                </div>
                              )}

                              {m.mode === "create_new" && (
                                <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-3 md:col-span-5">
                                  <select
                                    value={m.new_jurisdiction_code || ""}
                                    onChange={(e) => {
                                      const next = [...mappings];
                                      next[idx] = { ...next[idx], new_jurisdiction_code: e.target.value || null };
                                      setMappings(next);
                                    }}
                                    className={`rounded border px-2 py-1 text-xs ${
                                      !m.new_jurisdiction_code
                                        ? "border-amber-400 bg-amber-50 text-amber-900"
                                        : "border-slate-300 bg-white"
                                    }`}
                                  >
                                    <option value="">Pick Jurisdiction *</option>
                                    {preview.jurisdictions.map((j) => (
                                      <option key={j.code} value={j.code}>
                                        {j.code} — {j.name}
                                      </option>
                                    ))}
                                  </select>
                                  <select
                                    value={m.new_application_type || ""}
                                    onChange={(e) => {
                                      const next = [...mappings];
                                      next[idx] = {
                                        ...next[idx],
                                        new_application_type: e.target.value || null,
                                        type_confirmed: Boolean(e.target.value),
                                      };
                                      setMappings(next);
                                    }}
                                    className={`rounded border px-2 py-1 text-xs ${
                                      needsTypeConfirm
                                        ? "border-amber-500 bg-amber-50 font-semibold text-amber-900"
                                        : "border-slate-300 bg-white"
                                    }`}
                                  >
                                    {(!m.new_application_type || m.requires_type_confirmation) && (
                                      <option value="">
                                        {m.requires_type_confirmation
                                          ? "Confirm First-Filing Type * (drives 12m priority)"
                                          : "Pick Application Type *"}
                                      </option>
                                    )}
                                    {APP_TYPE_OPTIONS.map((opt) => (
                                      <option key={opt.value} value={opt.value}>
                                        {opt.label}
                                      </option>
                                    ))}
                                  </select>
                                  <input
                                    type="text"
                                    value={m.new_title || ""}
                                    onChange={(e) => {
                                      const next = [...mappings];
                                      next[idx] = { ...next[idx], new_title: e.target.value };
                                      setMappings(next);
                                    }}
                                    placeholder="Label / title (number & dates blank)"
                                    className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                                  />
                                </div>
                              )}

                              {m.mode === "family" && (
                                <div className="text-[11px] text-slate-600 md:col-span-5">
                                  Files in this folder link to Whole Family <strong>{preview.family.internal_ref}</strong>.
                                </div>
                              )}

                              {m.mode === "excluded" && (
                                <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-600 md:col-span-5">
                                  <Ban className="h-3.5 w-3.5 text-slate-500" /> Folder excluded — its files will not be copied.
                                </div>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  {mappingValidationIssues.length > 0 && (
                    <div className="rounded-lg border border-amber-300 bg-amber-50 px-3.5 py-2 text-xs text-amber-950">
                      <strong>Action required before confirming:</strong> {mappingValidationIssues.join(" · ")}
                    </div>
                  )}

                  {/* 2b: Preview File Table */}
                  <div className="max-h-[40vh] overflow-auto rounded-xl border border-slate-200 bg-white">
                    <table className="w-full text-left text-xs">
                      <thead className="sticky top-0 z-10 border-b border-slate-200 bg-slate-100 text-[11px] font-semibold text-slate-700">
                        <tr>
                          <th className="px-3 py-2 text-center">Include</th>
                          <th className="px-3 py-2">File Name</th>
                          <th className="px-3 py-2">Document Type</th>
                          <th className="px-3 py-2">Links To</th>
                          <th className="px-3 py-2">Document Date</th>
                          <th className="px-3 py-2">Status</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {files.length === 0 ? (
                          <tr>
                            <td colSpan={6} className="px-4 py-6 text-center text-slate-500">
                              No visible files found in this folder.
                            </td>
                          </tr>
                        ) : (
                          files.map((row, idx) => {
                            const isUnsupported = row.status === "unsupported";
                            const folderExcluded = isRowFolderExcluded(row);
                            const dupCopyCount = row.in_import_duplicate_paths?.length || 0;
                            return (
                              <tr
                                key={row.relative_path}
                                className={
                                  folderExcluded
                                    ? "bg-slate-100/80 text-slate-400"
                                    : row.include
                                    ? "bg-white hover:bg-slate-50"
                                    : "bg-slate-50/70 text-slate-500"
                                }
                              >
                                <td className="px-3 py-2 text-center">
                                  <input
                                    type="checkbox"
                                    checked={row.include && !folderExcluded}
                                    disabled={isUnsupported || folderExcluded}
                                    onChange={(e) => {
                                      const next = [...files];
                                      next[idx] = { ...next[idx], include: e.target.checked };
                                      setFiles(next);
                                    }}
                                  />
                                </td>
                                <td className="px-3 py-2">
                                  <div className="flex items-center gap-1.5 font-medium text-slate-900">
                                    <FileText className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                                    <span className="break-all">{row.filename}</span>
                                    <span className="shrink-0 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] uppercase text-slate-600">
                                      {row.extension.replace(".", "")}
                                    </span>
                                  </div>
                                  <div className="mt-0.5 flex flex-wrap items-center gap-2 font-mono text-[10px] text-slate-400">
                                    <span>{row.relative_path}</span>
                                    <span>· {formatBytes(row.file_size_bytes)}</span>
                                    {dupCopyCount > 0 && (
                                      <span className="rounded bg-amber-100 px-1.5 py-0.5 font-sans font-semibold text-amber-800">
                                        {dupCopyCount} duplicate copy/copies in import
                                      </span>
                                    )}
                                  </div>
                                </td>
                                <td className="px-3 py-2">
                                  <select
                                    value={row.document_type}
                                    disabled={isUnsupported || folderExcluded}
                                    onChange={(e) => {
                                      const next = [...files];
                                      next[idx] = { ...next[idx], document_type: e.target.value };
                                      setFiles(next);
                                    }}
                                    className="w-full min-w-[130px] rounded border border-slate-300 bg-white px-2 py-1 text-xs disabled:bg-slate-100"
                                  >
                                    {preview.available_document_types.map((dt) => (
                                      <option key={dt} value={dt}>
                                        {dt}
                                      </option>
                                    ))}
                                  </select>
                                  {row.matched_keyword && (
                                    <div className="mt-0.5 text-[10px] text-slate-400">
                                      matched "{row.matched_keyword}"
                                    </div>
                                  )}
                                </td>
                                <td className="px-3 py-2">
                                  <select
                                    value={
                                      row.link_mode === "application" && row.link_application_id
                                        ? `app:${row.link_application_id}`
                                        : row.link_mode
                                    }
                                    disabled={isUnsupported || folderExcluded}
                                    onChange={(e) => {
                                      const val = e.target.value;
                                      const next = [...files];
                                      if (val.startsWith("app:")) {
                                        next[idx] = {
                                          ...next[idx],
                                          link_mode: "application",
                                          link_application_id: Number(val.slice(4)),
                                        };
                                      } else {
                                        next[idx] = {
                                          ...next[idx],
                                          link_mode: val as "family" | "subfolder",
                                          link_application_id: null,
                                        };
                                      }
                                      setFiles(next);
                                    }}
                                    className="w-full min-w-[195px] rounded border border-slate-300 bg-white px-2 py-1 text-xs disabled:bg-slate-100"
                                  >
                                    {row.subfolder_name && (
                                      <option value="subfolder">{getSubfolderSummaryLabel(row.subfolder_name)}</option>
                                    )}
                                    <option value="family">Whole family ({preview.family.internal_ref})</option>
                                    {preview.existing_applications.map((a) => (
                                      <option key={a.id} value={`app:${a.id}`}>
                                        [{a.jurisdiction_code}] {a.application_number || a.title || `App #${a.id}`}
                                      </option>
                                    ))}
                                  </select>
                                </td>
                                <td className="px-3 py-2">
                                  <input
                                    type="date"
                                    value={row.document_date || ""}
                                    disabled={isUnsupported || folderExcluded}
                                    onChange={(e) => {
                                      const next = [...files];
                                      next[idx] = {
                                        ...next[idx],
                                        document_date: e.target.value || null,
                                      };
                                      setFiles(next);
                                    }}
                                    className="rounded border border-slate-300 bg-white px-2 py-1 text-xs disabled:bg-slate-100"
                                  />
                                  <div className="mt-0.5 text-[10px] text-slate-400">
                                    {row.document_date_source === "filename"
                                      ? "from filename"
                                      : row.document_date_source === "pdf_metadata"
                                      ? "from PDF date"
                                      : row.document_date_source === "docx_metadata"
                                      ? "from Word date"
                                      : row.document_date_source === "xlsx_metadata"
                                      ? "from Excel date"
                                      : "blank"}
                                  </div>
                                </td>
                                <td className="px-3 py-2">
                                  {folderExcluded ? (
                                    <span className="inline-block rounded-full bg-slate-200 px-2 py-0.5 text-[10px] font-semibold text-slate-600">
                                      excluded folder
                                    </span>
                                  ) : (
                                    <span
                                      title={row.status_reason || undefined}
                                      className={`inline-block rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                                        row.status === "new"
                                          ? "bg-emerald-100 text-emerald-800"
                                          : row.status === "duplicate"
                                          ? "bg-amber-100 text-amber-800"
                                          : "bg-slate-200 text-slate-700"
                                      }`}
                                    >
                                      {row.status === "duplicate"
                                        ? row.duplicate_scope === "within_import"
                                          ? "Duplicate (in this import)"
                                          : "Duplicate (in Vault)"
                                        : row.status}
                                    </span>
                                  )}
                                  {row.status_reason && !folderExcluded && (
                                    <div className="mt-0.5 max-w-[200px] text-[10px] text-slate-500">
                                      {row.status_reason}
                                    </div>
                                  )}
                                </td>
                              </tr>
                            );
                          })
                        )}
                      </tbody>
                    </table>
                  </div>

                  {/* Confirm Footer */}
                  <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3.5">
                    <div className="text-[11px] text-slate-600">
                      <strong>Safety Guarantee:</strong> Creates a SHA-256 verified backup before copying;{" "}
                      never moves or modifies your original files; indexes PDFs (OCR), Word, Excel &amp; images;{" "}
                      and never creates invoices, quotations, or deadline rows automatically.
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={onClose}
                        disabled={committing}
                        className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        onClick={handleConfirmImport}
                        disabled={
                          !vaultOnline ||
                          committing ||
                          includedFiles.length === 0 ||
                          mappingValidationIssues.length > 0
                        }
                        className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-40"
                      >
                        <FolderInput className="h-3.5 w-3.5" />
                        {committing
                          ? "Creating Backup & Importing..."
                          : `Confirm & Import (${includedFiles.length} File${includedFiles.length === 1 ? "" : "s"})`}
                      </button>
                    </div>
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </Modal>

      {/* Nested Keyword Rules Editor Modal */}
      <Modal
        open={showKeywordModal}
        onClose={() => setShowKeywordModal(false)}
        title="Customize Document-Type Keywords"
        subtitle="Changes are saved in app settings and applied immediately when re-scanning your folder."
        maxWidthClass="max-w-2xl"
      >
        <KeywordRulesEditor
          compact
          onSaved={() => {
            setShowKeywordModal(false);
            if (preview) {
              runPreview();
            }
          }}
        />
      </Modal>
    </>
  );
};
