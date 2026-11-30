import React, { useEffect, useState } from "react";
import {
  ArrowLeft,
  CalendarClock,
  CheckCircle2,
  FileText,
  History,
  Lock,
  Plus,
  ShieldCheck,
  Sparkles,
  UserCheck,
  Users,
} from "lucide-react";
import { api } from "../../api/client";
import { AppStatusBadge, ClassificationBadge, VerificationBadge } from "../../components/Badges";
import { Modal } from "../../components/Modal";
import { ManualDeadlineEditModal } from "../../components/ManualDeadlineEditModal";
import { DeadlineItem } from "../../types";

interface Props {
  applicationId: number;
  onBack: () => void;
  onOpenApplication: (appId: number) => void;
  onOpenDocument?: (docId: number) => void;
}

export const ApplicationDetailView: React.FC<Props> = ({
  applicationId,
  onBack,
  onOpenApplication,
  onOpenDocument,
}) => {
  const [detail, setDetail] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState<"overview" | "prosecution" | "parties" | "counsel" | "deadlines">("overview");
  const [showHistoricalParties, setShowHistoricalParties] = useState(true);
  const [showHistoricalCounsel, setShowHistoricalCounsel] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Directory options for modals
  const [people, setPeople] = useState<any[]>([]);
  const [entities, setEntities] = useState<any[]>([]);
  const [attorneys, setAttorneys] = useState<any[]>([]);

  // Modals state
  const [eventModal, setEventModal] = useState(false);
  const [transferModal, setTransferModal] = useState(false);
  const [counselModal, setCounselModal] = useState(false);
  const [rulePreviewModal, setRulePreviewModal] = useState(false);
  const [ruleCandidates, setRuleCandidates] = useState<any[]>([]);
  const [newDeadlineModal, setNewDeadlineModal] = useState(false);
  const [editingDeadline, setEditingDeadline] = useState<DeadlineItem | null>(null);

  // Forms
  const [evForm, setEvForm] = useState({
    event_type: "Office Action Mailed",
    event_date: new Date().toISOString().slice(0, 10),
    mail_date: new Date().toISOString().slice(0, 10),
    official_reference: "",
    summary: "",
  });

  const [transferForm, setTransferForm] = useState({
    effective_date: new Date().toISOString().slice(0, 10),
    transfer_type: "reassignment",
    legal_entity_id: "",
    ownership_share_pct: "100",
    recordation_ref: "",
    notes: "",
  });

  const [counselForm, setCounselForm] = useState({
    attorney_id: "",
    role: "lead_counsel",
    attorney_docket_number: "",
    is_primary: true,
    effective_from: new Date().toISOString().slice(0, 10),
    replace_current_for_role: true,
    notes: "",
  });

  const [dlForm, setDlForm] = useState({
    title: "",
    classification: "internal_reminder",
    due_date: new Date().toISOString().slice(0, 10),
    verification_status: "provisional",
    reminder_days_json: "90, 60, 30, 7",
    notes: "",
  });

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [d, p, e, a] = await Promise.all([
        api.getApplicationDetail(applicationId),
        api.getPeople(),
        api.getLegalEntities(),
        api.getAttorneys(),
      ]);
      setDetail(d);
      setPeople(p);
      setEntities(e);
      setAttorneys(a);
    } catch (err: any) {
      setError(err.message || "Failed to load application");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [applicationId]);

  if (loading) return <div className="p-8 text-sm text-slate-500">Loading application record...</div>;
  if (error || !detail) return <div className="p-8 text-sm text-rose-600">{error || "Not found"}</div>;

  const {
    application: app,
    family,
    parents,
    children,
    prosecution_events,
    inventors,
    applicants,
    ownerships,
    attorneys: appAttorneys,
    deadlines,
    linked_documents,
    financial_summary,
  } = detail;

  const visibleOwnerships = showHistoricalParties ? ownerships : ownerships.filter((o: any) => o.is_current);
  const visibleApplicants = showHistoricalParties ? applicants : applicants.filter((a: any) => a.is_current);
  const visibleAttorneys = showHistoricalCounsel ? appAttorneys : appAttorneys.filter((a: any) => a.is_current);

  const handleOpenRulePreview = async () => {
    const candidates = await api.previewRuleDeadlines(applicationId);
    setRuleCandidates(candidates);
    setRulePreviewModal(true);
  };

  const handleGenerateAllNewRules = async () => {
    const missingIds = ruleCandidates.filter((c) => !c.already_exists).map((c) => c.rule_id);
    if (missingIds.length === 0) {
      setRulePreviewModal(false);
      return;
    }
    await api.generateRuleDeadlines(applicationId, { rule_ids: missingIds, include_pct_targets: true });
    setRulePreviewModal(false);
    await load();
  };

  const handleVerifyDeadline = async (id: number) => {
    await api.verifyDeadline(id);
    await load();
  };

  const handleCompleteDeadline = async (id: number) => {
    await api.completeDeadline(id, "Marked completed by user from application view");
    await load();
  };

  return (
    <div className="space-y-5">
      {/* Top breadcrumb & summary */}
      <div className="flex flex-wrap items-start justify-between gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div>
          <button
            onClick={onBack}
            className="mb-2 inline-flex items-center gap-1 text-xs font-medium text-teal-700 hover:underline"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Family {family?.internal_ref}
          </button>
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="rounded-md bg-slate-900 px-2 py-0.5 text-xs font-bold text-white">
              {app.jurisdiction_code}
            </span>
            <h1 className="font-mono text-lg font-bold text-slate-900">
              {app.application_number || `Draft Application #${app.id}`}
            </h1>
            <AppStatusBadge status={app.status} />
            <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-medium uppercase text-slate-600">
              {app.application_type.replace(/_/g, " ")}
            </span>
          </div>
          <p className="mt-1 text-sm text-slate-600">{app.title || family?.title}</p>
        </div>

        <div className="grid grid-cols-2 gap-x-6 gap-y-1 text-xs sm:grid-cols-3">
          <div>
            <span className="text-slate-400">Filing Date:</span>{" "}
            <strong className="font-mono text-slate-800">{app.filing_date || "—"}</strong>
          </div>
          <div>
            <span className="text-slate-400">Priority Date:</span>{" "}
            <strong className="font-mono text-slate-800">{app.effective_priority_date || "—"}</strong>
          </div>
          <div>
            <span className="text-slate-400">Entity Size:</span>{" "}
            <strong className="capitalize text-slate-800">{app.entity_size}</strong>
          </div>
          <div>
            <span className="text-slate-400">Patent No.:</span>{" "}
            <strong className="font-mono text-slate-800">{app.patent_number || "—"}</strong>
          </div>
          <div>
            <span className="text-slate-400">Grant Date:</span>{" "}
            <strong className="font-mono text-slate-800">{app.grant_date || "—"}</strong>
          </div>
          <div>
            <span className="text-slate-400">PTA/PTE:</span>{" "}
            <strong className="text-slate-800">{app.pta_pte_days} days</strong>
          </div>
          {financial_summary && (
            <div className="col-span-2 mt-1 flex flex-wrap items-center gap-3 rounded-lg bg-slate-50 px-2.5 py-1 text-[11px] sm:col-span-3">
              <span className="text-slate-500">Spend (USD):</span>
              <span className="font-mono font-semibold text-slate-900">
                Invoiced ${Number(financial_summary.invoiced_usd || 0).toLocaleString("en-US", { minimumFractionDigits: 2 })}
              </span>
              <span className="font-mono text-emerald-700">
                Paid ${Number(financial_summary.paid_usd || 0).toLocaleString("en-US", { minimumFractionDigits: 2 })}
              </span>
              {Number(financial_summary.outstanding_usd || 0) > 0 && (
                <span className="font-mono font-semibold text-amber-700">
                  Outstanding ${Number(financial_summary.outstanding_usd).toLocaleString("en-US", { minimumFractionDigits: 2 })}
                </span>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Sub-navigation Tabs */}
      <div className="flex flex-wrap gap-1 border-b border-slate-200">
        {[
          { id: "overview", label: "Overview & Relationships" },
          { id: "prosecution", label: `Prosecution (${prosecution_events.length})` },
          { id: "parties", label: `Inventors, Applicants & Owners (${ownerships.length})` },
          { id: "counsel", label: `Attorneys & Firms (${appAttorneys.length})` },
          { id: "deadlines", label: `Deadlines (${deadlines.length})` },
        ].map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id as any)}
            className={`border-b-2 px-4 py-2 text-xs font-semibold transition-colors ${
              tab === t.id
                ? "border-teal-700 text-teal-800"
                : "border-transparent text-slate-500 hover:text-slate-800"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* TAB: OVERVIEW & RELATIONSHIPS */}
      {tab === "overview" && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="mb-3 text-sm font-semibold text-slate-900">Priority & Parent Filings ({parents.length})</h2>
            {parents.length === 0 ? (
              <p className="text-xs text-slate-400">Root filing — no parent priority claims.</p>
            ) : (
              <div className="space-y-2">
                {parents.map((p: any) => (
                  <button
                    key={p.relationship.id}
                    onClick={() => onOpenApplication(p.application.id)}
                    className="flex w-full items-center justify-between rounded-lg border border-slate-200 p-3 text-left text-xs hover:border-teal-300 hover:bg-teal-50/30"
                  >
                    <div>
                      <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-bold text-white">
                        {p.application.jurisdiction_code}
                      </span>{" "}
                      <span className="font-mono font-semibold text-slate-900">
                        {p.application.application_number || `App #${p.application.id}`}
                      </span>
                      <div className="mt-0.5 text-[11px] text-slate-500">
                        Link: {p.relationship.relationship_type.replace(/_/g, " ")} · Filed {p.application.filing_date || "—"}
                      </div>
                    </div>
                    <AppStatusBadge status={p.application.status} />
                  </button>
                ))}
              </div>
            )}

            <h2 className="mb-3 mt-6 text-sm font-semibold text-slate-900">Child Filings ({children.length})</h2>
            {children.length === 0 ? (
              <p className="text-xs text-slate-400">No downstream national phase, continuation, or divisional filings.</p>
            ) : (
              <div className="space-y-2">
                {children.map((c: any) => (
                  <button
                    key={c.relationship.id}
                    onClick={() => onOpenApplication(c.application.id)}
                    className="flex w-full items-center justify-between rounded-lg border border-slate-200 p-3 text-left text-xs hover:border-teal-300 hover:bg-teal-50/30"
                  >
                    <div>
                      <span className="rounded bg-teal-700 px-1.5 py-0.5 text-[10px] font-bold text-white">
                        {c.application.jurisdiction_code}
                      </span>{" "}
                      <span className="font-mono font-semibold text-slate-900">
                        {c.application.application_number || `App #${c.application.id}`}
                      </span>
                      <div className="mt-0.5 text-[11px] text-slate-500">
                        Link: {c.relationship.relationship_type.replace(/_/g, " ")} · Filed {c.application.filing_date || "—"}
                      </div>
                    </div>
                    <AppStatusBadge status={c.application.status} />
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">Linked Document Metadata ({linked_documents.length})</h2>
              <span className="text-[11px] text-slate-400">Indexed in SQLite · Files in Vault</span>
            </div>
            {linked_documents.length === 0 ? (
              <p className="text-xs text-slate-400">No documents linked yet. Upload or link PDFs in Documents &amp; Search.</p>
            ) : (
              <div className="space-y-2.5">
                {linked_documents.map((doc: any) => (
                  <div key={doc.id} className="rounded-lg border border-slate-200 p-3 text-xs">
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2 font-semibold text-slate-800">
                        <FileText className="h-4 w-4 text-teal-600" />
                        {onOpenDocument ? (
                          <button
                            onClick={() => onOpenDocument(doc.id)}
                            className="text-left text-teal-700 hover:underline"
                          >
                            {doc.title}
                          </button>
                        ) : (
                          <span>{doc.title}</span>
                        )}
                        {doc.version_number && (
                          <span className="rounded bg-teal-50 px-1.5 py-0.5 text-[10px] font-medium text-teal-700">
                            v{doc.version_number}
                          </span>
                        )}
                        {doc.ocr_applied && (
                          <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-medium text-indigo-700">
                            OCR
                          </span>
                        )}
                      </div>
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600">
                        {doc.document_type}
                      </span>
                    </div>
                    <div className="mt-1 font-mono text-[11px] text-slate-500">
                      Vault Path: {doc.vault_relative_path}
                    </div>
                    <div className="mt-1 flex items-center justify-between gap-2 font-mono text-[10px] text-slate-400">
                      <span>
                        SHA-256: {doc.sha256_hash.slice(0, 20)}... · {(doc.file_size_bytes / 1024).toFixed(1)} KB
                        {doc.page_count ? ` · ${doc.page_count}p` : ""}
                      </span>
                      {onOpenDocument && (
                        <button
                          onClick={() => onOpenDocument(doc.id)}
                          className="font-sans text-[11px] font-semibold text-teal-700 hover:underline"
                        >
                          Open PDF →
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB: PROSECUTION */}
      {tab === "prosecution" && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900">Prosecution History Timeline</h2>
            <button
              onClick={() => setEventModal(true)}
              className="inline-flex items-center gap-1 rounded-lg bg-teal-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-teal-800"
            >
              <Plus className="h-3.5 w-3.5" /> Add Event
            </button>
          </div>
          {prosecution_events.length === 0 ? (
            <p className="text-xs text-slate-400">No prosecution events logged yet.</p>
          ) : (
            <div className="space-y-3 border-l-2 border-teal-200 pl-4">
              {prosecution_events.map((ev: any) => (
                <div key={ev.id} className="relative rounded-lg border border-slate-200 bg-slate-50/50 p-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-teal-800">{ev.event_type}</span>
                    <div className="font-mono text-[11px] text-slate-500">
                      Event: {ev.event_date} {ev.mail_date ? `· Mail: ${ev.mail_date}` : ""}
                    </div>
                  </div>
                  <div className="mt-1 font-medium text-slate-800">{ev.summary}</div>
                  {ev.official_reference && (
                    <div className="mt-0.5 text-[11px] text-slate-500">Ref: {ev.official_reference}</div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* TAB: INVENTORS, APPLICANTS & OWNERSHIP HISTORY */}
      {tab === "parties" && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-5 py-3 shadow-sm">
            <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={showHistoricalParties}
                onChange={(e) => setShowHistoricalParties(e.target.checked)}
                className="rounded border-slate-300 text-teal-700"
              />
              <History className="h-3.5 w-3.5 text-slate-500" />
              Preserve & display historical applicant / ownership records
            </label>
            <button
              onClick={() => {
                if (entities.length > 0 && !transferForm.legal_entity_id) {
                  setTransferForm((f) => ({ ...f, legal_entity_id: String(entities[0].id) }));
                }
                setTransferModal(true);
              }}
              className="inline-flex items-center gap-1 rounded-lg bg-teal-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-teal-800"
            >
              <Plus className="h-3.5 w-3.5" /> Record Ownership Transfer
            </button>
          </div>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            {/* Ownership Chain of Title */}
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-900">
                <UserCheck className="h-4 w-4 text-teal-600" /> Patent Ownership History
              </h2>
              <div className="space-y-2.5">
                {visibleOwnerships.map((o: any) => (
                  <div
                    key={o.id}
                    className={`rounded-lg border p-3 text-xs ${
                      o.is_current ? "border-emerald-200 bg-emerald-50/40" : "border-slate-200 bg-slate-50 opacity-80"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-900">
                        {o.owner_name} ({o.ownership_share_pct}%)
                      </span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                          o.is_current ? "bg-emerald-100 text-emerald-800" : "bg-slate-200 text-slate-700"
                        }`}
                      >
                        {o.is_current ? "Current Owner" : "Historical"}
                      </span>
                    </div>
                    <div className="mt-1 text-[11px] text-slate-600">
                      Type: {o.transfer_type.replace(/_/g, " ")} · From {o.effective_from}
                      {o.effective_to ? ` to ${o.effective_to}` : " (present)"}
                    </div>
                    {o.recordation_ref && (
                      <div className="mt-0.5 font-mono text-[10px] text-slate-500">
                        Recordation: {o.recordation_ref}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>

            {/* Applicants & Inventors */}
            <div className="space-y-5">
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="mb-3 text-sm font-semibold text-slate-900">Applicants (Current & Historical)</h2>
                <div className="space-y-2">
                  {visibleApplicants.map((a: any) => (
                    <div key={a.id} className="flex items-center justify-between rounded-lg border border-slate-200 p-2.5 text-xs">
                      <div>
                        <div className="font-semibold text-slate-800">{a.entity_name}</div>
                        <div className="text-[11px] text-slate-500">
                          Scope: {a.jurisdiction_scope || "All"} · {a.effective_from || "—"}
                          {a.effective_to ? ` → ${a.effective_to}` : ""}
                        </div>
                      </div>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                          a.is_current ? "bg-teal-100 text-teal-800" : "bg-slate-200 text-slate-700"
                        }`}
                      >
                        {a.is_current ? "Current" : "Historical"}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <div className="mb-3 flex items-center justify-between">
                  <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                    <Users className="h-4 w-4 text-teal-600" /> Inventors ({inventors.length})
                  </h2>
                  {people.length > 0 && (
                    <button
                      onClick={async () => {
                        const firstMissing = people.find(
                          (p) => !inventors.some((inv: any) => inv.person_id === p.id)
                        );
                        if (firstMissing) {
                          await api.addInventor(applicationId, {
                            person_id: firstMissing.id,
                            inventor_order: inventors.length + 1,
                          });
                          await load();
                        }
                      }}
                      className="text-xs font-medium text-teal-700 hover:underline"
                    >
                      + Quick-link next inventor
                    </button>
                  )}
                </div>
                <div className="space-y-2">
                  {inventors.map((inv: any) => (
                    <div key={inv.id} className="flex items-center justify-between rounded-lg border border-slate-100 bg-slate-50 px-3 py-2 text-xs">
                      <span>
                        <strong className="text-slate-700">#{inv.inventor_order}</strong> {inv.full_name}
                      </span>
                      <span className="text-slate-500">{inv.affiliation}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* TAB: ATTORNEYS & FIRMS */}
      {tab === "counsel" && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={showHistoricalCounsel}
                onChange={(e) => setShowHistoricalCounsel(e.target.checked)}
                className="rounded border-slate-300 text-teal-700"
              />
              Show historical law firm / attorney assignments
            </label>
            <button
              onClick={() => {
                if (attorneys.length > 0 && !counselForm.attorney_id) {
                  setCounselForm((f) => ({ ...f, attorney_id: String(attorneys[0].id) }));
                }
                setCounselModal(true);
              }}
              className="inline-flex items-center gap-1 rounded-lg bg-teal-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-teal-800"
            >
              <Plus className="h-3.5 w-3.5" /> Assign / Switch Counsel
            </button>
          </div>
          <div className="space-y-2.5">
            {visibleAttorneys.map((att: any) => (
              <div
                key={att.id}
                className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3 text-xs ${
                  att.is_current ? "border-teal-200 bg-teal-50/30" : "border-slate-200 bg-slate-50 opacity-85"
                }`}
              >
                <div>
                  <div className="font-semibold text-slate-900">
                    {att.attorney_name} · <span className="text-teal-800">{att.law_firm_name}</span>
                  </div>
                  <div className="mt-0.5 text-[11px] text-slate-600">
                    Role: {att.role.replace(/_/g, " ")} · Docket: {att.attorney_docket_number || "—"} · Effective{" "}
                    {att.effective_from || "—"}
                    {att.effective_to ? ` → ${att.effective_to}` : " (present)"}
                  </div>
                  {att.notes && <div className="mt-0.5 text-[11px] text-slate-500">{att.notes}</div>}
                </div>
                <div className="flex items-center gap-2">
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-[10px] font-semibold ${
                      att.is_current ? "bg-teal-100 text-teal-800" : "bg-slate-200 text-slate-700"
                    }`}
                  >
                    {att.is_current ? (att.is_primary ? "Primary Counsel" : "Active Counsel") : "Historical"}
                  </span>
                  {att.is_current && (
                    <button
                      type="button"
                      onClick={async () => {
                        await api.endAttorneyAssignment(applicationId, att.id, {
                          notes: "Representation ended by user",
                        });
                        await load();
                      }}
                      className="rounded-md border border-slate-300 bg-white px-2 py-0.5 text-[10px] font-medium text-slate-700 hover:bg-slate-100"
                    >
                      End Representation
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* TAB: DEADLINES */}
      {tab === "deadlines" && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                <CalendarClock className="h-4 w-4 text-teal-600" /> Application Deadlines
              </h2>
              <p className="text-xs text-slate-500">
                Verified deadlines are database-locked against automatic overwrites. Provisional & AI items require manual verification.
              </p>
            </div>
            <div className="flex gap-2">
              <button
                onClick={handleOpenRulePreview}
                className="inline-flex items-center gap-1 rounded-lg border border-teal-700 bg-teal-50 px-3 py-1.5 text-xs font-semibold text-teal-800 hover:bg-teal-100"
              >
                <Sparkles className="h-3.5 w-3.5" /> Calculate from Rules DB
              </button>
              <button
                onClick={() => setNewDeadlineModal(true)}
                className="inline-flex items-center gap-1 rounded-lg bg-teal-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-teal-800"
              >
                <Plus className="h-3.5 w-3.5" /> Add Deadline / Reminder
              </button>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-[11px] uppercase tracking-wider text-slate-500">
                  <th className="py-2 pr-3">Due Date</th>
                  <th className="py-2 pr-3">Title</th>
                  <th className="py-2 pr-3">Classification</th>
                  <th className="py-2 pr-3">Verification</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {deadlines.map((dl: DeadlineItem) => (
                  <tr key={dl.id} className={dl.is_overdue ? "bg-rose-50/40 hover:bg-rose-50/70" : "hover:bg-slate-50"}>
                    <td className="whitespace-nowrap py-3 pr-3 font-mono font-semibold text-slate-900">
                      {dl.due_date}
                      {dl.is_overdue && (
                        <div className="text-[10px] font-bold text-rose-700">
                          OVERDUE ({Math.abs(dl.days_remaining || 0)}d)
                        </div>
                      )}
                      {dl.final_extended_date && (
                        <div className="text-[10px] font-normal text-slate-500">
                          Final ext: {dl.final_extended_date}
                        </div>
                      )}
                    </td>
                    <td className="py-3 pr-3">
                      <div className="font-medium text-slate-900">{dl.title}</div>
                      <div className="mt-1 flex flex-wrap items-center gap-1.5">
                        {dl.reminder_days && dl.reminder_days.length > 0 && (
                          <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                            Reminders: {dl.reminder_days.map((d) => `${d}d`).join(" · ")}
                          </span>
                        )}
                        {dl.rule_snapshot && (
                          <span className="rounded bg-teal-50 px-1.5 py-0.5 font-mono text-[10px] text-teal-800">
                            Rule: {dl.rule_snapshot.rule_code} (eff. {dl.rule_snapshot.effective_from}
                            {dl.rule_snapshot.is_historical ? " · Historical" : ""})
                          </span>
                        )}
                      </div>
                      {dl.notes && <div className="mt-0.5 text-[11px] text-slate-500">{dl.notes}</div>}
                    </td>
                    <td className="whitespace-nowrap py-3 pr-3">
                      <ClassificationBadge classification={dl.classification} />
                    </td>
                    <td className="whitespace-nowrap py-3 pr-3">
                      <VerificationBadge status={dl.verification_status} sourceType={dl.source_type} />
                    </td>
                    <td className="whitespace-nowrap py-3 pr-3 capitalize">
                      {dl.is_overdue ? (
                        <span className="rounded-full bg-rose-100 px-2 py-0.5 text-[10px] font-bold text-rose-800">
                          Overdue
                        </span>
                      ) : (
                        <span className="text-slate-700">{dl.status}</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap py-3 text-right">
                      <div className="inline-flex gap-1.5">
                        {dl.verification_status === "provisional" && (
                          <button
                            onClick={() => handleVerifyDeadline(dl.id)}
                            className="inline-flex items-center gap-1 rounded bg-emerald-600 px-2 py-1 text-[11px] font-semibold text-white hover:bg-emerald-700"
                          >
                            <ShieldCheck className="h-3 w-3" /> Verify
                          </button>
                        )}
                        {dl.status === "upcoming" && (
                          <button
                            onClick={() => handleCompleteDeadline(dl.id)}
                            className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                          >
                            <CheckCircle2 className="h-3 w-3" /> Complete
                          </button>
                        )}
                        <button
                          onClick={() => setEditingDeadline(dl)}
                          className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                        >
                          {dl.verification_status === "verified" && <Lock className="h-3 w-3 text-amber-600" />}
                          Edit
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* MODALS */}
      <Modal open={eventModal} onClose={() => setEventModal(false)} title="Log Prosecution Event">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            await api.createEvent(applicationId, evForm);
            setEventModal(false);
            await load();
          }}
          className="space-y-3"
        >
          <div>
            <label className="block text-xs font-medium text-slate-700">Event Type</label>
            <input
              type="text"
              value={evForm.event_type}
              onChange={(e) => setEvForm({ ...evForm, event_type: e.target.value })}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Event Date</label>
              <input
                type="date"
                value={evForm.event_date}
                onChange={(e) => setEvForm({ ...evForm, event_date: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Mail Date</label>
              <input
                type="date"
                value={evForm.mail_date}
                onChange={(e) => setEvForm({ ...evForm, mail_date: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Official Reference</label>
            <input
              type="text"
              value={evForm.official_reference}
              onChange={(e) => setEvForm({ ...evForm, official_reference: e.target.value })}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Summary</label>
            <input
              type="text"
              value={evForm.summary}
              onChange={(e) => setEvForm({ ...evForm, summary: e.target.value })}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setEventModal(false)} className="rounded-lg border px-3 py-1.5 text-xs">
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white">
              Save Event
            </button>
          </div>
        </form>
      </Modal>

      <Modal
        open={transferModal}
        onClose={() => setTransferModal(false)}
        title="Record Ownership Transfer"
        subtitle="Closes current owner record(s) and inserts new ownership record without overwriting history."
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            await api.transferOwnership(applicationId, {
              effective_date: transferForm.effective_date,
              transfer_type: transferForm.transfer_type,
              close_previous_current: true,
              notes: transferForm.notes,
              new_owners: [
                {
                  legal_entity_id: Number(transferForm.legal_entity_id),
                  ownership_share_pct: Number(transferForm.ownership_share_pct),
                  recordation_ref: transferForm.recordation_ref || null,
                },
              ],
            });
            setTransferModal(false);
            await load();
          }}
          className="space-y-3"
        >
          <div>
            <label className="block text-xs font-medium text-slate-700">New Owner (Legal Entity)</label>
            <select
              value={transferForm.legal_entity_id}
              onChange={(e) => setTransferForm({ ...transferForm, legal_entity_id: e.target.value })}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            >
              {entities.map((ent) => (
                <option key={ent.id} value={ent.id}>
                  {ent.name}
                </option>
              ))}
            </select>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Effective Date</label>
              <input
                type="date"
                value={transferForm.effective_date}
                onChange={(e) => setTransferForm({ ...transferForm, effective_date: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Share (%)</label>
              <input
                type="number"
                min="1"
                max="100"
                value={transferForm.ownership_share_pct}
                onChange={(e) => setTransferForm({ ...transferForm, ownership_share_pct: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Recordation Reference</label>
            <input
              type="text"
              value={transferForm.recordation_ref}
              onChange={(e) => setTransferForm({ ...transferForm, recordation_ref: e.target.value })}
              placeholder="e.g., Reel/Frame or Assignment Ref"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setTransferModal(false)} className="rounded-lg border px-3 py-1.5 text-xs">
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white">
              Record Transfer
            </button>
          </div>
        </form>
      </Modal>

      <Modal open={counselModal} onClose={() => setCounselModal(false)} title="Assign or Switch Patent Counsel">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            await api.assignAttorney(applicationId, {
              ...counselForm,
              attorney_id: Number(counselForm.attorney_id),
            });
            setCounselModal(false);
            await load();
          }}
          className="space-y-3"
        >
          <div>
            <label className="block text-xs font-medium text-slate-700">Attorney</label>
            <select
              value={counselForm.attorney_id}
              onChange={(e) => setCounselForm({ ...counselForm, attorney_id: e.target.value })}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            >
              {attorneys.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.full_name} ({a.law_firm_name})
                </option>
              ))}
            </select>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Role</label>
              <select
                value={counselForm.role}
                onChange={(e) => setCounselForm({ ...counselForm, role: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              >
                <option value="lead_counsel">Lead Counsel</option>
                <option value="foreign_associate">Foreign Associate</option>
                <option value="prosecution">Prosecution</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Docket No.</label>
              <input
                type="text"
                value={counselForm.attorney_docket_number}
                onChange={(e) => setCounselForm({ ...counselForm, attorney_docket_number: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
          </div>
          <label className="inline-flex items-center gap-2 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={counselForm.replace_current_for_role}
              onChange={(e) => setCounselForm({ ...counselForm, replace_current_for_role: e.target.checked })}
            />
            Archive previous active counsel for this role (preserves history)
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setCounselModal(false)} className="rounded-lg border px-3 py-1.5 text-xs">
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white">
              Save Counsel
            </button>
          </div>
        </form>
      </Modal>

      <Modal
        open={rulePreviewModal}
        onClose={() => setRulePreviewModal(false)}
        title="Calculate Provisional Deadlines from Jurisdiction Rules DB"
        subtitle="Computed purely from configurable database rules. Generated deadlines always start as Provisional."
      >
        <div className="space-y-3">
          {ruleCandidates.length === 0 ? (
            <p className="text-xs text-slate-500">No matching jurisdiction rules found for this application's triggers.</p>
          ) : (
            <div className="max-h-72 space-y-2 overflow-y-auto">
              {ruleCandidates.map((c, idx) => (
                <div key={idx} className="rounded-lg border border-slate-200 p-3 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">{c.suggested_title}</span>
                    <span className="font-mono font-bold text-teal-800">{c.due_date}</span>
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500">
                    Trigger: {c.trigger_event_type} ({c.trigger_date}) · Basis: {c.legal_basis}
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5">
                    {c.rule_verification_status === "verified" ? (
                      <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-700 ring-1 ring-emerald-200">
                        Verified Legal Rule
                      </span>
                    ) : (
                      <span className="rounded border border-dashed border-amber-400 bg-amber-50 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                        Unverified / Sample Test Rule
                      </span>
                    )}
                    {c.already_exists ? (
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">Already exists</span>
                    ) : (
                      <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                        Will generate as Provisional
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <button onClick={() => setRulePreviewModal(false)} className="rounded-lg border px-3 py-1.5 text-xs">
              Close
            </button>
            <button
              onClick={handleGenerateAllNewRules}
              disabled={ruleCandidates.filter((c) => !c.already_exists).length === 0}
              className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white disabled:opacity-40"
            >
              Generate New Provisional Deadlines
            </button>
          </div>
        </div>
      </Modal>

      <Modal open={newDeadlineModal} onClose={() => setNewDeadlineModal(false)} title="Add Deadline or Internal Reminder">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            await api.createDeadline({ ...dlForm, application_id: applicationId, source_type: "manual" });
            setNewDeadlineModal(false);
            await load();
          }}
          className="space-y-3"
        >
          <div>
            <label className="block text-xs font-medium text-slate-700">Title</label>
            <input
              type="text"
              value={dlForm.title}
              onChange={(e) => setDlForm({ ...dlForm, title: e.target.value })}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Classification</label>
              <select
                value={dlForm.classification}
                onChange={(e) => setDlForm({ ...dlForm, classification: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              >
                <option value="internal_reminder">Internal Reminder</option>
                <option value="statutory_non_extendable">Statutory · Non-Extendable</option>
                <option value="statutory_extendable">Statutory · Extendable</option>
                <option value="annuity">Annuity / Renewal</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Due Date</label>
              <input
                type="date"
                value={dlForm.due_date}
                onChange={(e) => setDlForm({ ...dlForm, due_date: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">
              Reminder Lead Days Before Due Date (e.g. 90, 60, 30, 7)
            </label>
            <input
              type="text"
              value={dlForm.reminder_days_json}
              onChange={(e) => setDlForm({ ...dlForm, reminder_days_json: e.target.value })}
              placeholder="90, 60, 30, 7"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 font-mono text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Initial Verification</label>
            <select
              value={dlForm.verification_status}
              onChange={(e) => setDlForm({ ...dlForm, verification_status: e.target.value })}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            >
              <option value="provisional">Provisional (needs review)</option>
              <option value="verified">Verified (manually confirmed)</option>
            </select>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setNewDeadlineModal(false)} className="rounded-lg border px-3 py-1.5 text-xs">
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white">
              Create Deadline
            </button>
          </div>
        </form>
      </Modal>

      <ManualDeadlineEditModal
        deadline={editingDeadline}
        onClose={() => setEditingDeadline(null)}
        onSaved={load}
      />
    </div>
  );
};
