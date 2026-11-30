import React, { useEffect, useState } from "react";
import { AlertTriangle, Award, FileText, Lock } from "lucide-react";
import { api } from "../../api/client";
import { QuotationComparisonResponse } from "../../types";

interface Props {
  families: any[];
  jurisdictions: any[];
  onOpenDocument: (docId: number) => void;
  onOpenAiDrafts?: () => void;
}

const fmtUsd = (val: number | null | undefined) =>
  new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(val || 0);

export const QuotationComparisonPanel: React.FC<Props> = ({
  families,
  jurisdictions,
  onOpenDocument,
  onOpenAiDrafts,
}) => {
  const [data, setData] = useState<QuotationComparisonResponse | null>(null);
  const [jurFilter, setJurFilter] = useState("");
  const [familyFilter, setFamilyFilter] = useState("");
  const [stageFilter, setStageFilter] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadComparison = async () => {
    try {
      const res = await api.compareQuotations({
        jurisdiction_code: jurFilter || undefined,
        family_id: familyFilter ? Number(familyFilter) : undefined,
        stage: stageFilter || undefined,
        include_provisional_drafts: true,
      });
      setData(res);
    } catch (err: any) {
      setErrorMsg(err.message || "Failed to load quotation comparison.");
    }
  };

  useEffect(() => {
    loadComparison();
  }, [jurFilter, familyFilter, stageFilter]);

  return (
    <div className="space-y-4">
      {/* Filters */}
      <div className="flex flex-wrap items-center gap-2.5 rounded-xl border border-slate-200 bg-white p-3.5 text-xs shadow-sm">
        <span className="font-semibold text-slate-700">Compare Quotations (USD Normalized):</span>
        <select
          value={jurFilter}
          onChange={(e) => setJurFilter(e.target.value)}
          className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
        >
          <option value="">All Jurisdictions</option>
          {jurisdictions.map((j) => (
            <option key={j.code} value={j.code}>
              {j.code}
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
              {f.internal_ref} — {f.short_name || f.title}
            </option>
          ))}
        </select>
        <input
          type="text"
          value={stageFilter}
          onChange={(e) => setStageFilter(e.target.value)}
          placeholder="Filter stage (e.g. Regional Phase)..."
          className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
        />
      </div>

      {errorMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-900">
          <AlertTriangle className="h-4 w-4 text-rose-700" />
          <span>{errorMsg}</span>
        </div>
      )}

      {data && (
        <>
          {/* Summary KPI Strip */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm">
              <div className="text-[11px] font-medium text-slate-500">Verified Quotations</div>
              <div className="mt-1 font-mono text-lg font-bold text-slate-900">{data.quotation_count}</div>
            </div>
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-3.5 shadow-sm">
              <div className="text-[11px] font-medium text-emerald-800">Lowest Quote (USD)</div>
              <div className="mt-1 font-mono text-lg font-bold text-emerald-900">{fmtUsd(data.lowest_total_usd)}</div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm">
              <div className="text-[11px] font-medium text-slate-500">Average Quote (USD)</div>
              <div className="mt-1 font-mono text-lg font-bold text-slate-900">{fmtUsd(data.average_total_usd)}</div>
            </div>
            <div className="rounded-xl border border-amber-200 bg-amber-50/40 p-3.5 shadow-sm">
              <div className="text-[11px] font-medium text-amber-800">High–Low Spread (USD)</div>
              <div className="mt-1 font-mono text-lg font-bold text-amber-900">{fmtUsd(data.spread_usd)}</div>
            </div>
          </div>

          {/* Side-by-Side Verified Comparison Table */}
          <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h3 className="mb-2 text-sm font-semibold text-slate-900">
              Side-by-Side Attorney Quotation Comparison (Base Currency: USD)
            </h3>
            {data.quotations.length === 0 ? (
              <div className="py-6 text-center text-xs text-slate-500">
                No verified quotations match the selected filters.
              </div>
            ) : (
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-[10px] uppercase text-slate-500">
                    <th className="py-2 pr-3">Law Firm &amp; Ref</th>
                    <th className="py-2 pr-3">Scope / Stage</th>
                    <th className="py-2 pr-3">Original Currency</th>
                    <th className="py-2 pr-3 text-right">Historical FX</th>
                    <th className="py-2 pr-3 text-right">Attorney USD</th>
                    <th className="py-2 pr-3 text-right">Official USD</th>
                    <th className="py-2 pr-3 text-right">Translation / Other USD</th>
                    <th className="py-2 pr-3 text-right">Total USD</th>
                    <th className="py-2 pr-3 text-right">Delta vs Lowest</th>
                    <th className="py-2 text-right">Source Doc</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.quotations.map((q) => (
                    <tr key={q.id} className={q.is_lowest ? "bg-emerald-50/40" : ""}>
                      <td className="py-2.5 pr-3">
                        <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                          {q.law_firm_name}
                          {q.is_lowest && (
                            <span className="inline-flex items-center gap-0.5 rounded bg-emerald-700 px-1.5 py-0.5 text-[9px] font-bold text-white">
                              <Award className="h-2.5 w-2.5" /> LOWEST
                            </span>
                          )}
                        </div>
                        <div className="font-mono text-[10px] text-slate-500">
                          {q.quote_reference || `Q#${q.id}`} · {q.status.replace(/_/g, " ")}
                        </div>
                      </td>
                      <td className="py-2.5 pr-3">
                        <span className="rounded bg-slate-900 px-1.5 py-0.5 text-[10px] font-bold text-white">
                          {q.jurisdiction_code}
                        </span>
                        <div className="mt-0.5 text-[11px] text-slate-700">{q.stage}</div>
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-slate-800">
                        {q.currency} {Number(q.total_original).toLocaleString("en-US", { minimumFractionDigits: 2 })}
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-[11px] text-slate-600">
                        {Number(q.fx_rate_to_usd).toFixed(4)}
                        <div className="text-[9px] text-slate-400">{q.fx_rate_date}</div>
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-slate-700">
                        {fmtUsd(q.breakdown_usd?.attorney_fee_usd)}
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-slate-700">
                        {fmtUsd(q.breakdown_usd?.official_fee_usd)}
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-slate-700">
                        {fmtUsd((q.breakdown_usd?.translation_fee_usd || 0) + (q.breakdown_usd?.other_fee_usd || 0))}
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono font-bold text-slate-900">
                        {fmtUsd(q.total_usd)}
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono">
                        {q.delta_from_lowest_usd === 0 ? (
                          <span className="font-semibold text-emerald-700">Base</span>
                        ) : (
                          <span className="text-amber-800">
                            +{fmtUsd(q.delta_from_lowest_usd)} (+{q.delta_from_lowest_pct}%)
                          </span>
                        )}
                      </td>
                      <td className="py-2.5 text-right">
                        {q.source_document ? (
                          <button
                            type="button"
                            onClick={() => onOpenDocument(q.source_document.id)}
                            className="inline-flex items-center gap-1 rounded border border-teal-200 bg-teal-50 px-2 py-0.5 text-[10px] font-semibold text-teal-800 hover:bg-teal-100"
                          >
                            <FileText className="h-3 w-3" /> View
                          </button>
                        ) : (
                          <span className="text-slate-400">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          {/* Separate Provisional AI Drafts Warning Panel */}
          {data.provisional_ai_draft_count > 0 && (
            <div className="rounded-xl border border-amber-300 bg-amber-50/70 p-4 text-xs">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 font-bold text-amber-950">
                  <Lock className="h-4 w-4 text-amber-700" />
                  Provisional AI-Extracted Quotation Drafts ({data.provisional_ai_draft_count} Unverified — Excluded from Verified Totals)
                </div>
                {onOpenAiDrafts && (
                  <button
                    type="button"
                    onClick={onOpenAiDrafts}
                    className="rounded-lg bg-amber-800 px-3 py-1 text-[11px] font-semibold text-white hover:bg-amber-900"
                  >
                    Review &amp; Verify in AI Queue
                  </button>
                )}
              </div>
              <div className="space-y-1.5">
                {data.provisional_ai_drafts.map((dr) => (
                  <div
                    key={dr.draft_id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-200 bg-white px-3 py-2"
                  >
                    <div>
                      <span className="mr-2 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold uppercase text-amber-900">
                        PROVISIONAL AI DRAFT #{dr.draft_id}
                      </span>
                      <strong className="text-slate-900">{dr.law_firm_name || "Unmatched Firm"}</strong> ·{" "}
                      {dr.jurisdiction_code} · {dr.stage}
                    </div>
                    <div className="font-mono text-slate-800">
                      {dr.currency} {Number(dr.total_original || 0).toFixed(2)}
                      {dr.estimated_total_usd !== null && dr.estimated_total_usd !== undefined
                        ? ` (est. ${fmtUsd(dr.estimated_total_usd)})`
                        : ""}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
};
