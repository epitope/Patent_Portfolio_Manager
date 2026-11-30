import React, { useEffect, useState } from "react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  Legend,
} from "recharts";
import { AlertTriangle, CheckCircle2, Plus, RefreshCw, Sparkles, Trash2 } from "lucide-react";
import { api } from "../../api/client";
import { Modal } from "../../components/Modal";
import { ForecastAssumptionItem, ForecastScenarioItem, ForecastScenarioSummary } from "../../types";

interface Props {
  jurisdictions: any[];
  families: any[];
  applications: any[];
}

const fmtUsd = (val: number | null | undefined) =>
  new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(val || 0);

const JUR_COLORS: Record<string, string> = {
  USPTO: "#0f766e",
  EPO: "#0369a1",
  CIPO: "#7c3aed",
  WIPO: "#059669",
  IPOS: "#d97706",
  CNIPA: "#dc2626",
  IPVN: "#db2777",
  IPIN: "#4f46e5",
};

export const ExpenditureForecastPanel: React.FC<Props> = ({
  jurisdictions,
  families,
  applications,
}) => {
  const [scenarios, setScenarios] = useState<ForecastScenarioItem[]>([]);
  const [selectedScenarioId, setSelectedScenarioId] = useState<number | null>(null);
  const [summary, setSummary] = useState<ForecastScenarioSummary | null>(null);
  const [comparison, setComparison] = useState<any | null>(null);
  const [assumptions, setAssumptions] = useState<ForecastAssumptionItem[]>([]);

  const [costMultiplier, setCostMultiplier] = useState("1.0");
  const [scenarioModalOpen, setScenarioModalOpen] = useState(false);
  const [itemModalOpen, setItemModalOpen] = useState(false);
  const [assumptionModalOpen, setAssumptionModalOpen] = useState(false);

  const [scForm, setScForm] = useState({ name: "", description: "", horizon_years: "5", is_baseline: false });
  const [itForm, setItForm] = useState({
    jurisdiction_code: "USPTO",
    family_id: "",
    application_id: "",
    stage: "Office Action Response",
    projected_date: new Date(Date.now() + 180 * 86400 * 1000).toISOString().slice(0, 10),
    currency: "USD",
    estimated_original: "3500",
    probability_pct: "80",
    notes: "",
  });
  const [asForm, setAsForm] = useState({
    jurisdiction_code: "USPTO",
    stage: "Office Action Response",
    description: "",
    currency: "USD",
    estimated_amount_original: "3000",
    annuity_year: "",
  });

  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadAll = async (preferredScenarioId?: number | null) => {
    const [scs, asmp, cmp] = await Promise.all([
      api.getForecastScenarios(),
      api.getForecastAssumptions(),
      api.compareForecastScenarios(),
    ]);
    setScenarios(scs);
    setAssumptions(asmp);
    setComparison(cmp);

    const targetId =
      preferredScenarioId ??
      (selectedScenarioId && scs.some((s: ForecastScenarioItem) => s.id === selectedScenarioId)
        ? selectedScenarioId
        : scs[0]?.id ?? null);
    setSelectedScenarioId(targetId);
    if (targetId) {
      const sum = await api.getForecastScenarioSummary(targetId);
      setSummary(sum);
    } else {
      setSummary(null);
    }
  };

  useEffect(() => {
    loadAll().catch((e) => setErrorMsg(e.message || "Failed to load forecasts."));
  }, []);

  useEffect(() => {
    if (selectedScenarioId) {
      api
        .getForecastScenarioSummary(selectedScenarioId)
        .then(setSummary)
        .catch(() => {});
    }
  }, [selectedScenarioId]);

  const activeJurisdictionKeys = summary
    ? Array.from(new Set(summary.by_jurisdiction.map((j: any) => j.jurisdiction_code)))
    : [];

  return (
    <div className="space-y-5">
      {/* Top Scenario Control Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 text-xs shadow-sm">
        <div className="flex flex-wrap items-center gap-2.5">
          <label className="font-semibold text-slate-700">Forecast Scenario:</label>
          <select
            value={selectedScenarioId || ""}
            onChange={(e) => setSelectedScenarioId(Number(e.target.value))}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-900"
          >
            {scenarios.length === 0 && <option value="">No scenarios yet</option>}
            {scenarios.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} ({s.horizon_years}y · {fmtUsd(s.total_weighted_usd)} weighted)
              </option>
            ))}
          </select>

          <div className="flex items-center gap-1.5">
            <span className="text-slate-500">Cost Multiplier:</span>
            <input
              type="number"
              step="0.05"
              min="0.2"
              max="5"
              value={costMultiplier}
              onChange={(e) => setCostMultiplier(e.target.value)}
              className="w-16 rounded-lg border border-slate-300 px-2 py-1 font-mono text-xs"
            />
          </div>

          <button
            type="button"
            disabled={busy || !selectedScenarioId}
            onClick={async () => {
              if (!selectedScenarioId) return;
              setBusy(true);
              setErrorMsg(null);
              try {
                await api.generateForecastScenario(selectedScenarioId, {
                  replace_existing: true,
                  cost_multiplier: Number(costMultiplier) || 1.0,
                });
                await loadAll(selectedScenarioId);
                setStatusMsg("Portfolio forecast generated from active applications, deadlines, and assumptions (USD).");
              } catch (err: any) {
                setErrorMsg(err.message || "Failed to generate forecast.");
              } finally {
                setBusy(false);
              }
            }}
            className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-3 py-1.5 font-semibold text-white hover:bg-teal-800 disabled:opacity-40"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Generate Portfolio Forecast
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {assumptions.length === 0 && (
            <button
              type="button"
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                setErrorMsg(null);
                try {
                  await api.seedForecastDefaults();
                  await loadAll(selectedScenarioId);
                  setStatusMsg("Loaded fictional example costs (8 jurisdictions — replace with real quotes before budgeting).");
                } catch (err: any) {
                  setErrorMsg(err.message || "Failed to load example costs.");
                } finally {
                  setBusy(false);
                }
              }}
              className="inline-flex items-center gap-1 rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 font-semibold text-amber-900 hover:bg-amber-100"
            >
              <Sparkles className="h-3.5 w-3.5" /> Load fictional example costs
            </button>
          )}
          <button
            type="button"
            onClick={() => setScenarioModalOpen(true)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-50"
          >
            <Plus className="h-3.5 w-3.5" /> New Scenario
          </button>
          <button
            type="button"
            disabled={!selectedScenarioId}
            onClick={() => setItemModalOpen(true)}
            className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800 disabled:opacity-40"
          >
            <Plus className="h-3.5 w-3.5" /> Add Forecast Line
          </button>
        </div>
      </div>

      {statusMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-medium text-emerald-900">
          <CheckCircle2 className="h-4 w-4 text-emerald-700" />
          <span>{statusMsg}</span>
        </div>
      )}
      {errorMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-900">
          <AlertTriangle className="h-4 w-4 text-rose-700" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* Scenario KPI Strip */}
      {summary && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-teal-200 bg-teal-50/40 p-3.5 shadow-sm">
              <div className="text-[11px] font-medium text-teal-800">Probability-Weighted Forecast (USD)</div>
              <div className="mt-1 font-mono text-lg font-bold text-teal-950">
                {fmtUsd(summary.totals_usd.weighted_usd)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm">
              <div className="text-[11px] font-medium text-slate-500">Unweighted Maximum (USD)</div>
              <div className="mt-1 font-mono text-lg font-bold text-slate-900">
                {fmtUsd(summary.totals_usd.unweighted_usd)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm">
              <div className="text-[11px] font-medium text-slate-500">Forecast Horizon</div>
              <div className="mt-1 font-mono text-lg font-bold text-slate-900">
                {summary.scenario.horizon_years} Years
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm">
              <div className="text-[11px] font-medium text-slate-500">Projected Cost Events</div>
              <div className="mt-1 font-mono text-lg font-bold text-slate-900">{summary.totals_usd.item_count}</div>
            </div>
          </div>

          {/* Multi-Year Stacked Bar Chart by Jurisdiction */}
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="mb-1 text-sm font-semibold text-slate-900">
                Projected Annual Expenditure by Jurisdiction (Weighted USD)
              </h3>
              <p className="mb-3 text-xs text-slate-500">
                All local-currency estimates normalized to base reporting currency USD using stored historical FX rates.
              </p>
              <div className="h-60 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={summary.by_year} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                    <XAxis dataKey="year_label" tick={{ fontSize: 12, fill: "#475569" }} />
                    <YAxis tick={{ fontSize: 11, fill: "#475569" }} />
                    <Tooltip formatter={(v: any) => fmtUsd(Number(v))} />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    {activeJurisdictionKeys.map((jur) => (
                      <Bar
                        key={jur}
                        dataKey={jur}
                        stackId="a"
                        name={jur}
                        fill={JUR_COLORS[jur] || "#64748b"}
                      />
                    ))}
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* Scenario Comparison Chart */}
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="mb-1 text-sm font-semibold text-slate-900">
                Scenario Comparison Across Years (Weighted USD)
              </h3>
              <p className="mb-3 text-xs text-slate-500">
                Compare baseline vs sensitivity/expansion scenarios side-by-side in USD.
              </p>
              <div className="h-60 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={comparison?.yearly_comparison || []}
                    margin={{ top: 8, right: 12, left: 4, bottom: 0 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                    <XAxis dataKey="year_label" tick={{ fontSize: 12, fill: "#475569" }} />
                    <YAxis tick={{ fontSize: 11, fill: "#475569" }} />
                    <Tooltip formatter={(v: any) => fmtUsd(Number(v))} />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    {scenarios.map((s, idx) => (
                      <Bar
                        key={s.id}
                        dataKey={s.name}
                        fill={["#0f766e", "#0369a1", "#d97706", "#7c3aed"][idx % 4]}
                        radius={[4, 4, 0, 0]}
                      />
                    ))}
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          {/* Forecast Items Table */}
          <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h3 className="mb-2 text-sm font-semibold text-slate-900">
              Projected Expenditure Schedule ({summary.items.length} items)
            </h3>
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-[10px] uppercase text-slate-500">
                  <th className="py-2 pr-3">Date</th>
                  <th className="py-2 pr-3">Family / Application</th>
                  <th className="py-2 pr-3">Jurisdiction &amp; Stage</th>
                  <th className="py-2 pr-3">Original Currency</th>
                  <th className="py-2 pr-3 text-right">FX Rate</th>
                  <th className="py-2 pr-3 text-right">Est. USD</th>
                  <th className="py-2 pr-3 text-right">Prob %</th>
                  <th className="py-2 pr-3 text-right">Weighted USD</th>
                  <th className="py-2 text-right">Remove</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {summary.items.slice(0, 60).map((it) => (
                  <tr key={it.id}>
                    <td className="py-2 pr-3 font-mono text-slate-700">{it.projected_date}</td>
                    <td className="py-2 pr-3">
                      <span className="font-semibold text-slate-800">{it.family_internal_ref || "General"}</span>
                      {it.application_number && (
                        <div className="font-mono text-[10px] text-slate-500">{it.application_number}</div>
                      )}
                    </td>
                    <td className="py-2 pr-3">
                      <span className="rounded bg-slate-900 px-1.5 py-0.5 text-[10px] font-bold text-white">
                        {it.jurisdiction_code}
                      </span>
                      <span className="ml-1.5 text-slate-800">{it.stage}</span>
                      {it.notes && <div className="text-[10px] text-slate-500">{it.notes}</div>}
                    </td>
                    <td className="py-2 pr-3 font-mono text-slate-700">
                      {it.currency} {Number(it.estimated_original).toLocaleString("en-US", { minimumFractionDigits: 2 })}
                    </td>
                    <td className="py-2 pr-3 text-right font-mono text-[11px] text-slate-500">
                      {Number(it.fx_rate_to_usd).toFixed(6)}
                    </td>
                    <td className="py-2 pr-3 text-right font-mono text-slate-700">{fmtUsd(it.estimated_usd)}</td>
                    <td className="py-2 pr-3 text-right font-mono text-slate-700">{it.probability_pct}%</td>
                    <td className="py-2 pr-3 text-right font-mono font-bold text-teal-900">{fmtUsd(it.weighted_usd)}</td>
                    <td className="py-2 text-right">
                      <button
                        type="button"
                        onClick={async () => {
                          await api.deleteForecastItem(it.id);
                          await loadAll(selectedScenarioId);
                        }}
                        className="text-slate-400 hover:text-rose-600"
                        title="Delete forecast item"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {/* Configurable Cost Assumptions Table */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              Configurable Jurisdiction Cost Assumptions ({assumptions.length})
            </h3>
            <p className="text-xs text-slate-500">
              Stored in SQLite — add your own jurisdiction fee estimates here, or optionally load fictional example costs.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setAssumptionModalOpen(true)}
            className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
          >
            <Plus className="h-3.5 w-3.5" /> Add Assumption
          </button>
        </div>

        <div className="max-h-72 overflow-y-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-[10px] uppercase text-slate-500">
                <th className="py-1.5 pr-3">Jurisdiction</th>
                <th className="py-1.5 pr-3">Stage</th>
                <th className="py-1.5 pr-3">Description</th>
                <th className="py-1.5 pr-3 text-right">Original Amount</th>
                <th className="py-1.5 pr-3 text-right">USD Est.</th>
                <th className="py-1.5 pr-3">Source</th>
                <th className="py-1.5 text-right">Remove</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {assumptions.map((a) => (
                <tr key={a.id}>
                  <td className="py-1.5 pr-3 font-mono font-bold text-slate-900">{a.jurisdiction_code}</td>
                  <td className="py-1.5 pr-3 font-medium text-slate-800">
                    {a.stage}
                    {a.annuity_year ? ` (Yr ${a.annuity_year})` : ""}
                  </td>
                  <td className="py-1.5 pr-3 text-slate-600">{a.description}</td>
                  <td className="py-1.5 pr-3 text-right font-mono text-slate-700">
                    {a.currency}{" "}
                    {Number(a.estimated_amount_original).toLocaleString("en-US", { minimumFractionDigits: 2 })}
                  </td>
                  <td className="py-1.5 pr-3 text-right font-mono font-semibold text-teal-900">
                    {fmtUsd(a.estimated_amount_usd)}
                  </td>
                  <td className="py-1.5 pr-3 text-[10px] text-slate-500">{a.source}</td>
                  <td className="py-1.5 text-right">
                    <button
                      type="button"
                      onClick={async () => {
                        await api.deleteForecastAssumption(a.id);
                        await loadAll(selectedScenarioId);
                      }}
                      className="text-slate-400 hover:text-rose-600"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* MODAL: NEW FORECAST SCENARIO */}
      <Modal open={scenarioModalOpen} onClose={() => setScenarioModalOpen(false)} title="Create Forecast Scenario">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            try {
              const created = await api.createForecastScenario({
                name: scForm.name,
                description: scForm.description || null,
                horizon_years: Number(scForm.horizon_years),
                is_baseline: scForm.is_baseline,
              });
              await api.generateForecastScenario(created.id, {
                replace_existing: true,
                cost_multiplier: Number(costMultiplier) || 1.0,
              });
              setScenarioModalOpen(false);
              setScForm({ name: "", description: "", horizon_years: "5", is_baseline: false });
              await loadAll(created.id);
              setStatusMsg(`Scenario '${created.name}' created and projected.`);
            } catch (err: any) {
              setErrorMsg(err.message || "Failed to create scenario.");
            }
          }}
          className="space-y-3 text-xs"
        >
          <div>
            <label className="block font-medium text-slate-700">Scenario Name</label>
            <input
              type="text"
              required
              value={scForm.name}
              onChange={(e) => setScForm({ ...scForm, name: e.target.value })}
              placeholder="e.g. Conservative Buffer (1.25x)"
              className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
            />
          </div>
          <div>
            <label className="block font-medium text-slate-700">Horizon (Years)</label>
            <input
              type="number"
              min="1"
              max="20"
              required
              value={scForm.horizon_years}
              onChange={(e) => setScForm({ ...scForm, horizon_years: e.target.value })}
              className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
            />
          </div>
          <div>
            <label className="block font-medium text-slate-700">Description</label>
            <textarea
              rows={2}
              value={scForm.description}
              onChange={(e) => setScForm({ ...scForm, description: e.target.value })}
              className="mt-1 w-full rounded-lg border border-slate-300 p-2"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setScenarioModalOpen(false)}
              className="rounded-lg border border-slate-300 px-3 py-1.5"
            >
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 font-semibold text-white">
              Create &amp; Generate
            </button>
          </div>
        </form>
      </Modal>

      {/* MODAL: ADD MANUAL FORECAST ITEM */}
      <Modal open={itemModalOpen} onClose={() => setItemModalOpen(false)} title="Add Custom Forecast Line">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!selectedScenarioId) return;
            try {
              await api.createForecastItem(selectedScenarioId, {
                jurisdiction_code: itForm.jurisdiction_code,
                family_id: itForm.family_id ? Number(itForm.family_id) : null,
                application_id: itForm.application_id ? Number(itForm.application_id) : null,
                stage: itForm.stage,
                projected_date: itForm.projected_date,
                currency: itForm.currency,
                estimated_original: Number(itForm.estimated_original),
                probability_pct: Number(itForm.probability_pct),
                notes: itForm.notes || null,
              });
              setItemModalOpen(false);
              await loadAll(selectedScenarioId);
              setStatusMsg("Custom forecast item added (converted to USD).");
            } catch (err: any) {
              setErrorMsg(err.message || "Failed to add forecast item.");
            }
          }}
          className="space-y-3 text-xs"
        >
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700">Jurisdiction</label>
              <select
                value={itForm.jurisdiction_code}
                onChange={(e) => setItForm({ ...itForm, jurisdiction_code: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              >
                {jurisdictions.map((j) => (
                  <option key={j.code} value={j.code}>
                    {j.code}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-medium text-slate-700">Family (optional)</label>
              <select
                value={itForm.family_id}
                onChange={(e) => setItForm({ ...itForm, family_id: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              >
                <option value="">Portfolio-Wide</option>
                {families.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.internal_ref}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-medium text-slate-700">Application (optional)</label>
              <select
                value={itForm.application_id}
                onChange={(e) => setItForm({ ...itForm, application_id: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              >
                <option value="">General</option>
                {applications.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.family_internal_ref} · [{a.jurisdiction_code}] {a.application_number || `#${a.id}`}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-medium text-slate-700">Stage</label>
              <input
                type="text"
                required
                value={itForm.stage}
                onChange={(e) => setItForm({ ...itForm, stage: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700">Projected Date</label>
              <input
                type="date"
                required
                value={itForm.projected_date}
                onChange={(e) => setItForm({ ...itForm, projected_date: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700">Currency</label>
              <input
                type="text"
                required
                value={itForm.currency}
                onChange={(e) => setItForm({ ...itForm, currency: e.target.value.toUpperCase() })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700">Original Amount</label>
              <input
                type="number"
                step="0.01"
                required
                value={itForm.estimated_original}
                onChange={(e) => setItForm({ ...itForm, estimated_original: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
              />
            </div>
          </div>
          <div>
            <label className="block font-medium text-slate-700">Probability %</label>
            <input
              type="number"
              min="0"
              max="100"
              value={itForm.probability_pct}
              onChange={(e) => setItForm({ ...itForm, probability_pct: e.target.value })}
              className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setItemModalOpen(false)} className="rounded-lg border px-3 py-1.5">
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 font-semibold text-white">
              Add Item
            </button>
          </div>
        </form>
      </Modal>

      {/* MODAL: ADD ASSUMPTION */}
      <Modal open={assumptionModalOpen} onClose={() => setAssumptionModalOpen(false)} title="Add Cost Assumption">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            try {
              await api.createForecastAssumption({
                jurisdiction_code: asForm.jurisdiction_code,
                stage: asForm.stage,
                description: asForm.description,
                currency: asForm.currency,
                estimated_amount_original: Number(asForm.estimated_amount_original),
                annuity_year: asForm.annuity_year ? Number(asForm.annuity_year) : null,
              });
              setAssumptionModalOpen(false);
              await loadAll(selectedScenarioId);
              setStatusMsg("Forecast assumption saved.");
            } catch (err: any) {
              setErrorMsg(err.message || "Failed to save assumption.");
            }
          }}
          className="space-y-3 text-xs"
        >
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700">Jurisdiction</label>
              <select
                value={asForm.jurisdiction_code}
                onChange={(e) => setAsForm({ ...asForm, jurisdiction_code: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              >
                {jurisdictions.map((j) => (
                  <option key={j.code} value={j.code}>
                    {j.code}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-medium text-slate-700">Stage</label>
              <input
                type="text"
                required
                value={asForm.stage}
                onChange={(e) => setAsForm({ ...asForm, stage: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700">Currency</label>
              <input
                type="text"
                required
                value={asForm.currency}
                onChange={(e) => setAsForm({ ...asForm, currency: e.target.value.toUpperCase() })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700">Amount (Original)</label>
              <input
                type="number"
                step="0.01"
                required
                value={asForm.estimated_amount_original}
                onChange={(e) => setAsForm({ ...asForm, estimated_amount_original: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
              />
            </div>
          </div>
          <div>
            <label className="block font-medium text-slate-700">Description</label>
            <input
              type="text"
              required
              value={asForm.description}
              onChange={(e) => setAsForm({ ...asForm, description: e.target.value })}
              className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setAssumptionModalOpen(false)} className="rounded-lg border px-3 py-1.5">
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 font-semibold text-white">
              Save Assumption
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
