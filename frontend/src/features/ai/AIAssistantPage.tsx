import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Cpu,
  FileSearch,
  FileText,
  Lock,
  Mail,
  RefreshCw,
  Settings,
  ShieldAlert,
  Sparkles,
  Trash2,
} from "lucide-react";
import { api } from "../../api/client";
import { AIAnalysisItem, AIDraftItem, AIStatus, DocumentItem } from "../../types";

interface Props {
  initialDocumentId?: number | null;
  onOpenDocument: (docId: number) => void;
  onOpenDeadlines: () => void;
  onOpenFinancialsComparison: () => void;
  onStatusChanged?: () => void;
}

type AITab = "analyze" | "extract_quote" | "drafts";

export const AIAssistantPage: React.FC<Props> = ({
  initialDocumentId,
  onOpenDocument,
  onOpenDeadlines,
  onOpenFinancialsComparison,
  onStatusChanged,
}) => {
  const [tab, setTab] = useState<AITab>("analyze");
  const [aiStatus, setAiStatus] = useState<AIStatus | null>(null);
  const [analyses, setAnalyses] = useState<AIAnalysisItem[]>([]);
  const [drafts, setDrafts] = useState<AIDraftItem[]>([]);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [firms, setFirms] = useState<any[]>([]);
  const [attorneys, setAttorneys] = useState<any[]>([]);
  const [families, setFamilies] = useState<any[]>([]);
  const [applications, setApplications] = useState<any[]>([]);
  const [jurisdictions, setJurisdictions] = useState<any[]>([]);

  const [showSettings, setShowSettings] = useState(false);
  const [settingsUrl, setSettingsUrl] = useState("http://127.0.0.1:1234/v1");
  const [settingsEnabled, setSettingsEnabled] = useState(true);
  const [settingsModel, setSettingsModel] = useState("");

  // Document Analysis state
  const [selectedDocId, setSelectedDocId] = useState<string>(initialDocumentId ? String(initialDocumentId) : "");
  const [analysisType, setAnalysisType] = useState("office_action_review");
  const [customPrompt, setCustomPrompt] = useState("");

  // Email / PDF Quotation Extraction state
  const [quoteMode, setQuoteMode] = useState<"email_text" | "email_file" | "pdf">("email_text");
  const [quotePdfId, setQuotePdfId] = useState("");
  const [emlFile, setEmlFile] = useState<File | null>(null);
  const [emailSubject, setEmailSubject] = useState("");
  const [emailSender, setEmailSender] = useState("");
  const [emailDate, setEmailDate] = useState("");
  const [emailText, setEmailText] = useState("");
  const [quoteFamilyId, setQuoteFamilyId] = useState("");
  const [quoteAppId, setQuoteAppId] = useState("");

  // Drafts filter + inline edits
  const [draftFilter, setDraftFilter] = useState<string>("all");
  const [draftEdits, setDraftEdits] = useState<Record<number, Record<string, any>>>({});

  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadAll = async () => {
    const [st, an, dr, docs, frm, att, fam, apps, jur] = await Promise.all([
      api.getAiStatus(),
      api.getAiAnalyses(),
      api.getAiDrafts(),
      api.getDocuments({ latest_only: true }),
      api.getLawFirms(),
      api.getAttorneys(),
      api.getFamilies(),
      api.getApplications(),
      api.getJurisdictions(),
    ]);
    setAiStatus(st);
    setSettingsUrl(st.lm_studio_url || "http://127.0.0.1:1234/v1");
    setSettingsEnabled(Boolean(st.ai_enabled));
    setSettingsModel(st.selected_model || "");
    setAnalyses(an);
    setDrafts(dr);
    setDocuments(docs);
    setFirms(frm);
    setAttorneys(att);
    setFamilies(fam);
    setApplications(apps);
    setJurisdictions(jur);

    if (!selectedDocId && docs.length > 0) {
      const firstReady = docs.find((d: DocumentItem) => !d.exclude_from_ai_index) || docs[0];
      if (firstReady) setSelectedDocId(String(firstReady.id));
    }
    if (!quotePdfId && docs.length > 0) {
      const pdfDoc = docs.find((d: DocumentItem) => !d.exclude_from_ai_index && d.mime_type === "application/pdf");
      if (pdfDoc) setQuotePdfId(String(pdfDoc.id));
    }
  };

  useEffect(() => {
    loadAll().catch((e) => setErrorMsg(e.message || "Failed to load local AI status."));
  }, []);

  useEffect(() => {
    if (initialDocumentId) {
      setSelectedDocId(String(initialDocumentId));
      setTab("analyze");
    }
  }, [initialDocumentId]);

  const getDraftForm = (d: AIDraftItem) => {
    if (draftEdits[d.id]) return draftEdits[d.id];
    const p = d.proposed_payload || {};
    return {
      law_firm_id: p.suggested_law_firm_id ? String(p.suggested_law_firm_id) : "",
      attorney_id: p.suggested_attorney_id ? String(p.suggested_attorney_id) : "",
      family_id: p.suggested_family_id ? String(p.suggested_family_id) : "",
      application_id: p.suggested_application_id ? String(p.suggested_application_id) : "",
      jurisdiction_code: p.jurisdiction_code || "USPTO",
      stage: p.stage || "Prosecution",
      quote_reference: p.quote_reference || "",
      quote_date: p.quote_date || new Date().toISOString().slice(0, 10),
      valid_until: p.valid_until || "",
      currency: p.currency || "USD",
      line_items: p.line_items || [{ fee_category: "attorney_fee", description: "Quoted fee", amount_original: 0 }],
      title: p.title || "",
      due_date: p.due_date || "",
      classification: p.classification || "statutory_extendable",
      notes: p.notes || p.confidence_note || "",
    };
  };

  const setDraftField = (draftId: number, draft: AIDraftItem, field: string, value: any) => {
    const current = getDraftForm(draft);
    setDraftEdits((prev) => ({
      ...prev,
      [draftId]: { ...current, [field]: value },
    }));
  };

  const pendingCount = drafts.filter((d) => d.review_status === "pending_review").length;

  const filteredDrafts = drafts.filter((d) => {
    if (draftFilter === "all") return true;
    return d.review_status === draftFilter;
  });

  const handleAnalyzeDoc = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedDocId) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await api.analyzeDocument(Number(selectedDocId), {
        analysis_type: analysisType,
        custom_prompt: customPrompt || undefined,
      });
      await loadAll();
      onStatusChanged?.();
      if (res.extraction_status === "extraction_failed") {
        setErrorMsg(
          res.warnings?.[0] ||
            "Model reply could not be parsed as valid JSON (extraction_failed). No deadlines or quotations were extracted."
        );
      } else {
        setStatusMsg(
          `Analysis completed via ${res.model_name}. Generated ${res.drafts?.length || 0} provisional draft(s) requiring verification.${
            res.coverage?.truncated ? ` (${res.coverage.summary})` : ""
          }`
        );
        if ((res.drafts?.length || 0) > 0) {
          setTab("drafts");
        }
      }
    } catch (err: any) {
      setErrorMsg(err.message || "AI request failed.");
      await loadAll().catch(() => {});
    } finally {
      setBusy(false);
    }
  };

  const handleExtractQuote = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      let res: any;
      if (quoteMode === "pdf") {
        if (!quotePdfId) throw new Error("Select a Vault PDF first.");
        res = await api.extractQuotationPdf({
          document_id: Number(quotePdfId),
          family_id: quoteFamilyId ? Number(quoteFamilyId) : null,
          application_id: quoteAppId ? Number(quoteAppId) : null,
        });
      } else if (quoteMode === "email_file") {
        if (!emlFile) throw new Error("Select an .eml email file first.");
        const fd = new FormData();
        fd.append("file", emlFile);
        if (emailSubject) fd.append("subject", emailSubject);
        if (emailSender) fd.append("sender", emailSender);
        if (emailDate) fd.append("email_date", emailDate);
        if (quoteFamilyId) fd.append("family_id", quoteFamilyId);
        if (quoteAppId) fd.append("application_id", quoteAppId);
        res = await api.extractQuotationEmailForm(fd);
      } else {
        if (!emailText.trim()) throw new Error("Paste the quotation email body text.");
        res = await api.extractQuotationEmailText({
          email_text: emailText,
          subject: emailSubject || undefined,
          sender: emailSender || undefined,
          email_date: emailDate || undefined,
          family_id: quoteFamilyId ? Number(quoteFamilyId) : null,
          application_id: quoteAppId ? Number(quoteAppId) : null,
        });
      }
      await loadAll();
      onStatusChanged?.();
      const attNotice =
        res.pdf_attachments && res.pdf_attachments.length > 0
          ? ` Notice: PDF attachment(s) detected (${res.pdf_attachments.join(", ")}) — upload to the Document Vault and run Extract Quotation → Existing Vault PDF.`
          : "";
      if (res.extraction_status === "extraction_failed") {
        setErrorMsg(
          (res.warnings?.[0] ||
            "Model reply could not be parsed as valid JSON (extraction_failed). No quotation draft was extracted.") +
            attNotice
        );
      } else {
        setStatusMsg(
          `Email processed via ${res.model_name} (${res.drafts?.length || 0} provisional draft(s) queued).${attNotice}`
        );
        if ((res.drafts?.length || 0) > 0) {
          setTab("drafts");
        }
      }
    } catch (err: any) {
      setErrorMsg(err.message || "Quotation extraction failed.");
      await loadAll().catch(() => {});
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyDraft = async (draft: AIDraftItem) => {
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    const form = getDraftForm(draft);
    try {
      const overrides: Record<string, any> =
        draft.target_entity_type === "quotation"
          ? {
              law_firm_id: form.law_firm_id ? Number(form.law_firm_id) : null,
              attorney_id: form.attorney_id ? Number(form.attorney_id) : null,
              family_id: form.family_id ? Number(form.family_id) : null,
              application_id: form.application_id ? Number(form.application_id) : null,
              jurisdiction_code: form.jurisdiction_code,
              stage: form.stage,
              quote_reference: form.quote_reference || null,
              quote_date: form.quote_date,
              valid_until: form.valid_until || null,
              currency: form.currency,
              line_items: form.line_items,
              notes: form.notes || null,
            }
          : {
              application_id: form.application_id ? Number(form.application_id) : null,
              title: form.title,
              due_date: form.due_date,
              classification: form.classification,
              notes: form.notes || null,
            };
      await api.verifyAiDraft(draft.id, { overrides });
      await loadAll();
      setStatusMsg(
        draft.target_entity_type === "quotation"
          ? `Quotation draft #${draft.id} verified and committed to Financial Ledger (USD + historical FX).`
          : `Deadline draft #${draft.id} saved as a PROVISIONAL AI deadline. Review and verify it before relying on it or syncing to Calendar.`
      );
    } catch (err: any) {
      setErrorMsg(err.message || "Failed to verify draft.");
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyCommittedDeadline = async (deadlineId: number) => {
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      await api.verifyDeadline(deadlineId);
      await loadAll();
      setStatusMsg(`Deadline DL#${deadlineId} manually verified and locked.`);
    } catch (err: any) {
      setErrorMsg(err.message || "Failed to verify deadline.");
    } finally {
      setBusy(false);
    }
  };

  const handleRejectDraft = async (draftId: number) => {
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      await api.rejectAiDraft(draftId, "Dismissed by user during review");
      await loadAll();
      setStatusMsg(`Draft #${draftId} rejected and excluded from financial/deadline ledgers.`);
    } catch (err: any) {
      setErrorMsg(err.message || "Failed to reject draft.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Local AI Document Analysis &amp; Quote Extraction</h1>
          <p className="text-xs text-slate-500">
            Strictly loopback LM Studio via guarded httpx gateway · Zero cloud AI · All AI extractions remain provisional until verified
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowSettings((s) => !s)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <Settings className="h-3.5 w-3.5" /> LM Studio Settings
          </button>
          <button
            type="button"
            onClick={() => loadAll()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh Status
          </button>
        </div>
      </div>

      {/* Explicit Availability / Timeout Banner */}
      {aiStatus && !aiStatus.available && (
        <div
          className={`flex flex-wrap items-start justify-between gap-3 rounded-xl border p-4 text-xs ${
            aiStatus.state === "lm_studio_timeout"
              ? "border-rose-300 bg-rose-50 text-rose-950"
              : "border-amber-300 bg-amber-50 text-amber-950"
          }`}
        >
          <div className="flex items-start gap-2.5">
            <ShieldAlert
              className={`mt-0.5 h-5 w-5 shrink-0 ${
                aiStatus.state === "lm_studio_timeout" ? "text-rose-700" : "text-amber-700"
              }`}
            />
            <div>
              <div className="text-sm font-bold">
                {aiStatus.state === "lm_studio_timeout"
                  ? "Local LM Studio Timed Out"
                  : `AI Unavailable (${aiStatus.state.replace(/_/g, " ")})`}
              </div>
              <p className="mt-0.5 leading-relaxed">{aiStatus.message}</p>
              <p className="mt-1 text-[11px] opacity-90">
                Existing saved AI analyses, provisional drafts, and your Vault documents remain safe and accessible below.
              </p>
            </div>
          </div>
          <span className="rounded-full bg-amber-200/80 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-slate-900">
            Loopback: {aiStatus.lm_studio_url}
          </span>
        </div>
      )}

      {aiStatus && aiStatus.available && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-950">
          <div className="flex items-center gap-2">
            <Cpu className="h-4 w-4 text-emerald-700" />
            <span>
              <strong>Local LM Studio Online:</strong> Model <span className="font-mono font-bold">{aiStatus.selected_model}</span> at{" "}
              <span className="font-mono">{aiStatus.lm_studio_url}</span> (Loopback 127.0.0.1 only)
            </span>
          </div>
          <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-800">
            Zero Cloud AI · httpx Guarded
          </span>
        </div>
      )}

      {/* Optional LM Studio Settings Drawer */}
      {showSettings && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setErrorMsg(null);
            setStatusMsg(null);
            try {
              const updated = await api.updateAiSettings({
                ai_enabled: settingsEnabled,
                lm_studio_url: settingsUrl,
                ai_selected_model: settingsModel || null,
              });
              setAiStatus(updated);
              onStatusChanged?.();
              setStatusMsg("Local LM Studio settings saved cleanly.");
            } catch (err: any) {
              setErrorMsg(err.message || "Invalid loopback LM Studio URL.");
            }
          }}
          className="rounded-xl border border-slate-200 bg-white p-4 text-xs shadow-sm"
        >
          <h2 className="mb-3 font-semibold text-slate-900">LM Studio Endpoint &amp; Safety Settings</h2>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <div>
              <label className="block font-medium text-slate-700">Loopback Base URL (127.0.0.1 / localhost only)</label>
              <input
                type="text"
                value={settingsUrl}
                onChange={(e) => setSettingsUrl(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
                required
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700">Preferred Local Model ID</label>
              <input
                type="text"
                value={settingsModel}
                onChange={(e) => setSettingsModel(e.target.value)}
                placeholder="Auto-select first loaded model"
                list="lm-models-list"
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
              />
              <datalist id="lm-models-list">
                {(aiStatus?.available_models || []).map((m) => (
                  <option key={m} value={m} />
                ))}
              </datalist>
            </div>
            <div className="flex items-end justify-between gap-2">
              <label className="inline-flex items-center gap-2 font-medium text-slate-700">
                <input
                  type="checkbox"
                  checked={settingsEnabled}
                  onChange={(e) => setSettingsEnabled(e.target.checked)}
                />
                Enable Local LM Studio Calls
              </label>
              <button
                type="submit"
                className="rounded-lg bg-teal-700 px-3.5 py-1.5 font-semibold text-white hover:bg-teal-800"
              >
                Save Settings
              </button>
            </div>
          </div>
        </form>
      )}

      {/* Sub-navigation Tabs */}
      <div className="flex flex-wrap gap-1 border-b border-slate-200">
        {[
          { id: "analyze", label: "Document Analysis", icon: FileSearch },
          { id: "extract_quote", label: "Extract Quotation (PDF / Email)", icon: Mail },
          { id: "drafts", label: `Provisional AI Drafts (${pendingCount} pending)`, icon: Sparkles },
        ].map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id as AITab)}
            className={`inline-flex items-center gap-1.5 border-b-2 px-3.5 py-2 text-xs font-semibold ${
              tab === t.id ? "border-teal-700 text-teal-800" : "border-transparent text-slate-500 hover:text-slate-800"
            }`}
          >
            <t.icon className="h-3.5 w-3.5" /> {t.label}
          </button>
        ))}
      </div>

      {statusMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-medium text-emerald-900">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-700" />
          <span>{statusMsg}</span>
        </div>
      )}

      {errorMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-900">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-700" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* TAB 1: DOCUMENT ANALYSIS */}
      {tab === "analyze" && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <form
            onSubmit={handleAnalyzeDoc}
            className="space-y-3 rounded-xl border border-slate-200 bg-white p-5 text-xs shadow-sm lg:col-span-5"
          >
            <div className="flex items-center gap-2">
              <Bot className="h-4 w-4 text-teal-700" />
              <h2 className="text-sm font-semibold text-slate-900">Analyze Vault Document Locally</h2>
            </div>
            <p className="text-slate-500">
              Respects privacy opt-outs (Exclude from AI Index) and stores extracted deadlines/quotes as provisional drafts.
            </p>

            <div>
              <label className="block font-medium text-slate-700">Vault Document</label>
              <select
                value={selectedDocId}
                onChange={(e) => setSelectedDocId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-2 text-xs"
                required
              >
                <option value="">Select document...</option>
                {documents.map((d) => (
                  <option key={d.id} value={d.id} disabled={d.exclude_from_ai_index}>
                    {d.exclude_from_ai_index ? "[AI EXCLUDED] " : ""}
                    {d.document_type}: {d.title}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block font-medium text-slate-700">Analysis Task</label>
              <select
                value={analysisType}
                onChange={(e) => setAnalysisType(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-2 text-xs"
              >
                <option value="office_action_review">Office Action Review &amp; Citations</option>
                <option value="extract_deadlines">Extract Provisional Deadlines</option>
                <option value="extract_quotation">Extract Attorney Fee Quotation</option>
                <option value="general_summary">General Patent Document Summary</option>
              </select>
            </div>

            <div>
              <label className="block font-medium text-slate-700">Custom Instructions (optional)</label>
              <textarea
                rows={3}
                value={customPrompt}
                onChange={(e) => setCustomPrompt(e.target.value)}
                placeholder="e.g., Focus on independent claims 1 & 10 prior art rejections and shortened response dates."
                className="mt-1 w-full rounded-lg border border-slate-300 p-2.5 text-xs"
              />
            </div>

            <button
              type="submit"
              disabled={busy || !aiStatus?.available || !selectedDocId}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-teal-700 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-40"
            >
              <Cpu className="h-3.5 w-3.5" />
              {busy
                ? "Running Local LM Studio..."
                : aiStatus?.available
                ? "Run Local AI Analysis"
                : aiStatus?.state === "lm_studio_timeout"
                ? "LM Studio Timed Out"
                : "AI Unavailable"}
            </button>
          </form>

          {/* Past Analyses & Citations */}
          <div className="space-y-3 lg:col-span-7">
            <h2 className="text-sm font-semibold text-slate-900">
              Saved Local AI Analyses ({analyses.length})
            </h2>
            {analyses.length === 0 ? (
              <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-xs text-slate-500">
                No AI analyses recorded yet. Select a Vault document on the left when LM Studio is running.
              </div>
            ) : (
              analyses.map((an) => (
                <div
                  key={an.id}
                  className={`rounded-xl border bg-white p-4 text-xs shadow-sm ${
                    an.extraction_status === "extraction_failed" ? "border-rose-300" : "border-slate-200"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="rounded bg-slate-900 px-2 py-0.5 text-[10px] font-bold uppercase text-white">
                        {an.analysis_type.replace(/_/g, " ")}
                      </span>
                      {an.extraction_status === "extraction_failed" && (
                        <span className="rounded bg-rose-700 px-2 py-0.5 text-[10px] font-bold uppercase text-white">
                          Extraction Failed
                        </span>
                      )}
                      <button
                        type="button"
                        onClick={() => onOpenDocument(an.document_id)}
                        className="ml-1 font-semibold text-teal-800 hover:underline"
                      >
                        {an.source_document?.title || `Document #${an.document_id}`}
                      </button>
                    </div>
                    <span className="font-mono text-[10px] text-slate-500">
                      {an.model_name} · {an.created_at?.slice(0, 16)}
                    </span>
                  </div>

                  {an.coverage && (
                    <div
                      className={`mt-2 rounded-lg px-2.5 py-1.5 text-[11px] font-medium ${
                        an.coverage.truncated
                          ? "border border-amber-300 bg-amber-50 text-amber-950"
                          : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {an.coverage.summary}
                    </div>
                  )}

                  {an.warnings && an.warnings.length > 0 && (
                    <div className="mt-2 space-y-1">
                      {an.warnings.map((w, widx) => (
                        <div
                          key={widx}
                          className="flex items-start gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-[11px] font-medium text-rose-900"
                        >
                          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-700" />
                          <span>{w}</span>
                        </div>
                      ))}
                    </div>
                  )}

                  {an.pdf_attachments && an.pdf_attachments.length > 0 && (
                    <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-[11px] text-amber-950">
                      <span>
                        <strong>PDF Attachment Notice:</strong> {an.pdf_attachments.join(", ")} — run{" "}
                        <strong>Extract Quotation → Existing Vault PDF</strong> on uploaded PDF(s).
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          setQuoteMode("pdf");
                          setTab("extract_quote");
                        }}
                        className="rounded bg-amber-800 px-2 py-0.5 text-[10px] font-semibold text-white hover:bg-amber-900"
                      >
                        Extract from PDF →
                      </button>
                    </div>
                  )}

                  <div className="mt-2.5 whitespace-pre-wrap rounded-lg bg-slate-50 p-3 leading-relaxed text-slate-800">
                    {an.output_markdown}
                  </div>

                  {an.citations && an.citations.length > 0 && (
                    <div className="mt-2.5 space-y-1">
                      <div className="text-[10px] font-bold uppercase text-slate-500">Grounded Citations</div>
                      {an.citations.map((c, idx) => (
                        <div key={idx} className="rounded border border-slate-200 bg-white px-2.5 py-1.5 text-[11px]">
                          <span className="mr-1.5 rounded bg-teal-50 px-1.5 py-0.5 font-mono font-bold text-teal-800">
                            p.{c.page || 1}
                          </span>
                          <span className="italic text-slate-700">&ldquo;{c.quote}&rdquo;</span>
                          {c.note && <span className="ml-1.5 text-slate-500">— {c.note}</span>}
                        </div>
                      ))}
                    </div>
                  )}

                  {an.drafts && an.drafts.length > 0 && (
                    <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2">
                      <span className="text-[11px] text-slate-600">
                        Extracted {an.drafts.length} item(s) into Provisional Review Queue
                      </span>
                      <button
                        type="button"
                        onClick={() => setTab("drafts")}
                        className="font-semibold text-teal-700 hover:underline"
                      >
                        Review Drafts →
                      </button>
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* TAB 2: EXTRACT QUOTATION FROM PDF OR EMAIL */}
      {tab === "extract_quote" && (
        <form
          onSubmit={handleExtractQuote}
          className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 text-xs shadow-sm"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Extract Attorney Quotation from Email or PDF</h2>
              <p className="text-slate-500">
                Extracted fee quotes are archived in your local Vault (without duplication) and saved strictly as provisional drafts until you verify them.
              </p>
            </div>
            <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-1">
              {[
                { id: "email_text", label: "Paste Email Text" },
                { id: "email_file", label: "Upload .eml File" },
                { id: "pdf", label: "Existing Vault PDF" },
              ].map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setQuoteMode(m.id as any)}
                  className={`rounded-md px-3 py-1 text-xs font-semibold ${
                    quoteMode === m.id ? "bg-white text-teal-800 shadow-sm" : "text-slate-600"
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <div>
              <label className="block font-medium text-slate-700">Patent Family (optional)</label>
              <select
                value={quoteFamilyId}
                onChange={(e) => setQuoteFamilyId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              >
                <option value="">Auto-detect / Unlinked</option>
                {families.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.internal_ref} — {f.short_name || f.title}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-medium text-slate-700">Patent Application (optional)</label>
              <select
                value={quoteAppId}
                onChange={(e) => setQuoteAppId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              >
                <option value="">Auto-detect / Unlinked</option>
                {applications.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.family_internal_ref} · [{a.jurisdiction_code}] {a.application_number || `#${a.id}`}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {quoteMode === "pdf" ? (
            <div>
              <label className="block font-medium text-slate-700">Select Non-Excluded Vault PDF</label>
              <select
                value={quotePdfId}
                onChange={(e) => setQuotePdfId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-2"
                required
              >
                <option value="">Choose Vault PDF...</option>
                {documents
                  .filter((d) => d.mime_type === "application/pdf")
                  .map((d) => (
                    <option key={d.id} value={d.id} disabled={d.exclude_from_ai_index}>
                      {d.exclude_from_ai_index ? "[AI EXCLUDED] " : ""}
                      {d.document_type}: {d.title} ({d.original_filename})
                    </option>
                  ))}
              </select>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                <div>
                  <label className="block font-medium text-slate-700">Subject</label>
                  <input
                    type="text"
                    value={emailSubject}
                    onChange={(e) => setEmailSubject(e.target.value)}
                    placeholder="e.g. Quote for EPO Regional Phase Entry"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="block font-medium text-slate-700">Sender / Counsel Email</label>
                  <input
                    type="text"
                    value={emailSender}
                    onChange={(e) => setEmailSender(e.target.value)}
                    placeholder="e.g. counsel@cascadiabiotech.example"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="block font-medium text-slate-700">Email Date</label>
                  <input
                    type="date"
                    value={emailDate}
                    onChange={(e) => setEmailDate(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
                  />
                </div>
              </div>

              {quoteMode === "email_file" ? (
                <div>
                  <label className="block font-medium text-slate-700">Select .eml Email File</label>
                  <input
                    type="file"
                    accept=".eml,message/rfc822"
                    onChange={(e) => setEmlFile(e.target.files?.[0] || null)}
                    className="mt-1 block w-full rounded-lg border border-slate-300 p-2"
                  />
                </div>
              ) : (
                <div>
                  <label className="block font-medium text-slate-700">Email Body Content</label>
                  <textarea
                    rows={6}
                    value={emailText}
                    onChange={(e) => setEmailText(e.target.value)}
                    placeholder="Paste fictional attorney quotation email text (e.g. fees in EUR/CAD/SGD/CNY/USD, line items, validity date)..."
                    className="mt-1 w-full rounded-lg border border-slate-300 p-2.5 font-mono text-xs"
                  />
                </div>
              )}
            </div>
          )}

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={busy || !aiStatus?.available}
              className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-40"
            >
              <Sparkles className="h-3.5 w-3.5" />
              {busy
                ? "Extracting Quotation..."
                : aiStatus?.available
                ? "Extract Provisional Quotation Draft"
                : aiStatus?.state === "lm_studio_timeout"
                ? "LM Studio Timed Out"
                : "AI Unavailable"}
            </button>
          </div>
        </form>
      )}

      {/* TAB 3: PROVISIONAL AI DRAFTS QUEUE */}
      {tab === "drafts" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-200 bg-amber-50/80 px-4 py-3 text-xs text-amber-950">
            <div className="flex items-center gap-2">
              <Lock className="h-4 w-4 shrink-0 text-amber-700" />
              <span>
                <strong>Provisional Review Gate:</strong> All AI-extracted quotations, amounts, and deadlines remain{" "}
                <strong>provisional/unverified</strong> until explicitly verified by you.
              </span>
            </div>
            <div className="flex items-center gap-1.5">
              {[
                { id: "all", label: `All (${drafts.length})` },
                { id: "pending_review", label: `Pending (${pendingCount})` },
                { id: "verified", label: "Verified Quotes" },
                { id: "committed_provisional", label: "Provisional Deadlines" },
                { id: "rejected", label: "Rejected" },
              ].map((f) => (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => setDraftFilter(f.id)}
                  className={`rounded-md px-2.5 py-1 text-[11px] font-semibold ${
                    draftFilter === f.id ? "bg-amber-900 text-white" : "bg-white text-amber-950 ring-1 ring-amber-300"
                  }`}
                >
                  {f.label}
                </button>
              ))}
            </div>
          </div>

          {filteredDrafts.length === 0 ? (
            <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-xs text-slate-500">
              No AI drafts in this view.
            </div>
          ) : (
            filteredDrafts.map((d) => {
              const form = getDraftForm(d);
              const isPending = d.review_status === "pending_review";
              const isDeadlineDraft = d.target_entity_type === "deadline";
              return (
                <div
                  key={d.id}
                  className={`rounded-xl border bg-white p-4 text-xs shadow-sm ${
                    isPending ? "border-amber-300" : "border-slate-200"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded bg-slate-900 px-2 py-0.5 text-[10px] font-bold uppercase text-white">
                        {isDeadlineDraft ? "AI Deadline Draft" : "AI Quotation Draft"} #{d.id}
                      </span>
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase ${
                          d.review_status === "pending_review"
                            ? "bg-amber-100 text-amber-900"
                            : d.review_status === "verified"
                            ? "bg-emerald-100 text-emerald-900"
                            : d.review_status === "committed_provisional"
                            ? "bg-indigo-100 text-indigo-900"
                            : "bg-slate-200 text-slate-700"
                        }`}
                      >
                        {d.review_status.replace(/_/g, " ")}
                      </span>
                      {d.source_document && (
                        <button
                          type="button"
                          onClick={() => onOpenDocument(d.source_document!.id)}
                          className="inline-flex items-center gap-1 font-medium text-teal-800 hover:underline"
                        >
                          <FileText className="h-3.5 w-3.5" /> {d.source_document.title}
                        </button>
                      )}
                    </div>
                    <span className="font-mono text-[10px] text-slate-500">Model: {d.model_name || "local"}</span>
                  </div>

                  {d.coverage?.truncated && (
                    <div className="mt-2.5 rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 text-[11px] font-medium text-amber-950">
                      Partial document coverage: {d.coverage.summary}
                    </div>
                  )}

                  {/* Draft Body */}
                  {d.target_entity_type === "quotation" ? (
                    <div className="mt-3 space-y-3">
                      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                        <div>
                          <label className="block font-medium text-slate-700">Law Firm (required to verify)</label>
                          <select
                            disabled={!isPending}
                            value={form.law_firm_id}
                            onChange={(e) => setDraftField(d.id, d, "law_firm_id", e.target.value)}
                            className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 disabled:bg-slate-100"
                          >
                            <option value="">Select Law Firm...</option>
                            {firms.map((f) => (
                              <option key={f.id} value={f.id}>
                                {f.name} ({f.default_currency})
                              </option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <label className="block font-medium text-slate-700">Attorney (optional)</label>
                          <select
                            disabled={!isPending}
                            value={form.attorney_id}
                            onChange={(e) => setDraftField(d.id, d, "attorney_id", e.target.value)}
                            className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 disabled:bg-slate-100"
                          >
                            <option value="">Unassigned</option>
                            {attorneys.map((a) => (
                              <option key={a.id} value={a.id}>
                                {a.full_name}
                              </option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <label className="block font-medium text-slate-700">Jurisdiction</label>
                          <select
                            disabled={!isPending}
                            value={form.jurisdiction_code}
                            onChange={(e) => setDraftField(d.id, d, "jurisdiction_code", e.target.value)}
                            className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 disabled:bg-slate-100"
                          >
                            {jurisdictions.map((j) => (
                              <option key={j.code} value={j.code}>
                                {j.code}
                              </option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <label className="block font-medium text-slate-700">Application (optional)</label>
                          <select
                            disabled={!isPending}
                            value={form.application_id}
                            onChange={(e) => setDraftField(d.id, d, "application_id", e.target.value)}
                            className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 disabled:bg-slate-100"
                          >
                            <option value="">Family / General</option>
                            {applications.map((a) => (
                              <option key={a.id} value={a.id}>
                                {a.family_internal_ref} · [{a.jurisdiction_code}] {a.application_number}
                              </option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <label className="block font-medium text-slate-700">Stage</label>
                          <input
                            type="text"
                            disabled={!isPending}
                            value={form.stage}
                            onChange={(e) => setDraftField(d.id, d, "stage", e.target.value)}
                            className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 disabled:bg-slate-100"
                          />
                        </div>
                        <div>
                          <label className="block font-medium text-slate-700">Currency &amp; Date</label>
                          <div className="mt-1 flex gap-1.5">
                            <input
                              type="text"
                              disabled={!isPending}
                              value={form.currency}
                              onChange={(e) => setDraftField(d.id, d, "currency", e.target.value.toUpperCase())}
                              className="w-20 rounded-lg border border-slate-300 px-2 py-1.5 font-mono disabled:bg-slate-100"
                            />
                            <input
                              type="date"
                              disabled={!isPending}
                              value={form.quote_date}
                              onChange={(e) => setDraftField(d.id, d, "quote_date", e.target.value)}
                              className="flex-1 rounded-lg border border-slate-300 px-2 py-1.5 disabled:bg-slate-100"
                            />
                          </div>
                        </div>
                        <div>
                          <label className="block font-medium text-slate-700">Extracted USD Preview</label>
                          <div className="mt-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 font-mono font-semibold text-slate-800">
                            {d.proposed_payload?.currency} {d.proposed_payload?.total_original ?? 0}
                            {d.proposed_payload?.estimated_total_usd !== null &&
                            d.proposed_payload?.estimated_total_usd !== undefined
                              ? ` (≈ $${Number(d.proposed_payload.estimated_total_usd).toFixed(2)} USD)`
                              : ""}
                          </div>
                        </div>
                      </div>

                      {/* Line Items Table */}
                      <div className="rounded-lg border border-slate-200 bg-slate-50 p-2.5">
                        <div className="mb-1.5 text-[10px] font-bold uppercase text-slate-500">
                          Extracted Line Items (Review / Edit Original Amounts)
                        </div>
                        <div className="space-y-1.5">
                          {(form.line_items || []).map((li: any, idx: number) => (
                            <div key={idx} className="grid grid-cols-12 gap-1.5">
                              <select
                                disabled={!isPending}
                                value={li.fee_category}
                                onChange={(e) => {
                                  const next = [...form.line_items];
                                  next[idx] = { ...li, fee_category: e.target.value };
                                  setDraftField(d.id, d, "line_items", next);
                                }}
                                className="col-span-3 rounded border border-slate-300 bg-white px-2 py-1 disabled:bg-slate-100"
                              >
                                <option value="attorney_fee">Attorney Fee</option>
                                <option value="official_fee">Official Fee</option>
                                <option value="translation_fee">Translation Fee</option>
                                <option value="annuity">Annuity</option>
                                <option value="other">Other</option>
                              </select>
                              <input
                                type="text"
                                disabled={!isPending}
                                value={li.description}
                                onChange={(e) => {
                                  const next = [...form.line_items];
                                  next[idx] = { ...li, description: e.target.value };
                                  setDraftField(d.id, d, "line_items", next);
                                }}
                                className="col-span-6 rounded border border-slate-300 bg-white px-2 py-1 disabled:bg-slate-100"
                              />
                              <input
                                type="number"
                                step="0.01"
                                disabled={!isPending}
                                value={li.amount_original}
                                onChange={(e) => {
                                  const next = [...form.line_items];
                                  next[idx] = { ...li, amount_original: Number(e.target.value) };
                                  setDraftField(d.id, d, "line_items", next);
                                }}
                                className="col-span-3 rounded border border-slate-300 bg-white px-2 py-1 text-right font-mono disabled:bg-slate-100"
                              />
                            </div>
                          ))}
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                        {isPending ? (
                          <div className="flex flex-wrap gap-2">
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => handleVerifyDraft(d)}
                              className="inline-flex items-center gap-1 rounded-lg bg-emerald-700 px-3 py-1.5 font-semibold text-white hover:bg-emerald-800 disabled:opacity-40"
                            >
                              <CheckCircle2 className="h-3.5 w-3.5" /> Verify &amp; Commit Quotation to Ledger
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => handleRejectDraft(d.id)}
                              className="inline-flex items-center gap-1 rounded-lg border border-rose-300 bg-white px-3 py-1.5 font-medium text-rose-700 hover:bg-rose-50 disabled:opacity-40"
                            >
                              <Trash2 className="h-3.5 w-3.5" /> Reject Draft
                            </button>
                          </div>
                        ) : d.review_status === "verified" ? (
                          <button
                            type="button"
                            onClick={onOpenFinancialsComparison}
                            className="font-semibold text-teal-700 hover:underline"
                          >
                            View Committed Quotation #{d.committed_record_id} in Quote Comparison →
                          </button>
                        ) : null}
                      </div>
                    </div>
                  ) : (
                    /* DEADLINE DRAFT */
                    <div className="mt-3 space-y-3">
                      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                        <div className="sm:col-span-2">
                          <label className="block font-medium text-slate-700">Proposed Deadline Title</label>
                          <input
                            type="text"
                            disabled={!isPending}
                            value={form.title}
                            onChange={(e) => setDraftField(d.id, d, "title", e.target.value)}
                            className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 disabled:bg-slate-100"
                          />
                        </div>
                        <div>
                          <label className="block font-medium text-slate-700">
                            Due Date {!form.due_date && isPending ? "(Required — not extracted)" : ""}
                          </label>
                          <input
                            type="date"
                            disabled={!isPending}
                            value={form.due_date}
                            onChange={(e) => setDraftField(d.id, d, "due_date", e.target.value)}
                            className={`mt-1 w-full rounded-lg border px-2.5 py-1.5 disabled:bg-slate-100 ${
                              !form.due_date && isPending ? "border-amber-400 bg-amber-50/40" : "border-slate-300"
                            }`}
                          />
                          {!form.due_date && isPending && (
                            <p className="mt-1 text-[10px] font-medium text-amber-800">
                              No parseable date extracted
                              {d.proposed_payload?.raw_due_date_text
                                ? ` (raw: "${d.proposed_payload.raw_due_date_text}")`
                                : ""}
                              {" — enter a valid due date before accepting."}
                            </p>
                          )}
                        </div>
                        <div>
                          <label className="block font-medium text-slate-700">Patent Application</label>
                          <select
                            disabled={!isPending}
                            value={form.application_id}
                            onChange={(e) => setDraftField(d.id, d, "application_id", e.target.value)}
                            className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 disabled:bg-slate-100"
                          >
                            <option value="">Select Application...</option>
                            {applications.map((a) => (
                              <option key={a.id} value={a.id}>
                                {a.family_internal_ref} · [{a.jurisdiction_code}] {a.application_number || `#${a.id}`}
                              </option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <label className="block font-medium text-slate-700">Classification</label>
                          <select
                            disabled={!isPending}
                            value={form.classification}
                            onChange={(e) => setDraftField(d.id, d, "classification", e.target.value)}
                            className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 disabled:bg-slate-100"
                          >
                            <option value="statutory_non_extendable">Statutory (Non-Extendable)</option>
                            <option value="statutory_extendable">Statutory (Extendable)</option>
                            <option value="annuity">Annuity / Renewal</option>
                            <option value="internal_reminder">Internal Reminder</option>
                          </select>
                        </div>
                        <div>
                          <label className="block font-medium text-slate-700">AI Quote / Note</label>
                          <div className="mt-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-600">
                            {d.proposed_payload?.source_quote || d.proposed_payload?.confidence_note || "—"}
                          </div>
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                        {isPending ? (
                          <div className="flex flex-wrap gap-2">
                            <button
                              type="button"
                              disabled={busy || !form.due_date}
                              onClick={() => handleVerifyDraft(d)}
                              className="inline-flex items-center gap-1 rounded-lg bg-amber-700 px-3 py-1.5 font-semibold text-white hover:bg-amber-800 disabled:opacity-40"
                            >
                              <CheckCircle2 className="h-3.5 w-3.5" /> Save as Provisional Deadline
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => handleRejectDraft(d.id)}
                              className="inline-flex items-center gap-1 rounded-lg border border-rose-300 bg-white px-3 py-1.5 font-medium text-rose-700 hover:bg-rose-50 disabled:opacity-40"
                            >
                              <Trash2 className="h-3.5 w-3.5" /> Reject Draft
                            </button>
                          </div>
                        ) : d.committed_record_id ? (
                          <div className="flex flex-wrap items-center gap-3">
                            <span className="text-[11px] font-medium text-slate-700">
                              Deadline DL#{d.committed_record_id} status:{" "}
                              <strong className="uppercase">
                                {d.committed_deadline_verification_status || "provisional"}
                              </strong>
                            </span>
                            {d.committed_deadline_verification_status === "provisional" && (
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => handleVerifyCommittedDeadline(d.committed_record_id!)}
                                className="rounded-lg bg-emerald-700 px-3 py-1 font-semibold text-white hover:bg-emerald-800"
                              >
                                Verify Deadline Now
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={onOpenDeadlines}
                              className="font-semibold text-teal-700 hover:underline"
                            >
                              Inspect in Deadlines &amp; Rules →
                            </button>
                          </div>
                        ) : null}
                      </div>
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      )}
    </div>
  );
};
