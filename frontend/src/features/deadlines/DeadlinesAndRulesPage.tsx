import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  CalendarCheck,
  CalendarClock,
  CheckCircle2,
  ExternalLink,
  GitBranch,
  History,
  Lock,
  Pencil,
  Plus,
  ShieldCheck,
  Trash2,
  XCircle,
} from "lucide-react";
import { api } from "../../api/client";
import { ClassificationBadge, VerificationBadge } from "../../components/Badges";
import { Modal } from "../../components/Modal";
import { ManualDeadlineEditModal } from "../../components/ManualDeadlineEditModal";
import { DeadlineItem, DeadlineRule } from "../../types";

interface Props {
  onOpenApplication: (appId: number) => void;
}

export const DeadlinesAndRulesPage: React.FC<Props> = ({ onOpenApplication }) => {
  const [subTab, setSubTab] = useState<"deadlines" | "rules">("deadlines");
  const [deadlines, setDeadlines] = useState<DeadlineItem[]>([]);
  const [rules, setRules] = useState<DeadlineRule[]>([]);
  const [jurisdictions, setJurisdictions] = useState<any[]>([]);
  const [applications, setApplications] = useState<any[]>([]);

  // Filters
  const [jurFilter, setJurFilter] = useState("");
  const [verFilter, setVerFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [stateFilter, setStateFilter] = useState("");
  const [classFilter, setClassFilter] = useState("");
  const [includeHistorical, setIncludeHistorical] = useState(true);
  const [ruleVerFilter, setRuleVerFilter] = useState<"" | "verified" | "unverified">("");

  const [editingDeadline, setEditingDeadline] = useState<DeadlineItem | null>(null);
  const [lifecycleTarget, setLifecycleTarget] = useState<{ deadline: DeadlineItem; mode: "cancel" | "delete" } | null>(null);
  const [lifecycleReason, setLifecycleReason] = useState("");
  const [lifecycleError, setLifecycleError] = useState<string | null>(null);
  const [newDeadlineModal, setNewDeadlineModal] = useState(false);
  const [newRuleModal, setNewRuleModal] = useState(false);
  const [editRuleTarget, setEditRuleTarget] = useState<DeadlineRule | null>(null);
  const [ruleError, setRuleError] = useState<string | null>(null);
  const [supersedeTarget, setSupersedeTarget] = useState<DeadlineRule | null>(null);
  const [verifyTarget, setVerifyTarget] = useState<DeadlineRule | null>(null);
  const [verifyError, setVerifyError] = useState<string | null>(null);
  const [verifyForm, setVerifyForm] = useState({
    legal_basis: "",
    official_source: "",
    official_source_url: "",
    verification_notes: "",
  });

  const [newDlForm, setNewDlForm] = useState({
    application_id: "",
    title: "",
    classification: "internal_reminder",
    due_date: new Date().toISOString().slice(0, 10),
    verification_status: "provisional",
    reminder_days_json: "90, 60, 30, 7",
    notes: "",
  });

  const [editRuleForm, setEditRuleForm] = useState({
    name: "",
    period_value: 3,
    period_unit: "months",
    legal_basis: "",
    official_source: "",
    official_source_url: "",
    verification_notes: "",
  });

  const [ruleForm, setRuleForm] = useState({
    rule_code: "",
    jurisdiction_code: "USPTO",
    name: "",
    deadline_type: "statutory_response",
    classification: "statutory_non_extendable",
    trigger_event_type: "Filing",
    period_value: 3,
    period_unit: "months",
    legal_basis: "",
    official_source: "",
    effective_from: new Date().toISOString().slice(0, 10),
    verification_status: "draft",
  });

  const [superForm, setSuperForm] = useState({
    new_effective_from: new Date().toISOString().slice(0, 10),
    period_value: 4,
    period_unit: "years",
    legal_basis: "",
    official_source: "",
    verification_status: "draft",
  });

  const load = async () => {
    const params: Record<string, string> = {};
    if (jurFilter) params.jurisdiction_code = jurFilter;
    if (verFilter) params.verification_status = verFilter;
    if (classFilter) params.classification = classFilter;
    if (categoryFilter) params.category = categoryFilter;
    if (stateFilter) params.state = stateFilter;

    const [dls, rls, jurs, apps] = await Promise.all([
      api.getDeadlines(params),
      api.getDeadlineRules({
        jurisdiction_code: jurFilter || undefined,
        include_historical: includeHistorical,
      }),
      api.getJurisdictions(),
      api.getApplications(),
    ]);
    setDeadlines(dls);
    setRules(rls);
    setJurisdictions(jurs);
    setApplications(apps);
    if (apps.length > 0 && !newDlForm.application_id) {
      setNewDlForm((prev) => ({ ...prev, application_id: String(apps[0].id) }));
    }
  };

  useEffect(() => {
    load();
  }, [jurFilter, verFilter, classFilter, categoryFilter, stateFilter, includeHistorical]);

  const overdueCount = deadlines.filter((d) => d.is_overdue).length;
  const upcomingCount = deadlines.filter((d) => d.status === "upcoming" && !d.is_overdue).length;
  const completedCount = deadlines.filter((d) => d.status === "completed").length;
  const provisionalCount = deadlines.filter((d) => d.verification_status === "provisional").length;
  const verifiedCount = deadlines.filter((d) => d.verification_status === "verified").length;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Deadlines & Configurable Legal Rules</h1>
          <p className="text-sm text-slate-500">
            Database-driven jurisdiction rules with historical versioning, legal sources, and verified-deadline locks.
          </p>
        </div>
        <div className="flex rounded-lg border border-slate-200 bg-white p-1">
          <button
            onClick={() => setSubTab("deadlines")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold ${
              subTab === "deadlines" ? "bg-teal-700 text-white" : "text-slate-600 hover:bg-slate-50"
            }`}
          >
            <CalendarClock className="h-3.5 w-3.5" /> Portfolio Deadlines ({deadlines.length})
          </button>
          <button
            onClick={() => setSubTab("rules")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold ${
              subTab === "rules" ? "bg-teal-700 text-white" : "text-slate-600 hover:bg-slate-50"
            }`}
          >
            <BookOpen className="h-3.5 w-3.5" /> Jurisdiction Rules DB ({rules.length})
          </button>
        </div>
      </div>

      {/* Filters bar */}
      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm">
        <select
          value={jurFilter}
          onChange={(e) => setJurFilter(e.target.value)}
          className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
        >
          <option value="">All 8 Jurisdictions</option>
          {jurisdictions.map((j) => (
            <option key={j.code} value={j.code}>
              {j.code} — {j.name}
            </option>
          ))}
        </select>

        {subTab === "deadlines" ? (
          <div className="flex flex-1 flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <select
                value={categoryFilter}
                onChange={(e) => setCategoryFilter(e.target.value)}
                className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
              >
                <option value="">All Categories (Statutory &amp; Reminders)</option>
                <option value="statutory">Statutory / Annuity Only</option>
                <option value="internal_reminder">Internal Reminders Only</option>
              </select>
              <select
                value={stateFilter}
                onChange={(e) => setStateFilter(e.target.value)}
                className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
              >
                <option value="">All Lifecycle States</option>
                <option value="overdue">Overdue Only</option>
                <option value="upcoming">Upcoming Only</option>
                <option value="completed">Completed Only</option>
              </select>
              <select
                value={verFilter}
                onChange={(e) => setVerFilter(e.target.value)}
                className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
              >
                <option value="">All Verification States</option>
                <option value="verified">Verified Only</option>
                <option value="provisional">Provisional (Pending Review)</option>
              </select>
              <select
                value={classFilter}
                onChange={(e) => setClassFilter(e.target.value)}
                className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
              >
                <option value="">All Subtypes</option>
                <option value="statutory_non_extendable">Statutory · Non-Extendable</option>
                <option value="statutory_extendable">Statutory · Extendable</option>
                <option value="annuity">Annuity</option>
                <option value="internal_reminder">Internal Reminders Only</option>
              </select>
            </div>
            <button
              onClick={() => setNewDeadlineModal(true)}
              className="inline-flex items-center gap-1 rounded-lg bg-teal-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-teal-800"
            >
              <Plus className="h-3.5 w-3.5" /> Add Deadline / Reminder
            </button>
          </div>
        ) : (
          <div className="flex flex-1 flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-3">
              <select
                value={ruleVerFilter}
                onChange={(e) => setRuleVerFilter(e.target.value as any)}
                className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
              >
                <option value="">All Rule Verification States</option>
                <option value="verified">Verified Legal Rules Only</option>
                <option value="unverified">Unverified / Sample Test Rules Only</option>
              </select>
              <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-slate-700">
                <input
                  type="checkbox"
                  checked={includeHistorical}
                  onChange={(e) => setIncludeHistorical(e.target.checked)}
                />
                <History className="h-3.5 w-3.5 text-slate-500" /> Show historical superseded rules
              </label>
            </div>
            <button
              onClick={() => setNewRuleModal(true)}
              className="inline-flex items-center gap-1 rounded-lg bg-teal-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-teal-800"
            >
              <Plus className="h-3.5 w-3.5" /> Add Jurisdiction Rule
            </button>
          </div>
        )}
      </div>

      {/* DEADLINES TABLE */}
      {subTab === "deadlines" && (
        <div className="space-y-4">
          {/* Status KPI Strip */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            <div className="rounded-xl border border-rose-200 bg-rose-50/60 px-3.5 py-2.5 text-xs">
              <div className="font-medium text-rose-800">Overdue</div>
              <div className="mt-0.5 text-lg font-bold text-rose-900">{overdueCount}</div>
            </div>
            <div className="rounded-xl border border-sky-200 bg-sky-50/50 px-3.5 py-2.5 text-xs">
              <div className="font-medium text-sky-800">Upcoming</div>
              <div className="mt-0.5 text-lg font-bold text-sky-900">{upcomingCount}</div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-xs">
              <div className="font-medium text-slate-500">Completed</div>
              <div className="mt-0.5 text-lg font-bold text-slate-800">{completedCount}</div>
            </div>
            <div className="rounded-xl border border-amber-200 bg-amber-50/50 px-3.5 py-2.5 text-xs">
              <div className="font-medium text-amber-800">Provisional</div>
              <div className="mt-0.5 text-lg font-bold text-amber-900">{provisionalCount}</div>
            </div>
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 px-3.5 py-2.5 text-xs">
              <div className="font-medium text-emerald-800">Verified (Locked)</div>
              <div className="mt-0.5 text-lg font-bold text-emerald-900">{verifiedCount}</div>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-[11px] uppercase tracking-wider text-slate-500">
                  <th className="py-2 pr-3">Due Date</th>
                  <th className="py-2 pr-3">Matter</th>
                  <th className="py-2 pr-3">Deadline &amp; Rule / Reminders</th>
                  <th className="py-2 pr-3">Classification</th>
                  <th className="py-2 pr-3">Verification</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {deadlines.map((dl) => (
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
                          Max ext: {dl.final_extended_date}
                        </div>
                      )}
                    </td>
                    <td className="whitespace-nowrap py-3 pr-3">
                      <button
                        onClick={() => onOpenApplication(dl.application_id)}
                        className="text-left hover:underline"
                      >
                        <span className="font-semibold text-teal-800">{dl.family_internal_ref}</span>{" "}
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-bold text-slate-700">
                          {dl.jurisdiction_code}
                        </span>
                        <div className="font-mono text-[11px] text-slate-500">{dl.application_number}</div>
                      </button>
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
                        {dl.gcal_sync_status && dl.gcal_sync_status !== "not_selected" && (
                          <span
                            className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-mono text-[10px] ${
                              dl.gcal_sync_status === "synced"
                                ? "bg-emerald-50 text-emerald-700"
                                : dl.gcal_sync_status === "blocked_privacy_check" || dl.gcal_sync_status === "error"
                                ? "bg-rose-50 text-rose-800"
                                : dl.gcal_sync_status === "blocked_provisional"
                                ? "bg-amber-50 text-amber-800"
                                : "bg-sky-50 text-sky-800"
                            }`}
                          >
                            <CalendarCheck className="h-2.5 w-2.5" />
                            Cal: {dl.gcal_sync_status.replace(/_/g, " ")}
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
                            onClick={async () => {
                              await api.verifyDeadline(dl.id);
                              await load();
                            }}
                            className="inline-flex items-center gap-1 rounded bg-emerald-600 px-2 py-1 text-[11px] font-semibold text-white hover:bg-emerald-700"
                          >
                            <ShieldCheck className="h-3 w-3" /> Verify
                          </button>
                        )}
                        {dl.status === "upcoming" && (
                          <button
                            onClick={async () => {
                              await api.completeDeadline(dl.id, "Completed from Deadlines view");
                              await load();
                            }}
                            className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2 py-1 text-[11px] text-slate-700 hover:bg-slate-50"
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
                        {dl.status === "upcoming" && (
                          <button
                            onClick={() => {
                              setLifecycleError(null);
                              setLifecycleReason("");
                              setLifecycleTarget({ deadline: dl, mode: "cancel" });
                            }}
                            className="inline-flex items-center gap-1 rounded border border-amber-300 bg-amber-50 px-2 py-1 text-[11px] font-medium text-amber-800 hover:bg-amber-100"
                          >
                            <XCircle className="h-3 w-3" /> Cancel
                          </button>
                        )}
                        <button
                          onClick={() => {
                            setLifecycleError(null);
                            setLifecycleReason("");
                            setLifecycleTarget({ deadline: dl, mode: "delete" });
                          }}
                          className="inline-flex items-center gap-1 rounded border border-rose-300 bg-rose-50 px-2 py-1 text-[11px] font-medium text-rose-800 hover:bg-rose-100"
                        >
                          <Trash2 className="h-3 w-3" /> Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          </div>
        </div>
      )}

      {/* JURISDICTION RULES DATABASE */}
      {subTab === "rules" && (
        <div className="space-y-3">
          {rules.some((r) => r.verification_status !== "verified") && (
            <div className="flex items-start gap-2.5 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-950">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
              <div>
                <strong>Unverified / Sample Test Rules Present:</strong> Rules marked{" "}
                <span className="font-semibold">Unverified · Sample / Draft</span> are test data or pending legal review and must not be relied upon for statutory filings without confirmation. A traceable legal basis, official source name, and official URL (<code>https://...</code>) are required to mark any rule as Verified.
              </div>
            </div>
          )}

          {rules
            .filter((r) => {
              if (ruleVerFilter === "verified") return r.verification_status === "verified";
              if (ruleVerFilter === "unverified") return r.verification_status !== "verified";
              return true;
            })
            .map((r) => {
            const isHistorical = r.effective_to !== null;
            return (
              <div
                key={r.id}
                className={`rounded-xl border p-4 shadow-sm ${
                  isHistorical ? "border-slate-200 bg-slate-50/80" : "border-slate-200 bg-white"
                }`}
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded bg-slate-900 px-2 py-0.5 text-[11px] font-bold text-white">
                        {r.jurisdiction_code}
                      </span>
                      <span className="font-mono text-xs font-semibold text-teal-800">{r.rule_code}</span>
                      <h3 className="text-sm font-semibold text-slate-900">{r.name}</h3>
                      {isHistorical && (
                        <span className="rounded-full bg-stone-200 px-2 py-0.5 text-[10px] font-semibold text-stone-700">
                          Historical (Superseded)
                        </span>
                      )}
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-3 text-xs text-slate-600">
                      <span>
                        Trigger: <strong>{r.trigger_event_type}</strong>
                      </span>
                      <span>·</span>
                      <span>
                        Period:{" "}
                        <strong className="text-slate-900">
                          {r.period_value} {r.period_unit}
                        </strong>
                        {r.extension_period_value
                          ? ` (+ ${r.extension_period_value} ${r.extension_period_unit} ext.)`
                          : ""}
                      </span>
                      <span>·</span>
                      <span>
                        Effective:{" "}
                        <strong className="font-mono">
                          {r.effective_from} → {r.effective_to || "Present"}
                        </strong>
                      </span>
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                      <span>
                        <strong>Legal Basis:</strong> {r.legal_basis} · <strong>Official Source:</strong>{" "}
                        {r.official_source}
                      </span>
                      {r.official_source_url && (
                        <a
                          href={r.official_source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-0.5 font-medium text-teal-700 hover:underline"
                        >
                          Source Link <ExternalLink className="h-3 w-3" />
                        </a>
                      )}
                    </div>
                    {r.verification_notes && (
                      <div className="mt-1 text-[11px] font-medium text-amber-800">
                        {r.verification_notes}
                      </div>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <ClassificationBadge classification={r.classification} />
                    {r.verification_status === "verified" ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700 ring-1 ring-emerald-200">
                        <ShieldCheck className="h-3 w-3" /> Verified Legal Rule
                      </span>
                    ) : (
                      <button
                        onClick={() => {
                          setVerifyError(null);
                          setVerifyTarget(r);
                          setVerifyForm({
                            legal_basis: r.legal_basis,
                            official_source: r.official_source,
                            official_source_url: r.official_source_url || "",
                            verification_notes: r.verification_notes || "",
                          });
                        }}
                        className="inline-flex items-center gap-1 rounded-full border border-dashed border-amber-400 bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-800 hover:bg-amber-100"
                      >
                        <AlertTriangle className="h-3 w-3" /> Unverified · Sample / Draft — Verify
                      </button>
                    )}

                    {!isHistorical && r.verification_status !== "verified" && (
                      <button
                        onClick={() => {
                          setRuleError(null);
                          setEditRuleTarget(r);
                          setEditRuleForm({
                            name: r.name,
                            period_value: r.period_value,
                            period_unit: r.period_unit,
                            legal_basis: r.legal_basis,
                            official_source: r.official_source,
                            official_source_url: r.official_source_url || "",
                            verification_notes: r.verification_notes || "",
                          });
                        }}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                      >
                        <Pencil className="h-3 w-3" /> Edit Draft
                      </button>
                    )}

                    {!isHistorical && (
                      <button
                        onClick={() => {
                          setSupersedeTarget(r);
                          setSuperForm({
                            new_effective_from: new Date().toISOString().slice(0, 10),
                            period_value: r.period_value,
                            period_unit: r.period_unit,
                            legal_basis: r.legal_basis,
                            official_source: r.official_source,
                            verification_status: "draft",
                          });
                        }}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                      >
                        <GitBranch className="h-3 w-3" /> Supersede
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* ADD RULE MODAL */}
      <Modal open={newRuleModal} onClose={() => setNewRuleModal(false)} title="Add Configurable Jurisdiction Rule">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            await api.createDeadlineRule({
              ...ruleForm,
              period_value: Number(ruleForm.period_value),
            });
            setNewRuleModal(false);
            await load();
          }}
          className="space-y-3"
        >
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Jurisdiction</label>
              <select
                value={ruleForm.jurisdiction_code}
                onChange={(e) => setRuleForm({ ...ruleForm, jurisdiction_code: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              >
                {jurisdictions.map((j) => (
                  <option key={j.code} value={j.code}>
                    {j.code}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Rule Code</label>
              <input
                type="text"
                value={ruleForm.rule_code}
                onChange={(e) => setRuleForm({ ...ruleForm, rule_code: e.target.value })}
                placeholder="e.g., EPO_DIV_CHECK"
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Rule Name</label>
            <input
              type="text"
              value={ruleForm.name}
              onChange={(e) => setRuleForm({ ...ruleForm, name: e.target.value })}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Trigger Event</label>
              <input
                type="text"
                value={ruleForm.trigger_event_type}
                onChange={(e) => setRuleForm({ ...ruleForm, trigger_event_type: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Period Value</label>
              <input
                type="number"
                min="0"
                value={ruleForm.period_value}
                onChange={(e) => setRuleForm({ ...ruleForm, period_value: Number(e.target.value) })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Unit</label>
              <select
                value={ruleForm.period_unit}
                onChange={(e) => setRuleForm({ ...ruleForm, period_unit: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              >
                <option value="days">days</option>
                <option value="months">months</option>
                <option value="years">years</option>
              </select>
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Legal Basis</label>
            <input
              type="text"
              value={ruleForm.legal_basis}
              onChange={(e) => setRuleForm({ ...ruleForm, legal_basis: e.target.value })}
              placeholder="Statute / Rule citation"
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Official Source</label>
              <input
                type="text"
                value={ruleForm.official_source}
                onChange={(e) => setRuleForm({ ...ruleForm, official_source: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Effective From</label>
              <input
                type="date"
                value={ruleForm.effective_from}
                onChange={(e) => setRuleForm({ ...ruleForm, effective_from: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setNewRuleModal(false)} className="rounded-lg border px-3 py-1.5 text-xs">
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white">
              Save Rule
            </button>
          </div>
        </form>
      </Modal>

      {/* SUPERSEDE RULE MODAL */}
      <Modal
        open={!!supersedeTarget}
        onClose={() => setSupersedeTarget(null)}
        title={`Supersede Rule: ${supersedeTarget?.rule_code || ""}`}
        subtitle="Creates a new versioned rule without erasing historical records or altering existing verified deadlines."
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!supersedeTarget) return;
            await api.supersedeDeadlineRule(supersedeTarget.id, {
              ...superForm,
              period_value: Number(superForm.period_value),
            });
            setSupersedeTarget(null);
            await load();
          }}
          className="space-y-3"
        >
          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">New Effective Date</label>
              <input
                type="date"
                value={superForm.new_effective_from}
                onChange={(e) => setSuperForm({ ...superForm, new_effective_from: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">New Period</label>
              <input
                type="number"
                min="0"
                value={superForm.period_value}
                onChange={(e) => setSuperForm({ ...superForm, period_value: Number(e.target.value) })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Unit</label>
              <select
                value={superForm.period_unit}
                onChange={(e) => setSuperForm({ ...superForm, period_unit: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              >
                <option value="days">days</option>
                <option value="months">months</option>
                <option value="years">years</option>
              </select>
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Updated Legal Basis</label>
            <input
              type="text"
              value={superForm.legal_basis}
              onChange={(e) => setSuperForm({ ...superForm, legal_basis: e.target.value })}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Official Source</label>
            <input
              type="text"
              value={superForm.official_source}
              onChange={(e) => setSuperForm({ ...superForm, official_source: e.target.value })}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setSupersedeTarget(null)} className="rounded-lg border px-3 py-1.5 text-xs">
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white">
              Create New Rule Version
            </button>
          </div>
        </form>
      </Modal>

      <ManualDeadlineEditModal
        deadline={editingDeadline}
        onClose={() => setEditingDeadline(null)}
        onSaved={load}
      />

      {/* CANCEL OR DELETE DEADLINE MODAL */}
      <Modal
        open={!!lifecycleTarget}
        onClose={() => setLifecycleTarget(null)}
        title={
          lifecycleTarget?.mode === "delete"
            ? `Delete Deadline: ${lifecycleTarget.deadline.title}`
            : `Cancel / Waive Deadline: ${lifecycleTarget?.deadline.title || ""}`
        }
        subtitle="Verified deadlines require an explicit audit reason (>= 4 characters). Any linked Google Calendar event is queued for removal on next sync."
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!lifecycleTarget) return;
            setLifecycleError(null);
            try {
              if (lifecycleTarget.mode === "cancel") {
                await api.cancelDeadline(lifecycleTarget.deadline.id, lifecycleReason);
              } else {
                await api.deleteDeadline(lifecycleTarget.deadline.id, lifecycleReason);
              }
              setLifecycleTarget(null);
              await load();
            } catch (err: any) {
              setLifecycleError(err.message || "Operation failed");
            }
          }}
          className="space-y-3"
        >
          {lifecycleError && (
            <div className="flex items-center gap-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700 ring-1 ring-rose-200">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{lifecycleError}</span>
            </div>
          )}
          <div>
            <label className="block text-xs font-medium text-slate-700">
              Audit Reason (required, minimum 4 characters) *
            </label>
            <input
              type="text"
              value={lifecycleReason}
              onChange={(e) => setLifecycleReason(e.target.value)}
              minLength={4}
              required
              placeholder={
                lifecycleTarget?.mode === "cancel"
                  ? "e.g., Application abandoned / office action superseded"
                  : "e.g., Duplicate sample deadline removed after attorney confirmation"
              }
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setLifecycleTarget(null)} className="rounded-lg border px-3 py-1.5 text-xs">
              Keep Deadline
            </button>
            <button
              type="submit"
              className={`rounded-lg px-4 py-1.5 text-xs font-semibold text-white ${
                lifecycleTarget?.mode === "delete" ? "bg-rose-700 hover:bg-rose-800" : "bg-amber-700 hover:bg-amber-800"
              }`}
            >
              {lifecycleTarget?.mode === "delete" ? "Confirm Delete & Queue Calendar Cleanup" : "Confirm Cancel / Waive"}
            </button>
          </div>
        </form>
      </Modal>

      {/* ADD DEADLINE OR INTERNAL REMINDER MODAL */}
      <Modal
        open={newDeadlineModal}
        onClose={() => setNewDeadlineModal(false)}
        title="Add Statutory Deadline or Internal Reminder"
        subtitle="Configure lead-time reminders (such as 90, 60, 30, 7 days) and verification status."
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            await api.createDeadline({
              ...newDlForm,
              application_id: Number(newDlForm.application_id),
              source_type: "manual",
            });
            setNewDeadlineModal(false);
            setNewDlForm({
              ...newDlForm,
              title: "",
              notes: "",
            });
            await load();
          }}
          className="space-y-3"
        >
          <div>
            <label className="block text-xs font-medium text-slate-700">Patent Application</label>
            <select
              value={newDlForm.application_id}
              onChange={(e) => setNewDlForm({ ...newDlForm, application_id: e.target.value })}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            >
              {applications.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.family_internal_ref} · [{a.jurisdiction_code}] {a.application_number || `#${a.id}`}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Title</label>
            <input
              type="text"
              value={newDlForm.title}
              onChange={(e) => setNewDlForm({ ...newDlForm, title: e.target.value })}
              required
              placeholder="e.g., [EPO] Oral Proceedings Preparation Reminder"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Category / Classification</label>
              <select
                value={newDlForm.classification}
                onChange={(e) => setNewDlForm({ ...newDlForm, classification: e.target.value })}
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
                value={newDlForm.due_date}
                onChange={(e) => setNewDlForm({ ...newDlForm, due_date: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Reminder Lead Days</label>
              <input
                type="text"
                value={newDlForm.reminder_days_json}
                onChange={(e) => setNewDlForm({ ...newDlForm, reminder_days_json: e.target.value })}
                placeholder="90, 60, 30, 7"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 font-mono text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Initial Verification</label>
              <select
                value={newDlForm.verification_status}
                onChange={(e) => setNewDlForm({ ...newDlForm, verification_status: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              >
                <option value="provisional">Provisional (Pending Review)</option>
                <option value="verified">Verified (Locked)</option>
              </select>
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Notes</label>
            <textarea
              rows={2}
              value={newDlForm.notes}
              onChange={(e) => setNewDlForm({ ...newDlForm, notes: e.target.value })}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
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

      {/* EDIT DRAFT RULE MODAL */}
      <Modal
        open={!!editRuleTarget}
        onClose={() => setEditRuleTarget(null)}
        title={`Edit Draft Rule: ${editRuleTarget?.rule_code || ""}`}
        subtitle="Draft/unverified rules can be updated before legal verification. Verified rules must use Supersede."
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!editRuleTarget) return;
            setRuleError(null);
            try {
              await api.updateDeadlineRule(editRuleTarget.id, {
                ...editRuleForm,
                period_value: Number(editRuleForm.period_value),
              });
              setEditRuleTarget(null);
              await load();
            } catch (err: any) {
              setRuleError(err.message || "Update failed");
            }
          }}
          className="space-y-3"
        >
          {ruleError && (
            <div className="flex items-center gap-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700 ring-1 ring-rose-200">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{ruleError}</span>
            </div>
          )}
          <div>
            <label className="block text-xs font-medium text-slate-700">Rule Name</label>
            <input
              type="text"
              value={editRuleForm.name}
              onChange={(e) => setEditRuleForm({ ...editRuleForm, name: e.target.value })}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">Period Value</label>
              <input
                type="number"
                min="0"
                value={editRuleForm.period_value}
                onChange={(e) => setEditRuleForm({ ...editRuleForm, period_value: Number(e.target.value) })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Period Unit</label>
              <select
                value={editRuleForm.period_unit}
                onChange={(e) => setEditRuleForm({ ...editRuleForm, period_unit: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              >
                <option value="days">days</option>
                <option value="months">months</option>
                <option value="years">years</option>
              </select>
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Legal Basis</label>
            <input
              type="text"
              value={editRuleForm.legal_basis}
              onChange={(e) => setEditRuleForm({ ...editRuleForm, legal_basis: e.target.value })}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Official Source</label>
            <input
              type="text"
              value={editRuleForm.official_source}
              onChange={(e) => setEditRuleForm({ ...editRuleForm, official_source: e.target.value })}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Official Source URL</label>
            <input
              type="url"
              value={editRuleForm.official_source_url}
              onChange={(e) => setEditRuleForm({ ...editRuleForm, official_source_url: e.target.value })}
              placeholder="https://..."
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 font-mono text-xs"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setEditRuleTarget(null)} className="rounded-lg border px-3 py-1.5 text-xs">
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white">
              Save Rule Changes
            </button>
          </div>
        </form>
      </Modal>

      {/* VERIFY RULE MODAL (TRACEABLE LEGAL SOURCE REQUIRED) */}
      <Modal
        open={!!verifyTarget}
        onClose={() => setVerifyTarget(null)}
        title={`Verify Legal Rule: ${verifyTarget?.rule_code || ""}`}
        subtitle="Traceable legal basis, official publication name, and official URL (https://...) are strictly required before marking a rule Verified."
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!verifyTarget) return;
            setVerifyError(null);
            try {
              await api.verifyDeadlineRule(verifyTarget.id, verifyForm);
              setVerifyTarget(null);
              await load();
            } catch (err: any) {
              setVerifyError(err.message || "Verification failed");
            }
          }}
          className="space-y-3"
        >
          {verifyError && (
            <div className="flex items-center gap-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700 ring-1 ring-rose-200">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{verifyError}</span>
            </div>
          )}
          <div>
            <label className="block text-xs font-medium text-slate-700">
              Verified Legal Basis (Statute / Rule Citation) *
            </label>
            <input
              type="text"
              value={verifyForm.legal_basis}
              onChange={(e) => setVerifyForm({ ...verifyForm, legal_basis: e.target.value })}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Official Patent Office Source *</label>
            <input
              type="text"
              value={verifyForm.official_source}
              onChange={(e) => setVerifyForm({ ...verifyForm, official_source: e.target.value })}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">
              Official Source URL (https://...) *
            </label>
            <input
              type="url"
              value={verifyForm.official_source_url}
              onChange={(e) => setVerifyForm({ ...verifyForm, official_source_url: e.target.value })}
              placeholder="https://..."
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 font-mono text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Verification Notes</label>
            <textarea
              rows={2}
              value={verifyForm.verification_notes}
              onChange={(e) => setVerifyForm({ ...verifyForm, verification_notes: e.target.value })}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setVerifyTarget(null)} className="rounded-lg border px-3 py-1.5 text-xs">
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-emerald-700 px-4 py-1.5 text-xs font-medium text-white hover:bg-emerald-800">
              Confirm Traceable Source & Verify Rule
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
