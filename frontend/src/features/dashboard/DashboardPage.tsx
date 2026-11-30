import React, { useEffect, useState } from "react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from "recharts";
import {
  FolderKanban,
  FileCheck2,
  ShieldAlert,
  CalendarClock,
  DollarSign,
  ArrowRight,
  CheckCircle2,
} from "lucide-react";
import { api } from "../../api/client";
import { ClassificationBadge, VerificationBadge } from "../../components/Badges";

interface DashboardProps {
  onNavigateFamily: (familyId: number) => void;
  onNavigateApplication: (appId: number) => void;
  onNavigateTab: (tab: string) => void;
}

export const DashboardPage: React.FC<DashboardProps> = ({
  onNavigateApplication,
  onNavigateTab,
}) => {
  const [summary, setSummary] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  const load = () => {
    setLoading(true);
    api
      .getDashboard()
      .then(setSummary)
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, []);

  if (loading || !summary) {
    return <div className="p-8 text-sm text-slate-500">Loading portfolio overview...</div>;
  }

  const { kpis, applications_by_jurisdiction, applications_by_status, upcoming_deadlines, recent_events, financial_summary_usd } =
    summary;

  const fmtUsd = (val: number) =>
    new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(val);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Portfolio Overview</h1>
          <p className="mt-0.5 text-sm text-slate-500">
            Biotechnology patent portfolio across 8 patent offices · Base reporting currency:{" "}
            <strong className="text-slate-700">{summary.base_currency}</strong>
          </p>
        </div>
        <div className="flex gap-2">
          <button
            onClick={() => onNavigateTab("portfolio")}
            className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-3.5 py-2 text-xs font-medium text-white shadow-sm hover:bg-teal-800"
          >
            Browse Patent Families <ArrowRight className="h-3.5 w-3.5" />
          </button>
          <button
            onClick={() => onNavigateTab("deadlines")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            Review Deadlines & Rules
          </button>
          <button
            onClick={() => onNavigateTab("financials")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            Financial Ledger
          </button>
        </div>
      </div>

      {/* KPI Grid */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>Patent Families</span>
            <FolderKanban className="h-4 w-4 text-teal-600" />
          </div>
          <div className="mt-2 text-2xl font-bold text-slate-900">{kpis.total_families}</div>
          <div className="mt-1 text-xs text-slate-500">{kpis.total_applications} total applications</div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>Granted Patents</span>
            <FileCheck2 className="h-4 w-4 text-emerald-600" />
          </div>
          <div className="mt-2 text-2xl font-bold text-slate-900">{kpis.granted_patents}</div>
          <div className="mt-1 text-xs text-slate-500">Active granted rights</div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>Verified Deadlines (90d)</span>
            <CalendarClock className="h-4 w-4 text-sky-600" />
          </div>
          <div className="mt-2 text-2xl font-bold text-slate-900">{kpis.upcoming_deadlines_90d_verified}</div>
          <div className="mt-1 text-xs text-slate-500">
            Confirmed due in 90d
            {(kpis.overdue_deadlines ?? 0) > 0 && (
              <span className="ml-1 font-semibold text-rose-700">· {kpis.overdue_deadlines} overdue</span>
            )}
          </div>
        </div>

        <div className="rounded-xl border border-amber-200 bg-amber-50/40 p-4 shadow-sm">
          <div className="flex items-center justify-between text-xs font-medium text-amber-800">
            <span>Provisional Deadlines</span>
            <ShieldAlert className="h-4 w-4 text-amber-600" />
          </div>
          <div className="mt-2 text-2xl font-bold text-amber-900">
            {kpis.provisional_deadlines_pending_review}
          </div>
          <div className="mt-1 text-xs text-amber-700">Awaiting manual verification</div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>Paid Spend (USD)</span>
            <DollarSign className="h-4 w-4 text-teal-600" />
          </div>
          <div className="mt-2 text-2xl font-bold text-slate-900">{fmtUsd(financial_summary_usd.paid_usd)}</div>
          <div className="mt-1 text-xs text-slate-500">
            Invoiced {fmtUsd(financial_summary_usd.invoiced_usd)} · Open {fmtUsd(financial_summary_usd.outstanding_usd || 0)}
          </div>
        </div>
      </div>

      {/* Charts + Financial 4-Stage Summary */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Applications by Jurisdiction</h2>
              <p className="text-xs text-slate-500">Active filings across all 8 supported patent offices</p>
            </div>
          </div>
          <div className="h-60 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={applications_by_jurisdiction} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                <XAxis dataKey="jurisdiction" tick={{ fontSize: 12, fill: "#475569" }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: "#475569" }} />
                <Tooltip
                  contentStyle={{ borderRadius: 8, borderColor: "#cbd5e1", fontSize: 12 }}
                />
                <Bar dataKey="count" name="Applications" fill="#0f766e" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="space-y-4">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="text-sm font-semibold text-slate-900">Application Status Mix</h2>
            <div className="mt-3 space-y-2">
              {applications_by_status.map((row: any) => (
                <div key={row.status} className="flex items-center justify-between text-xs">
                  <span className="capitalize text-slate-600">{row.status.replace(/_/g, " ")}</span>
                  <span className="rounded-md bg-slate-100 px-2 py-0.5 font-semibold text-slate-800">
                    {row.count}
                  </span>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">4-Stage Spend Ledger (USD)</h2>
              <button
                onClick={() => onNavigateTab("financials")}
                className="rounded bg-teal-50 px-1.5 py-0.5 text-[10px] font-semibold text-teal-800 hover:bg-teal-100"
              >
                Open Ledger →
              </button>
            </div>
            <div className="mt-3 space-y-2 text-xs">
              <div className="flex justify-between">
                <span className="text-slate-500">1. Quoted (Historical FX)</span>
                <span className="font-mono font-semibold text-slate-800">{fmtUsd(financial_summary_usd.quoted_usd)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">2. Approved Commitments</span>
                <span className="font-mono font-semibold text-slate-800">{fmtUsd(financial_summary_usd.approved_usd)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">3. Invoiced</span>
                <span className="font-mono font-semibold text-slate-800">{fmtUsd(financial_summary_usd.invoiced_usd)}</span>
              </div>
              <div className="flex justify-between border-t border-slate-100 pt-1.5">
                <span className="font-medium text-slate-700">4. Settled / Paid (USD)</span>
                <span className="font-mono font-bold text-teal-700">{fmtUsd(financial_summary_usd.paid_usd)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Outstanding Balance</span>
                <span className="font-mono font-semibold text-amber-700">{fmtUsd(financial_summary_usd.outstanding_usd || 0)}</span>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Upcoming Deadlines + Recent Prosecution */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm xl:col-span-2">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Upcoming Deadlines & Review Queue</h2>
              <p className="text-xs text-slate-500">
                Distinguishes verified statutory deadlines, internal reminders, and provisional items
              </p>
            </div>
            <button
              onClick={() => onNavigateTab("deadlines")}
              className="text-xs font-medium text-teal-700 hover:underline"
            >
              View all
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-[11px] uppercase tracking-wider text-slate-500">
                  <th className="py-2 pr-3">Due Date</th>
                  <th className="py-2 pr-3">Matter</th>
                  <th className="py-2 pr-3">Deadline</th>
                  <th className="py-2 pr-3">Type</th>
                  <th className="py-2 pr-3">Verification</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {upcoming_deadlines.map((dl: any) => (
                  <tr
                    key={dl.id}
                    onClick={() => onNavigateApplication(dl.application_id)}
                    className="cursor-pointer hover:bg-slate-50"
                  >
                    <td className="whitespace-nowrap py-2.5 pr-3 font-mono font-semibold text-slate-800">
                      {dl.due_date}
                      <div className="text-[10px] font-normal text-slate-400">
                        {dl.days_remaining >= 0 ? `in ${dl.days_remaining}d` : `${Math.abs(dl.days_remaining)}d overdue`}
                      </div>
                    </td>
                    <td className="whitespace-nowrap py-2.5 pr-3">
                      <span className="font-semibold text-slate-800">{dl.family_internal_ref}</span>{" "}
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-700">
                        {dl.jurisdiction_code}
                      </span>
                      <div className="text-[11px] text-slate-500">{dl.application_number || "Unnumbered"}</div>
                    </td>
                    <td className="py-2.5 pr-3 font-medium text-slate-800">{dl.title}</td>
                    <td className="whitespace-nowrap py-2.5 pr-3">
                      <ClassificationBadge classification={dl.classification} />
                    </td>
                    <td className="whitespace-nowrap py-2.5 pr-3">
                      <VerificationBadge status={dl.verification_status} sourceType={dl.source_type} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">Recent Prosecution Activity</h2>
          <div className="space-y-3">
            {recent_events.map((ev: any) => (
              <button
                key={ev.id}
                onClick={() => onNavigateApplication(ev.application_id)}
                className="flex w-full items-start gap-2.5 rounded-lg border border-slate-100 p-2.5 text-left hover:border-teal-200 hover:bg-teal-50/30"
              >
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-teal-600" />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-800">
                      {ev.family_internal_ref} · {ev.jurisdiction_code}
                    </span>
                    <span className="font-mono text-[10px] text-slate-400">{ev.event_date}</span>
                  </div>
                  <div className="text-xs font-medium text-teal-800">{ev.event_type}</div>
                  <div className="truncate text-[11px] text-slate-500">{ev.summary}</div>
                </div>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
