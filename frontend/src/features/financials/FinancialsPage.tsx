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
import {
  AlertTriangle,
  ArrowRight,
  BarChart3,
  CheckCircle2,
  Coins,
  DollarSign,
  FileCheck2,
  FileText,
  Landmark,
  Plus,
  Receipt,
  Scale,
  Trash2,
} from "lucide-react";
import { api } from "../../api/client";
import { Modal } from "../../components/Modal";
import {
  AttorneyItem,
  DocumentItem,
  ExchangeRateItem,
  ExpenditureReportResponse,
  InvoiceItem,
  LawFirmItem,
  QuotationItem,
} from "../../types";
import { ExpenditureForecastPanel } from "./ExpenditureForecastPanel";
import { QuotationComparisonPanel } from "./QuotationComparisonPanel";

interface Props {
  onOpenApplication: (appId: number) => void;
  onOpenDocument: (docId: number) => void;
  initialTab?: FinTab;
  onOpenAiDrafts?: () => void;
}

export type FinTab =
  | "reports"
  | "quotations"
  | "compare"
  | "forecast"
  | "approvals"
  | "invoices"
  | "payments"
  | "rates";

const fmtUsd = (val: number | null | undefined) =>
  new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(val || 0);

const fmtOrig = (val: number | null | undefined, curr: string) =>
  `${curr} ${Number(val || 0).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

export const FinancialsPage: React.FC<Props> = ({
  onOpenApplication,
  onOpenDocument,
  initialTab,
  onOpenAiDrafts,
}) => {
  const [tab, setTab] = useState<FinTab>(initialTab || "reports");

  useEffect(() => {
    if (initialTab) setTab(initialTab);
  }, [initialTab]);
  const [reports, setReports] = useState<ExpenditureReportResponse | null>(null);
  const [quotations, setQuotations] = useState<QuotationItem[]>([]);
  const [approvals, setApprovals] = useState<any[]>([]);
  const [invoices, setInvoices] = useState<InvoiceItem[]>([]);
  const [payments, setPayments] = useState<any[]>([]);
  const [rates, setRates] = useState<ExchangeRateItem[]>([]);

  const [firms, setFirms] = useState<LawFirmItem[]>([]);
  const [attorneys, setAttorneys] = useState<AttorneyItem[]>([]);
  const [families, setFamilies] = useState<any[]>([]);
  const [applications, setApplications] = useState<any[]>([]);
  const [jurisdictions, setJurisdictions] = useState<any[]>([]);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);

  // Report Filters
  const [yearFilter, setYearFilter] = useState("");
  const [familyFilter, setFamilyFilter] = useState("");
  const [jurFilter, setJurFilter] = useState("");
  const [firmFilter, setFirmFilter] = useState("");
  const [attFilter, setAttFilter] = useState("");

  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [expandedInvoiceId, setExpandedInvoiceId] = useState<number | null>(null);

  // Modals
  const [quoteModal, setQuoteModal] = useState(false);
  const [approvalModal, setApprovalModal] = useState(false);
  const [invoiceModal, setInvoiceModal] = useState(false);
  const [paymentModal, setPaymentModal] = useState(false);
  const [rateModal, setRateModal] = useState(false);

  const todayStr = new Date().toISOString().slice(0, 10);

  // Quotation Form
  const [qForm, setQForm] = useState({
    law_firm_id: "",
    attorney_id: "",
    family_id: "",
    application_id: "",
    jurisdiction_code: "EPO",
    stage: "Prosecution",
    quote_reference: "",
    quote_date: todayStr,
    valid_until: "",
    currency: "EUR",
    fx_rate_to_usd: "",
    source_document_id: "",
    notes: "",
  });
  const [qLines, setQLines] = useState([
    { application_id: "", fee_category: "attorney_fee", description: "", amount_original: "0" },
  ]);

  // Cost Approval Form
  const [caForm, setCaForm] = useState({
    quotation_id: "",
    law_firm_id: "",
    attorney_id: "",
    family_id: "",
    approval_date: todayStr,
    description: "",
    currency: "EUR",
    fx_rate_to_usd: "",
    source_document_id: "",
    notes: "",
  });
  const [caLines, setCaLines] = useState([
    {
      quotation_line_item_id: "",
      application_id: "",
      fee_category: "attorney_fee",
      stage: "Prosecution",
      description: "",
      approved_amount_original: "0",
    },
  ]);

  // Invoice Form
  const [invForm, setInvForm] = useState({
    law_firm_id: "",
    attorney_id: "",
    quotation_id: "",
    cost_approval_id: "",
    invoice_number: "",
    invoice_date: todayStr,
    due_date: "",
    currency: "EUR",
    fx_rate_to_usd: "",
    tax_original: "0",
    source_document_id: "",
    notes: "",
  });
  const [invLines, setInvLines] = useState([
    {
      application_id: "",
      cost_approval_line_item_id: "",
      fee_category: "official_fee",
      stage: "Examination",
      description: "",
      amount_original: "0",
    },
  ]);

  // Payment Form
  const [payForm, setPayForm] = useState({
    payment_date: todayStr,
    payment_method: "wire_transfer",
    currency_paid: "EUR",
    amount_paid_original: "0",
    actual_fx_rate_to_usd: "",
    bank_fee_usd: "25",
    reference_number: "",
    receipt_document_id: "",
    notes: "",
    invoice_id: "",
    allocated_original: "0",
  });

  // Exchange Rate Form
  const [fxForm, setFxForm] = useState({
    from_currency: "EUR",
    rate: "1.0900",
    effective_date: todayStr,
    source: "manual",
    notes: "",
  });

  const loadReports = async () => {
    const rep = await api.getFinancialReports({
      financial_year: yearFilter || undefined,
      family_id: familyFilter || undefined,
      jurisdiction_code: jurFilter || undefined,
      law_firm_id: firmFilter || undefined,
      attorney_id: attFilter || undefined,
    });
    setReports(rep);
  };

  const loadAll = async () => {
    const [qs, cas, invs, pays, fxs, fm, at, fams, apps, jurs, docs] = await Promise.all([
      api.getQuotations(),
      api.getCostApprovals(),
      api.getInvoices(),
      api.getPayments(),
      api.getExchangeRates(),
      api.getLawFirms(),
      api.getAttorneys(),
      api.getFamilies(),
      api.getApplications(),
      api.getJurisdictions(),
      api.getDocuments({ latest_only: true }),
    ]);
    setQuotations(qs);
    setApprovals(cas);
    setInvoices(invs);
    setPayments(pays);
    setRates(fxs);
    setFirms(fm);
    setAttorneys(at);
    setFamilies(fams);
    setApplications(apps);
    setJurisdictions(jurs);
    setDocuments(docs);
    await loadReports();
  };

  useEffect(() => {
    loadAll();
  }, []);

  useEffect(() => {
    loadReports();
  }, [yearFilter, familyFilter, jurFilter, firmFilter, attFilter]);

  const openNewQuoteModal = () => {
    setErrorMsg(null);
    const defaultFirmId = firms.length > 0 ? String(firms[0].id) : "";
    const defaultFirmCurr = firms.length > 0 ? firms[0].default_currency : "USD";
    setQForm({
      law_firm_id: defaultFirmId,
      attorney_id: "",
      family_id: families.length > 0 ? String(families[0].id) : "",
      application_id: "",
      jurisdiction_code: "EPO",
      stage: "Examination",
      quote_reference: "",
      quote_date: todayStr,
      valid_until: "",
      currency: defaultFirmCurr,
      fx_rate_to_usd: "",
      source_document_id: "",
      notes: "",
    });
    setQLines([{ application_id: "", fee_category: "attorney_fee", description: "", amount_original: "0" }]);
    setQuoteModal(true);
  };

  const openApprovalFromQuote = (q: QuotationItem) => {
    setErrorMsg(null);
    setCaForm({
      quotation_id: String(q.id),
      law_firm_id: String(q.law_firm_id),
      attorney_id: q.attorney_id ? String(q.attorney_id) : "",
      family_id: q.family_id ? String(q.family_id) : "",
      approval_date: todayStr,
      description: `Approved Quote ${q.quote_reference || `#${q.id}`} (${q.stage})`,
      currency: q.currency,
      fx_rate_to_usd: String(q.fx_rate_to_usd),
      source_document_id: q.source_document_id ? String(q.source_document_id) : "",
      notes: "",
    });
    setCaLines(
      q.line_items.map((li) => ({
        quotation_line_item_id: String(li.id),
        application_id: li.application_id ? String(li.application_id) : "",
        fee_category: li.fee_category,
        stage: q.stage,
        description: li.description,
        approved_amount_original: String(li.amount_original),
      }))
    );
    setApprovalModal(true);
  };

  const openInvoiceFromApproval = (ca: any) => {
    setErrorMsg(null);
    setInvForm({
      law_firm_id: String(ca.law_firm_id),
      attorney_id: ca.attorney_id ? String(ca.attorney_id) : "",
      quotation_id: ca.quotation_id ? String(ca.quotation_id) : "",
      cost_approval_id: String(ca.id),
      invoice_number: "",
      invoice_date: todayStr,
      due_date: "",
      currency: ca.currency,
      fx_rate_to_usd: String(ca.fx_rate_to_usd),
      tax_original: "0",
      source_document_id: ca.source_document_id ? String(ca.source_document_id) : "",
      notes: "",
    });
    setInvLines(
      ca.line_items.map((li: any) => ({
        application_id: li.application_id ? String(li.application_id) : "",
        cost_approval_line_item_id: String(li.id),
        fee_category: li.fee_category,
        stage: li.stage,
        description: li.description,
        amount_original: String(li.approved_amount_original),
      }))
    );
    setInvoiceModal(true);
  };

  const openBlankInvoiceModal = () => {
    setErrorMsg(null);
    const defaultFirmId = firms.length > 0 ? String(firms[0].id) : "";
    const defaultFirmCurr = firms.length > 0 ? firms[0].default_currency : "USD";
    setInvForm({
      law_firm_id: defaultFirmId,
      attorney_id: "",
      quotation_id: "",
      cost_approval_id: "",
      invoice_number: "",
      invoice_date: todayStr,
      due_date: "",
      currency: defaultFirmCurr,
      fx_rate_to_usd: "",
      tax_original: "0",
      source_document_id: "",
      notes: "",
    });
    setInvLines([
      {
        application_id: applications.length > 0 ? String(applications[0].id) : "",
        cost_approval_line_item_id: "",
        fee_category: "attorney_fee",
        stage: "Prosecution",
        description: "",
        amount_original: "0",
      },
    ]);
    setInvoiceModal(true);
  };

  const openPaymentForInvoice = (inv?: InvoiceItem) => {
    setErrorMsg(null);
    const targetInv = inv || invoices.find((i) => i.outstanding_original > 0) || invoices[0];
    setPayForm({
      payment_date: todayStr,
      payment_method: "wire_transfer",
      currency_paid: targetInv ? targetInv.currency : "USD",
      amount_paid_original: targetInv ? String(targetInv.outstanding_original) : "0",
      actual_fx_rate_to_usd: targetInv ? String(targetInv.fx_rate_to_usd) : "",
      bank_fee_usd: "25",
      reference_number: "",
      receipt_document_id: "",
      notes: "",
      invoice_id: targetInv ? String(targetInv.id) : "",
      allocated_original: targetInv ? String(targetInv.outstanding_original) : "0",
    });
    setPaymentModal(true);
  };

  const sumUsd = reports?.summary_usd;

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Financial Ledger &amp; USD Expenditure Reports</h1>
          <p className="text-sm text-slate-500">
            Track quotations, approvals, multi-application invoices, partial payments, historical FX rates, and source Vault documents in USD.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            onClick={openNewQuoteModal}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <Plus className="h-3.5 w-3.5" /> Record Quotation
          </button>
          <button
            onClick={openBlankInvoiceModal}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <Plus className="h-3.5 w-3.5" /> Record Invoice
          </button>
          <button
            onClick={() => openPaymentForInvoice()}
            disabled={invoices.length === 0}
            className="inline-flex items-center gap-1 rounded-lg bg-teal-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-40"
          >
            <DollarSign className="h-3.5 w-3.5" /> Record Payment
          </button>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex flex-wrap gap-1 border-b border-slate-200">
        {[
          { id: "reports", label: "USD Expenditure Reports", icon: Landmark },
          { id: "quotations", label: `Quotations (${quotations.length})`, icon: FileText },
          { id: "compare", label: "Quote Comparison", icon: Scale },
          { id: "forecast", label: "Expenditure Forecast", icon: BarChart3 },
          { id: "approvals", label: `Approvals (${approvals.length})`, icon: FileCheck2 },
          { id: "invoices", label: `Invoices (${invoices.length})`, icon: Receipt },
          { id: "payments", label: `Payments (${payments.length})`, icon: DollarSign },
          { id: "rates", label: `FX Rates (${rates.length})`, icon: Coins },
        ].map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id as FinTab)}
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

      {/* TAB: USD EXPENDITURE REPORTS */}
      {tab === "reports" && reports && sumUsd && (
        <div className="space-y-5">
          {/* KPI Strip */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm">
              <div className="text-[11px] font-medium text-slate-500">Original Quoted (USD)</div>
              <div className="mt-1 font-mono text-lg font-bold text-slate-900">{fmtUsd(sumUsd.quoted_usd)}</div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm">
              <div className="text-[11px] font-medium text-slate-500">Approved Commitments</div>
              <div className="mt-1 font-mono text-lg font-bold text-slate-900">{fmtUsd(sumUsd.approved_usd)}</div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm">
              <div className="text-[11px] font-medium text-slate-500">Total Invoiced (USD)</div>
              <div className="mt-1 font-mono text-lg font-bold text-slate-900">{fmtUsd(sumUsd.invoiced_usd)}</div>
            </div>
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-3.5 shadow-sm">
              <div className="text-[11px] font-medium text-emerald-800">Paid &amp; Settled (USD)</div>
              <div className="mt-1 font-mono text-lg font-bold text-emerald-900">{fmtUsd(sumUsd.paid_settled_usd)}</div>
            </div>
            <div className="rounded-xl border border-amber-200 bg-amber-50/50 p-3.5 shadow-sm">
              <div className="text-[11px] font-medium text-amber-800">Outstanding Balance</div>
              <div className="mt-1 font-mono text-lg font-bold text-amber-900">{fmtUsd(sumUsd.outstanding_usd)}</div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm">
              <div className="text-[11px] font-medium text-slate-500">Quote vs Invoice Variance</div>
              <div
                className={`mt-1 font-mono text-lg font-bold ${
                  sumUsd.quote_to_invoice_variance_usd > 0
                    ? "text-rose-700"
                    : sumUsd.quote_to_invoice_variance_usd < 0
                    ? "text-emerald-700"
                    : "text-slate-700"
                }`}
              >
                {sumUsd.quote_to_invoice_variance_usd >= 0 ? "+" : ""}
                {fmtUsd(sumUsd.quote_to_invoice_variance_usd)}
              </div>
            </div>
          </div>

          {/* Filter Bar */}
          <div className="flex flex-wrap items-center gap-2.5 rounded-xl border border-slate-200 bg-white p-3.5 text-xs shadow-sm">
            <span className="font-semibold text-slate-700">Filter Reports:</span>
            <select
              value={yearFilter}
              onChange={(e) => setYearFilter(e.target.value)}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
            >
              <option value="">All Financial Years</option>
              {reports.available_filters.financial_years.map((y) => (
                <option key={y} value={y}>
                  FY {y}
                </option>
              ))}
            </select>
            <select
              value={familyFilter}
              onChange={(e) => setFamilyFilter(e.target.value)}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
            >
              <option value="">All Patent Families</option>
              {families.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.internal_ref} — {f.short_name || f.title}
                </option>
              ))}
            </select>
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
              value={firmFilter}
              onChange={(e) => setFirmFilter(e.target.value)}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
            >
              <option value="">All Law Firms</option>
              {firms.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name}
                </option>
              ))}
            </select>
            <select
              value={attFilter}
              onChange={(e) => setAttFilter(e.target.value)}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
            >
              <option value="">All Attorneys</option>
              {attorneys.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.full_name}
                </option>
              ))}
            </select>
            {(yearFilter || familyFilter || jurFilter || firmFilter || attFilter) && (
              <button
                onClick={() => {
                  setYearFilter("");
                  setFamilyFilter("");
                  setJurFilter("");
                  setFirmFilter("");
                  setAttFilter("");
                }}
                className="rounded-lg border border-slate-300 px-2.5 py-1 text-slate-600 hover:bg-slate-50"
              >
                Reset
              </button>
            )}
          </div>

          {/* Chart */}
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="mb-1 text-sm font-semibold text-slate-900">Expenditure by Jurisdiction (USD)</h2>
            <p className="mb-3 text-xs text-slate-500">
              Multi-application invoice allocations rolled up by patent office in base reporting currency (USD).
            </p>
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={reports.by_jurisdiction} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                  <XAxis dataKey="jurisdiction_code" tick={{ fontSize: 12, fill: "#475569" }} />
                  <YAxis tick={{ fontSize: 11, fill: "#475569" }} />
                  <Tooltip formatter={(v: any) => fmtUsd(Number(v))} />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="invoiced_usd" name="Invoiced (USD)" fill="#0f766e" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="paid_usd" name="Paid (USD)" fill="#059669" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="outstanding_usd" name="Outstanding (USD)" fill="#d97706" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* 6 Breakdown Dimensions Grid */}
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            {/* By Patent Family */}
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="mb-2 text-sm font-semibold text-slate-900">Expenditure by Patent Family (USD)</h3>
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-[10px] uppercase text-slate-500">
                    <th className="py-1.5">Family</th>
                    <th className="py-1.5 text-right">Quoted</th>
                    <th className="py-1.5 text-right">Invoiced</th>
                    <th className="py-1.5 text-right">Paid</th>
                    <th className="py-1.5 text-right">Outstanding</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {reports.by_family.map((r, i) => (
                    <tr key={i}>
                      <td className="py-2 pr-2 font-medium text-slate-800">{r.family_internal_ref}</td>
                      <td className="py-2 text-right font-mono text-slate-600">{fmtUsd(r.quoted_usd)}</td>
                      <td className="py-2 text-right font-mono font-semibold text-slate-900">{fmtUsd(r.invoiced_usd)}</td>
                      <td className="py-2 text-right font-mono text-emerald-700">{fmtUsd(r.paid_usd)}</td>
                      <td className="py-2 text-right font-mono text-amber-700">{fmtUsd(r.outstanding_usd)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* By Financial Year */}
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="mb-2 text-sm font-semibold text-slate-900">Expenditure by Financial Year (USD)</h3>
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-[10px] uppercase text-slate-500">
                    <th className="py-1.5">Year</th>
                    <th className="py-1.5 text-right">Quoted</th>
                    <th className="py-1.5 text-right">Invoiced</th>
                    <th className="py-1.5 text-right">Paid</th>
                    <th className="py-1.5 text-right">Outstanding</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {reports.by_financial_year.map((r) => (
                    <tr key={r.financial_year}>
                      <td className="py-2 font-mono font-semibold text-slate-800">FY {r.financial_year}</td>
                      <td className="py-2 text-right font-mono text-slate-600">{fmtUsd(r.quoted_usd)}</td>
                      <td className="py-2 text-right font-mono font-semibold text-slate-900">{fmtUsd(r.invoiced_usd)}</td>
                      <td className="py-2 text-right font-mono text-emerald-700">{fmtUsd(r.paid_usd)}</td>
                      <td className="py-2 text-right font-mono text-amber-700">{fmtUsd(r.outstanding_usd)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* By Jurisdiction */}
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="mb-2 text-sm font-semibold text-slate-900">Expenditure by Jurisdiction (USD)</h3>
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-[10px] uppercase text-slate-500">
                    <th className="py-1.5">Jurisdiction</th>
                    <th className="py-1.5 text-right">Quoted</th>
                    <th className="py-1.5 text-right">Invoiced</th>
                    <th className="py-1.5 text-right">Paid</th>
                    <th className="py-1.5 text-right">Outstanding</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {reports.by_jurisdiction.map((r) => (
                    <tr key={r.jurisdiction_code}>
                      <td className="py-2 font-semibold text-slate-800">{r.jurisdiction_code}</td>
                      <td className="py-2 text-right font-mono text-slate-600">{fmtUsd(r.quoted_usd)}</td>
                      <td className="py-2 text-right font-mono font-semibold text-slate-900">{fmtUsd(r.invoiced_usd)}</td>
                      <td className="py-2 text-right font-mono text-emerald-700">{fmtUsd(r.paid_usd)}</td>
                      <td className="py-2 text-right font-mono text-amber-700">{fmtUsd(r.outstanding_usd)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* By Law Firm */}
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="mb-2 text-sm font-semibold text-slate-900">Expenditure by Law Firm (USD)</h3>
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-[10px] uppercase text-slate-500">
                    <th className="py-1.5">Law Firm</th>
                    <th className="py-1.5 text-right">Quoted</th>
                    <th className="py-1.5 text-right">Invoiced</th>
                    <th className="py-1.5 text-right">Paid</th>
                    <th className="py-1.5 text-right">Outstanding</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {reports.by_law_firm.map((r) => (
                    <tr key={r.law_firm_id}>
                      <td className="py-2 pr-2 font-medium text-slate-800">{r.law_firm_name}</td>
                      <td className="py-2 text-right font-mono text-slate-600">{fmtUsd(r.quoted_usd)}</td>
                      <td className="py-2 text-right font-mono font-semibold text-slate-900">{fmtUsd(r.invoiced_usd)}</td>
                      <td className="py-2 text-right font-mono text-emerald-700">{fmtUsd(r.paid_usd)}</td>
                      <td className="py-2 text-right font-mono text-amber-700">{fmtUsd(r.outstanding_usd)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* By Patent Application */}
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="mb-2 text-sm font-semibold text-slate-900">Expenditure by Application (USD)</h3>
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-[10px] uppercase text-slate-500">
                    <th className="py-1.5">Application</th>
                    <th className="py-1.5 text-right">Invoiced</th>
                    <th className="py-1.5 text-right">Paid</th>
                    <th className="py-1.5 text-right">Outstanding</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {reports.by_application.map((r, i) => (
                    <tr key={i}>
                      <td className="py-2 pr-2">
                        {r.application_id ? (
                          <button
                            onClick={() => onOpenApplication(r.application_id)}
                            className="font-mono font-medium text-teal-800 hover:underline"
                          >
                            {r.family_internal_ref} · [{r.jurisdiction_code}] {r.application_number}
                          </button>
                        ) : (
                          <span>{r.application_number}</span>
                        )}
                      </td>
                      <td className="py-2 text-right font-mono font-semibold text-slate-900">{fmtUsd(r.invoiced_usd)}</td>
                      <td className="py-2 text-right font-mono text-emerald-700">{fmtUsd(r.paid_usd)}</td>
                      <td className="py-2 text-right font-mono text-amber-700">{fmtUsd(r.outstanding_usd)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* By Attorney */}
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="mb-2 text-sm font-semibold text-slate-900">Expenditure by Attorney (USD)</h3>
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-[10px] uppercase text-slate-500">
                    <th className="py-1.5">Attorney</th>
                    <th className="py-1.5 text-right">Quoted</th>
                    <th className="py-1.5 text-right">Invoiced</th>
                    <th className="py-1.5 text-right">Paid</th>
                    <th className="py-1.5 text-right">Outstanding</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {reports.by_attorney.map((r, i) => (
                    <tr key={i}>
                      <td className="py-2 pr-2">
                        <div className="font-medium text-slate-800">{r.attorney_name}</div>
                        <div className="text-[10px] text-slate-500">{r.law_firm_name}</div>
                      </td>
                      <td className="py-2 text-right font-mono text-slate-600">{fmtUsd(r.quoted_usd)}</td>
                      <td className="py-2 text-right font-mono font-semibold text-slate-900">{fmtUsd(r.invoiced_usd)}</td>
                      <td className="py-2 text-right font-mono text-emerald-700">{fmtUsd(r.paid_usd)}</td>
                      <td className="py-2 text-right font-mono text-amber-700">{fmtUsd(r.outstanding_usd)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* TAB: QUOTATION COMPARISON (PHASE 5) */}
      {tab === "compare" && (
        <QuotationComparisonPanel
          families={families}
          jurisdictions={jurisdictions}
          onOpenDocument={onOpenDocument}
          onOpenAiDrafts={onOpenAiDrafts}
        />
      )}

      {/* TAB: EXPENDITURE FORECAST (PHASE 5) */}
      {tab === "forecast" && (
        <ExpenditureForecastPanel
          jurisdictions={jurisdictions}
          families={families}
          applications={applications}
        />
      )}

      {/* TAB: QUOTATIONS */}
      {tab === "quotations" && (
        <div className="space-y-3">
          {quotations.map((q) => (
            <div key={q.id} className="rounded-xl border border-slate-200 bg-white p-4 text-xs shadow-sm">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono font-bold text-slate-900">{q.quote_reference || `Quote #${q.id}`}</span>
                    <span className="rounded bg-slate-900 px-1.5 py-0.5 text-[10px] font-bold text-white">
                      {q.jurisdiction_code}
                    </span>
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-[10px] font-semibold capitalize text-slate-700">
                      {q.status.replace(/_/g, " ")}
                    </span>
                    {q.family_internal_ref && (
                      <span className="rounded bg-teal-50 px-2 py-0.5 text-[10px] font-semibold text-teal-800">
                        {q.family_internal_ref}
                      </span>
                    )}
                  </div>
                  <div className="mt-1 text-slate-600">
                    Firm: <strong>{q.law_firm_name}</strong>
                    {q.attorney_name ? ` (${q.attorney_name})` : ""} · Stage: {q.stage} · Date: {q.quote_date}
                  </div>
                </div>
                <div className="text-right">
                  <div className="font-mono text-sm font-bold text-slate-900">{fmtUsd(q.total_usd)}</div>
                  <div className="font-mono text-[11px] text-slate-500">
                    Orig: {fmtOrig(q.total_original, q.currency)} @ FX {q.fx_rate_to_usd}
                  </div>
                  {q.quote_vs_invoiced_variance_usd !== null && (
                    <div
                      className={`mt-0.5 font-mono text-[10px] font-semibold ${
                        q.quote_vs_invoiced_variance_usd > 0 ? "text-rose-700" : "text-emerald-700"
                      }`}
                    >
                      Invoiced {fmtUsd(q.invoiced_total_usd)} (Var:{" "}
                      {q.quote_vs_invoiced_variance_usd >= 0 ? "+" : ""}
                      {fmtUsd(q.quote_vs_invoiced_variance_usd)})
                    </div>
                  )}
                </div>
              </div>

              <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2">
                <div className="flex flex-wrap items-center gap-2">
                  {q.source_document ? (
                    <button
                      onClick={() => onOpenDocument(q.source_document!.id)}
                      className="inline-flex items-center gap-1 rounded-md bg-teal-50 px-2 py-1 text-[11px] font-medium text-teal-800 ring-1 ring-teal-200 hover:bg-teal-100"
                    >
                      <FileText className="h-3 w-3" /> Source PDF: {q.source_document.title} →
                    </button>
                  ) : (
                    <span className="text-[11px] text-slate-400">No linked Vault document</span>
                  )}
                </div>
                <button
                  onClick={() => openApprovalFromQuote(q)}
                  className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-slate-800"
                >
                  Approve Quote <ArrowRight className="h-3 w-3" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* TAB: COST APPROVALS */}
      {tab === "approvals" && (
        <div className="space-y-3">
          {approvals.map((ca) => (
            <div key={ca.id} className="rounded-xl border border-slate-200 bg-white p-4 text-xs shadow-sm">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-slate-900">{ca.description}</span>
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-[10px] font-semibold capitalize text-slate-700">
                      {ca.status.replace(/_/g, " ")}
                    </span>
                    {ca.quotation_reference && (
                      <span className="font-mono text-[10px] text-teal-800">From {ca.quotation_reference}</span>
                    )}
                  </div>
                  <div className="mt-1 text-slate-600">
                    Firm: <strong>{ca.law_firm_name}</strong> · Approval Date: {ca.approval_date}
                  </div>
                </div>
                <div className="text-right">
                  <div className="font-mono text-sm font-bold text-slate-900">{fmtUsd(ca.approved_total_usd)}</div>
                  <div className="font-mono text-[11px] text-slate-500">
                    {fmtOrig(ca.approved_total_original, ca.currency)} @ FX {ca.fx_rate_to_usd}
                  </div>
                </div>
              </div>
              <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2">
                <div>
                  {ca.source_document && (
                    <button
                      onClick={() => onOpenDocument(ca.source_document.id)}
                      className="inline-flex items-center gap-1 rounded-md bg-teal-50 px-2 py-1 text-[11px] font-medium text-teal-800 ring-1 ring-teal-200"
                    >
                      <FileText className="h-3 w-3" /> {ca.source_document.title} →
                    </button>
                  )}
                </div>
                <button
                  onClick={() => openInvoiceFromApproval(ca)}
                  className="inline-flex items-center gap-1 rounded-lg bg-teal-700 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-teal-800"
                >
                  Create Invoice <ArrowRight className="h-3 w-3" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* TAB: INVOICES */}
      {tab === "invoices" && (
        <div className="space-y-3">
          {invoices.map((inv) => {
            const expanded = expandedInvoiceId === inv.id;
            return (
              <div key={inv.id} className="rounded-xl border border-slate-200 bg-white p-4 text-xs shadow-sm">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-sm font-bold text-slate-900">{inv.invoice_number}</span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold capitalize ${
                          inv.status === "paid"
                            ? "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200"
                            : inv.status === "partially_paid"
                            ? "bg-amber-50 text-amber-800 ring-1 ring-amber-200"
                            : "bg-slate-100 text-slate-700 ring-1 ring-slate-200"
                        }`}
                      >
                        {inv.status.replace(/_/g, " ")}
                      </span>
                      {inv.allocated_applications_summary.length > 1 && (
                        <span className="rounded bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold text-indigo-700">
                          Multi-App Split ({inv.allocated_applications_summary.length} filings)
                        </span>
                      )}
                    </div>
                    <div className="mt-1 text-slate-600">
                      Firm: <strong>{inv.law_firm_name}</strong>
                      {inv.attorney_name ? ` (${inv.attorney_name})` : ""} · Invoice Date: {inv.invoice_date}
                      {inv.due_date ? ` · Due: ${inv.due_date}` : ""}
                    </div>
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      {inv.allocated_applications_summary.map((lbl, idx) => (
                        <span key={idx} className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-700">
                          {lbl}
                        </span>
                      ))}
                    </div>
                  </div>

                  <div className="text-right">
                    <div className="font-mono text-sm font-bold text-slate-900">
                      Invoiced {fmtUsd(inv.total_usd)}
                    </div>
                    <div className="font-mono text-[11px] text-slate-500">
                      {fmtOrig(inv.total_original, inv.currency)} @ FX {inv.fx_rate_to_usd} ({inv.fx_rate_date})
                    </div>
                    <div className="mt-1 flex justify-end gap-3 font-mono text-[11px]">
                      <span className="text-emerald-700">Paid: {fmtUsd(inv.paid_usd)}</span>
                      <span className={inv.outstanding_original > 0 ? "font-bold text-amber-700" : "text-slate-400"}>
                        Outstanding: {fmtOrig(inv.outstanding_original, inv.currency)} ({fmtUsd(inv.outstanding_usd)})
                      </span>
                    </div>
                    {inv.quotation_summary && (
                      <div className="mt-1 rounded bg-slate-50 px-2 py-0.5 font-mono text-[10px] text-slate-700">
                        Orig Quote ({inv.quotation_summary.quote_reference || `#${inv.quotation_summary.id}`}):{" "}
                        {fmtOrig(inv.quotation_summary.total_original, inv.quotation_summary.currency)} (
                        {fmtUsd(inv.quotation_summary.total_usd)}) · Variance:{" "}
                        <strong
                          className={
                            inv.quotation_summary.variance_usd > 0
                              ? "text-rose-700"
                              : inv.quotation_summary.variance_usd < 0
                              ? "text-emerald-700"
                              : ""
                          }
                        >
                          {inv.quotation_summary.variance_usd >= 0 ? "+" : ""}
                          {fmtUsd(inv.quotation_summary.variance_usd)}
                        </strong>
                      </div>
                    )}
                  </div>
                </div>

                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2">
                  <div className="flex flex-wrap items-center gap-2">
                    {inv.source_document && (
                      <button
                        onClick={() => onOpenDocument(inv.source_document!.id)}
                        className="inline-flex items-center gap-1 rounded-md bg-teal-50 px-2 py-1 text-[11px] font-medium text-teal-800 ring-1 ring-teal-200 hover:bg-teal-100"
                      >
                        <FileText className="h-3 w-3" /> Source PDF: {inv.source_document.title} →
                      </button>
                    )}
                    <button
                      onClick={() => setExpandedInvoiceId(expanded ? null : inv.id)}
                      className="rounded-md border border-slate-300 px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                    >
                      {expanded ? "Hide Allocations" : `View Allocations (${inv.line_items.length})`}
                    </button>
                  </div>
                  {inv.outstanding_original > 0 && (
                    <button
                      onClick={() => openPaymentForInvoice(inv)}
                      className="inline-flex items-center gap-1 rounded-lg bg-teal-700 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-teal-800"
                    >
                      <DollarSign className="h-3 w-3" /> Record Payment
                    </button>
                  )}
                </div>

                {expanded && (
                  <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3">
                    <div className="mb-1.5 text-[11px] font-semibold text-slate-700">
                      Application Cost Allocations (1 Invoice Split Across Applications)
                    </div>
                    <table className="w-full text-left text-[11px]">
                      <thead>
                        <tr className="border-b border-slate-200 text-slate-500">
                          <th className="py-1">Application</th>
                          <th className="py-1">Category</th>
                          <th className="py-1">Description</th>
                          <th className="py-1 text-right">Original</th>
                          <th className="py-1 text-right">USD</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-200/70">
                        {inv.line_items.map((li) => (
                          <tr key={li.id}>
                            <td className="py-1.5 font-mono">
                              {li.application_id ? (
                                <button
                                  onClick={() => onOpenApplication(li.application_id)}
                                  className="text-teal-800 hover:underline"
                                >
                                  [{li.jurisdiction_code}] {li.application_number}
                                </button>
                              ) : (
                                "Portfolio"
                              )}
                            </td>
                            <td className="py-1.5 capitalize">{li.fee_category.replace(/_/g, " ")}</td>
                            <td className="py-1.5">{li.description}</td>
                            <td className="py-1.5 text-right font-mono">{fmtOrig(li.amount_original, inv.currency)}</td>
                            <td className="py-1.5 text-right font-mono font-semibold">{fmtUsd(li.amount_usd)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* TAB: PAYMENTS */}
      {tab === "payments" && (
        <div className="space-y-3">
          {payments.map((p) => (
            <div key={p.id} className="rounded-xl border border-slate-200 bg-white p-4 text-xs shadow-sm">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono font-bold text-slate-900">{p.reference_number || `Payment #${p.id}`}</span>
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-[10px] font-semibold capitalize text-slate-700">
                      {p.payment_method.replace(/_/g, " ")}
                    </span>
                    <span className="text-slate-500">Paid on {p.payment_date}</span>
                  </div>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {p.allocations.map((a: any) => (
                      <span key={a.id} className="rounded bg-emerald-50 px-2 py-0.5 font-mono text-[10px] text-emerald-800 ring-1 ring-emerald-200">
                        {a.invoice_number}: {fmtOrig(a.allocated_original, p.currency_paid)} ({fmtUsd(a.allocated_usd)})
                      </span>
                    ))}
                  </div>
                </div>
                <div className="text-right">
                  <div className="font-mono text-sm font-bold text-emerald-800">
                    Settled {fmtUsd(p.total_settled_usd)}
                  </div>
                  <div className="font-mono text-[11px] text-slate-500">
                    {fmtOrig(p.amount_paid_original, p.currency_paid)} @ FX {p.actual_fx_rate_to_usd} + Fee {fmtUsd(p.bank_fee_usd)}
                  </div>
                </div>
              </div>
              {p.receipt_document && (
                <div className="mt-2 border-t border-slate-100 pt-2">
                  <button
                    onClick={() => onOpenDocument(p.receipt_document.id)}
                    className="inline-flex items-center gap-1 rounded-md bg-teal-50 px-2 py-1 text-[11px] font-medium text-teal-800 ring-1 ring-teal-200"
                  >
                    <FileText className="h-3 w-3" /> Receipt PDF: {p.receipt_document.title} →
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {/* TAB: HISTORICAL FX RATES */}
      {tab === "rates" && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Historical Exchange Rates (Base: USD)</h2>
              <p className="text-xs text-slate-500">
                Each quotation, approval, invoice, and payment preserves its original currency and historical FX conversion rate.
              </p>
            </div>
            <button
              onClick={() => setRateModal(true)}
              className="inline-flex items-center gap-1 rounded-lg bg-teal-700 px-3 py-1.5 text-xs font-medium text-white"
            >
              <Plus className="h-3.5 w-3.5" /> Add FX Rate
            </button>
          </div>
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-[11px] uppercase text-slate-500">
                <th className="py-2">From Currency</th>
                <th className="py-2">To Currency</th>
                <th className="py-2">Rate (to USD)</th>
                <th className="py-2">Effective Date</th>
                <th className="py-2">Source</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rates.map((r) => (
                <tr key={r.id}>
                  <td className="py-2 font-mono font-bold text-slate-900">{r.from_currency}</td>
                  <td className="py-2 font-mono text-slate-600">{r.to_currency}</td>
                  <td className="py-2 font-mono font-semibold text-teal-800">{Number(r.rate).toFixed(6)}</td>
                  <td className="py-2 font-mono text-slate-600">{r.effective_date}</td>
                  <td className="py-2 text-slate-500">{r.source}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* MODAL: RECORD QUOTATION */}
      <Modal open={quoteModal} onClose={() => setQuoteModal(false)} title="Record Attorney Quotation">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setErrorMsg(null);
            try {
              await api.createQuotation({
                law_firm_id: Number(qForm.law_firm_id),
                attorney_id: qForm.attorney_id ? Number(qForm.attorney_id) : null,
                family_id: qForm.family_id ? Number(qForm.family_id) : null,
                application_id: qForm.application_id ? Number(qForm.application_id) : null,
                jurisdiction_code: qForm.jurisdiction_code,
                stage: qForm.stage,
                quote_reference: qForm.quote_reference || null,
                quote_date: qForm.quote_date,
                valid_until: qForm.valid_until || null,
                currency: qForm.currency,
                fx_rate_to_usd: qForm.fx_rate_to_usd ? Number(qForm.fx_rate_to_usd) : null,
                source_document_id: qForm.source_document_id ? Number(qForm.source_document_id) : null,
                notes: qForm.notes || null,
                line_items: qLines.map((l) => ({
                  application_id: l.application_id ? Number(l.application_id) : null,
                  fee_category: l.fee_category,
                  description: l.description,
                  amount_original: Number(l.amount_original),
                })),
              });
              setQuoteModal(false);
              setStatusMsg("Quotation recorded with historical FX rate.");
              await loadAll();
            } catch (err: any) {
              setErrorMsg(err.message || "Failed to create quotation");
            }
          }}
          className="space-y-3 text-xs"
        >
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700">Law Firm</label>
              <select
                value={qForm.law_firm_id}
                onChange={(e) => setQForm({ ...qForm, law_firm_id: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              >
                {firms.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-medium text-slate-700">Attorney (optional)</label>
              <select
                value={qForm.attorney_id}
                onChange={(e) => setQForm({ ...qForm, attorney_id: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              >
                <option value="">Unassigned</option>
                {attorneys.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.full_name} ({a.law_firm_name})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-medium text-slate-700">Jurisdiction</label>
              <select
                value={qForm.jurisdiction_code}
                onChange={(e) => setQForm({ ...qForm, jurisdiction_code: e.target.value })}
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
              <label className="block font-medium text-slate-700">Patent Family</label>
              <select
                value={qForm.family_id}
                onChange={(e) => setQForm({ ...qForm, family_id: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              >
                <option value="">None</option>
                {families.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.internal_ref} — {f.short_name || f.title}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-medium text-slate-700">Quote Reference</label>
              <input
                type="text"
                value={qForm.quote_reference}
                onChange={(e) => setQForm({ ...qForm, quote_reference: e.target.value })}
                placeholder="e.g., EB-Q-2026-105"
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700">Stage</label>
              <input
                type="text"
                value={qForm.stage}
                onChange={(e) => setQForm({ ...qForm, stage: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700">Quote Date</label>
              <input
                type="date"
                value={qForm.quote_date}
                onChange={(e) => setQForm({ ...qForm, quote_date: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block font-medium text-slate-700">Currency</label>
                <input
                  type="text"
                  value={qForm.currency}
                  onChange={(e) => setQForm({ ...qForm, currency: e.target.value.toUpperCase() })}
                  required
                  className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
                />
              </div>
              <div>
                <label className="block font-medium text-slate-700">FX to USD (opt.)</label>
                <input
                  type="number"
                  step="0.000001"
                  value={qForm.fx_rate_to_usd}
                  onChange={(e) => setQForm({ ...qForm, fx_rate_to_usd: e.target.value })}
                  placeholder="Auto"
                  className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
                />
              </div>
            </div>
          </div>

          <div>
            <label className="block font-medium text-slate-700">
              Link Existing Document in Local Vault (no duplicate copy created)
            </label>
            <select
              value={qForm.source_document_id}
              onChange={(e) => setQForm({ ...qForm, source_document_id: e.target.value })}
              className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
            >
              <option value="">No source document linked</option>
              {documents.map((d) => (
                <option key={d.id} value={d.id}>
                  #{d.id} [{d.document_type}] {d.title} ({d.original_filename})
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-slate-800">Quotation Line Items</span>
              <button
                type="button"
                onClick={() =>
                  setQLines([...qLines, { application_id: "", fee_category: "official_fee", description: "", amount_original: "0" }])
                }
                className="rounded border border-slate-300 bg-white px-2 py-0.5 text-[11px] font-medium"
              >
                + Add Line
              </button>
            </div>
            {qLines.map((li, idx) => (
              <div key={idx} className="grid grid-cols-12 items-center gap-1.5">
                <select
                  value={li.application_id}
                  onChange={(e) => {
                    const copy = [...qLines];
                    copy[idx].application_id = e.target.value;
                    setQLines(copy);
                  }}
                  className="col-span-4 rounded border border-slate-300 bg-white px-2 py-1 text-[11px]"
                >
                  <option value="">Family / General</option>
                  {applications.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.family_internal_ref} · [{a.jurisdiction_code}] {a.application_number}
                    </option>
                  ))}
                </select>
                <input
                  type="text"
                  placeholder="Description"
                  value={li.description}
                  onChange={(e) => {
                    const copy = [...qLines];
                    copy[idx].description = e.target.value;
                    setQLines(copy);
                  }}
                  required
                  className="col-span-5 rounded border border-slate-300 bg-white px-2 py-1 text-[11px]"
                />
                <input
                  type="number"
                  step="0.01"
                  value={li.amount_original}
                  onChange={(e) => {
                    const copy = [...qLines];
                    copy[idx].amount_original = e.target.value;
                    setQLines(copy);
                  }}
                  required
                  className="col-span-2 rounded border border-slate-300 bg-white px-2 py-1 font-mono text-[11px]"
                />
                {qLines.length > 1 && (
                  <button
                    type="button"
                    onClick={() => setQLines(qLines.filter((_, i) => i !== idx))}
                    className="col-span-1 text-rose-600"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            ))}
          </div>

          <div className="flex justify-end gap-2 pt-1">
            <button type="button" onClick={() => setQuoteModal(false)} className="rounded-lg border px-3 py-1.5">
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 font-semibold text-white">
              Save Quotation
            </button>
          </div>
        </form>
      </Modal>

      {/* MODAL: COST APPROVAL */}
      <Modal open={approvalModal} onClose={() => setApprovalModal(false)} title="Record Internal Cost Approval">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setErrorMsg(null);
            try {
              await api.createCostApproval({
                quotation_id: caForm.quotation_id ? Number(caForm.quotation_id) : null,
                law_firm_id: Number(caForm.law_firm_id),
                attorney_id: caForm.attorney_id ? Number(caForm.attorney_id) : null,
                family_id: caForm.family_id ? Number(caForm.family_id) : null,
                approval_date: caForm.approval_date,
                description: caForm.description,
                currency: caForm.currency,
                fx_rate_to_usd: caForm.fx_rate_to_usd ? Number(caForm.fx_rate_to_usd) : null,
                source_document_id: caForm.source_document_id ? Number(caForm.source_document_id) : null,
                notes: caForm.notes || null,
                line_items: caLines.map((l) => ({
                  quotation_line_item_id: l.quotation_line_item_id ? Number(l.quotation_line_item_id) : null,
                  application_id: l.application_id ? Number(l.application_id) : null,
                  fee_category: l.fee_category,
                  stage: l.stage,
                  description: l.description,
                  approved_amount_original: Number(l.approved_amount_original),
                })),
              });
              setApprovalModal(false);
              setStatusMsg("Cost approval recorded without altering original quotation amounts.");
              setTab("approvals");
              await loadAll();
            } catch (err: any) {
              setErrorMsg(err.message || "Failed to save cost approval");
            }
          }}
          className="space-y-3 text-xs"
        >
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700">Approval Description</label>
              <input
                type="text"
                value={caForm.description}
                onChange={(e) => setCaForm({ ...caForm, description: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700">Approval Date</label>
              <input
                type="date"
                value={caForm.approval_date}
                onChange={(e) => setCaForm({ ...caForm, approval_date: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </div>
          </div>
          <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="font-semibold text-slate-800">Approved Line Items</div>
            {caLines.map((li, idx) => (
              <div key={idx} className="grid grid-cols-12 items-center gap-2">
                <span className="col-span-8 text-slate-700">{li.description}</span>
                <input
                  type="number"
                  step="0.01"
                  value={li.approved_amount_original}
                  onChange={(e) => {
                    const copy = [...caLines];
                    copy[idx].approved_amount_original = e.target.value;
                    setCaLines(copy);
                  }}
                  className="col-span-4 rounded border border-slate-300 bg-white px-2 py-1 font-mono"
                />
              </div>
            ))}
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setApprovalModal(false)} className="rounded-lg border px-3 py-1.5">
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 font-semibold text-white">
              Approve Budget
            </button>
          </div>
        </form>
      </Modal>

      {/* MODAL: RECORD MULTI-APPLICATION INVOICE */}
      <Modal
        open={invoiceModal}
        onClose={() => setInvoiceModal(false)}
        title="Record Attorney / Office Invoice"
        subtitle="Allocate a single invoice across multiple patent applications while preserving any linked quotation untouched."
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setErrorMsg(null);
            try {
              await api.createInvoice({
                law_firm_id: Number(invForm.law_firm_id),
                attorney_id: invForm.attorney_id ? Number(invForm.attorney_id) : null,
                quotation_id: invForm.quotation_id ? Number(invForm.quotation_id) : null,
                cost_approval_id: invForm.cost_approval_id ? Number(invForm.cost_approval_id) : null,
                invoice_number: invForm.invoice_number,
                invoice_date: invForm.invoice_date,
                due_date: invForm.due_date || null,
                currency: invForm.currency,
                fx_rate_to_usd: invForm.fx_rate_to_usd ? Number(invForm.fx_rate_to_usd) : null,
                tax_original: Number(invForm.tax_original || 0),
                source_document_id: invForm.source_document_id ? Number(invForm.source_document_id) : null,
                notes: invForm.notes || null,
                line_items: invLines.map((l) => ({
                  application_id: l.application_id ? Number(l.application_id) : null,
                  cost_approval_line_item_id: l.cost_approval_line_item_id ? Number(l.cost_approval_line_item_id) : null,
                  fee_category: l.fee_category,
                  stage: l.stage,
                  description: l.description,
                  amount_original: Number(l.amount_original),
                })),
              });
              setInvoiceModal(false);
              setStatusMsg("Invoice recorded and allocated across selected applications.");
              setTab("invoices");
              await loadAll();
            } catch (err: any) {
              setErrorMsg(err.message || "Failed to record invoice");
            }
          }}
          className="space-y-3 text-xs"
        >
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <div>
              <label className="block font-medium text-slate-700">Invoice Number</label>
              <input
                type="text"
                value={invForm.invoice_number}
                onChange={(e) => setInvForm({ ...invForm, invoice_number: e.target.value })}
                placeholder="INV-EB-2026-902"
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700">Law Firm</label>
              <select
                value={invForm.law_firm_id}
                onChange={(e) => setInvForm({ ...invForm, law_firm_id: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              >
                {firms.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-medium text-slate-700">Attorney</label>
              <select
                value={invForm.attorney_id}
                onChange={(e) => setInvForm({ ...invForm, attorney_id: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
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
              <label className="block font-medium text-slate-700">Invoice Date</label>
              <input
                type="date"
                value={invForm.invoice_date}
                onChange={(e) => setInvForm({ ...invForm, invoice_date: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700">Currency &amp; Historical FX</label>
              <div className="mt-1 grid grid-cols-2 gap-1.5">
                <input
                  type="text"
                  value={invForm.currency}
                  onChange={(e) => setInvForm({ ...invForm, currency: e.target.value.toUpperCase() })}
                  required
                  className="rounded-lg border border-slate-300 px-2 py-1.5 font-mono"
                />
                <input
                  type="number"
                  step="0.000001"
                  placeholder="FX"
                  value={invForm.fx_rate_to_usd}
                  onChange={(e) => setInvForm({ ...invForm, fx_rate_to_usd: e.target.value })}
                  className="rounded-lg border border-slate-300 px-2 py-1.5 font-mono"
                />
              </div>
            </div>
            <div>
              <label className="block font-medium text-slate-700">Linked Quotation (optional)</label>
              <select
                value={invForm.quotation_id}
                onChange={(e) => setInvForm({ ...invForm, quotation_id: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              >
                <option value="">None</option>
                {quotations.map((q) => (
                  <option key={q.id} value={q.id}>
                    {q.quote_reference || `#${q.id}`} ({fmtOrig(q.total_original, q.currency)})
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="block font-medium text-slate-700">
              Source Invoice PDF in Local Vault (no duplicate copy created)
            </label>
            <select
              value={invForm.source_document_id}
              onChange={(e) => setInvForm({ ...invForm, source_document_id: e.target.value })}
              className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
            >
              <option value="">No source document linked</option>
              {documents.map((d) => (
                <option key={d.id} value={d.id}>
                  #{d.id} [{d.document_type}] {d.title} ({d.original_filename})
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-slate-800">Multi-Application Cost Allocations</span>
              <button
                type="button"
                onClick={() =>
                  setInvLines([
                    ...invLines,
                    {
                      application_id: applications.length > 0 ? String(applications[0].id) : "",
                      cost_approval_line_item_id: "",
                      fee_category: "attorney_fee",
                      stage: "Prosecution",
                      description: "",
                      amount_original: "0",
                    },
                  ])
                }
                className="rounded border border-slate-300 bg-white px-2 py-0.5 text-[11px] font-medium"
              >
                + Split to Another App
              </button>
            </div>
            {invLines.map((li, idx) => (
              <div key={idx} className="grid grid-cols-12 items-center gap-1.5">
                <select
                  value={li.application_id}
                  onChange={(e) => {
                    const copy = [...invLines];
                    copy[idx].application_id = e.target.value;
                    setInvLines(copy);
                  }}
                  className="col-span-4 rounded border border-slate-300 bg-white px-2 py-1 text-[11px]"
                >
                  <option value="">General / Unassigned</option>
                  {applications.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.family_internal_ref} · [{a.jurisdiction_code}] {a.application_number}
                    </option>
                  ))}
                </select>
                <select
                  value={li.fee_category}
                  onChange={(e) => {
                    const copy = [...invLines];
                    copy[idx].fee_category = e.target.value;
                    setInvLines(copy);
                  }}
                  className="col-span-2 rounded border border-slate-300 bg-white px-1.5 py-1 text-[11px]"
                >
                  <option value="official_fee">Official Fee</option>
                  <option value="attorney_fee">Attorney Fee</option>
                  <option value="translation_fee">Translation</option>
                  <option value="annuity">Annuity</option>
                </select>
                <input
                  type="text"
                  placeholder="Line description"
                  value={li.description}
                  onChange={(e) => {
                    const copy = [...invLines];
                    copy[idx].description = e.target.value;
                    setInvLines(copy);
                  }}
                  required
                  className="col-span-3 rounded border border-slate-300 bg-white px-2 py-1 text-[11px]"
                />
                <input
                  type="number"
                  step="0.01"
                  value={li.amount_original}
                  onChange={(e) => {
                    const copy = [...invLines];
                    copy[idx].amount_original = e.target.value;
                    setInvLines(copy);
                  }}
                  required
                  className="col-span-2 rounded border border-slate-300 bg-white px-2 py-1 font-mono text-[11px]"
                />
                {invLines.length > 1 && (
                  <button
                    type="button"
                    onClick={() => setInvLines(invLines.filter((_, i) => i !== idx))}
                    className="col-span-1 text-rose-600"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            ))}
          </div>

          <div className="flex justify-end gap-2 pt-1">
            <button type="button" onClick={() => setInvoiceModal(false)} className="rounded-lg border px-3 py-1.5">
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 font-semibold text-white">
              Save Multi-App Invoice
            </button>
          </div>
        </form>
      </Modal>

      {/* MODAL: RECORD PAYMENT (SUPPORTS PARTIAL PAYMENTS) */}
      <Modal
        open={paymentModal}
        onClose={() => setPaymentModal(false)}
        title="Record Settlement / Partial Payment"
        subtitle="Preserves actual payment FX rate, bank fees, payment date, and remaining invoice balance."
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setErrorMsg(null);
            try {
              await api.createPayment({
                payment_date: payForm.payment_date,
                payment_method: payForm.payment_method,
                currency_paid: payForm.currency_paid,
                amount_paid_original: Number(payForm.amount_paid_original),
                actual_fx_rate_to_usd: payForm.actual_fx_rate_to_usd ? Number(payForm.actual_fx_rate_to_usd) : null,
                bank_fee_usd: Number(payForm.bank_fee_usd || 0),
                reference_number: payForm.reference_number || null,
                receipt_document_id: payForm.receipt_document_id ? Number(payForm.receipt_document_id) : null,
                notes: payForm.notes || null,
                allocations: [
                  {
                    invoice_id: Number(payForm.invoice_id),
                    allocated_original: Number(payForm.allocated_original),
                  },
                ],
              });
              setPaymentModal(false);
              setStatusMsg("Payment settled and invoice outstanding balance updated.");
              await loadAll();
            } catch (err: any) {
              setErrorMsg(err.message || "Payment failed");
            }
          }}
          className="space-y-3 text-xs"
        >
          <div>
            <label className="block font-medium text-slate-700">Target Invoice</label>
            <select
              value={payForm.invoice_id}
              onChange={(e) => {
                const inv = invoices.find((i) => String(i.id) === e.target.value);
                setPayForm({
                  ...payForm,
                  invoice_id: e.target.value,
                  currency_paid: inv ? inv.currency : payForm.currency_paid,
                  amount_paid_original: inv ? String(inv.outstanding_original) : payForm.amount_paid_original,
                  allocated_original: inv ? String(inv.outstanding_original) : payForm.allocated_original,
                  actual_fx_rate_to_usd: inv ? String(inv.fx_rate_to_usd) : payForm.actual_fx_rate_to_usd,
                });
              }}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
            >
              {invoices.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.invoice_number} ({i.law_firm_name}) — Remaining {fmtOrig(i.outstanding_original, i.currency)}
                </option>
              ))}
            </select>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700">Payment Date</label>
              <input
                type="date"
                value={payForm.payment_date}
                onChange={(e) => setPayForm({ ...payForm, payment_date: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700">Method</label>
              <select
                value={payForm.payment_method}
                onChange={(e) => setPayForm({ ...payForm, payment_method: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              >
                <option value="wire_transfer">Wire Transfer</option>
                <option value="ach">ACH</option>
                <option value="credit_card">Corporate Card</option>
              </select>
            </div>
            <div>
              <label className="block font-medium text-slate-700">Amount Paid ({payForm.currency_paid})</label>
              <input
                type="number"
                step="0.01"
                value={payForm.amount_paid_original}
                onChange={(e) =>
                  setPayForm({
                    ...payForm,
                    amount_paid_original: e.target.value,
                    allocated_original: e.target.value,
                  })
                }
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700">Actual FX to USD</label>
              <input
                type="number"
                step="0.000001"
                value={payForm.actual_fx_rate_to_usd}
                onChange={(e) => setPayForm({ ...payForm, actual_fx_rate_to_usd: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700">Bank / Wire Fee (USD)</label>
              <input
                type="number"
                step="0.01"
                value={payForm.bank_fee_usd}
                onChange={(e) => setPayForm({ ...payForm, bank_fee_usd: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700">Payment Reference</label>
              <input
                type="text"
                value={payForm.reference_number}
                onChange={(e) => setPayForm({ ...payForm, reference_number: e.target.value })}
                placeholder="WIRE-2026-009"
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
              />
            </div>
          </div>
          <div>
            <label className="block font-medium text-slate-700">
              Receipt Document in Local Vault (optional, no duplicate copy)
            </label>
            <select
              value={payForm.receipt_document_id}
              onChange={(e) => setPayForm({ ...payForm, receipt_document_id: e.target.value })}
              className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
            >
              <option value="">None</option>
              {documents.map((d) => (
                <option key={d.id} value={d.id}>
                  #{d.id} [{d.document_type}] {d.title}
                </option>
              ))}
            </select>
          </div>
          <div className="flex justify-end gap-2 pt-1">
            <button type="button" onClick={() => setPaymentModal(false)} className="rounded-lg border px-3 py-1.5">
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 font-semibold text-white">
              Settle Payment
            </button>
          </div>
        </form>
      </Modal>

      {/* MODAL: ADD FX RATE */}
      <Modal open={rateModal} onClose={() => setRateModal(false)} title="Add Historical Exchange Rate (to USD)">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            await api.createExchangeRate({
              ...fxForm,
              from_currency: fxForm.from_currency.toUpperCase(),
              rate: Number(fxForm.rate),
            });
            setRateModal(false);
            await loadAll();
          }}
          className="space-y-3 text-xs"
        >
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-700">Currency (e.g. EUR)</label>
              <input
                type="text"
                value={fxForm.from_currency}
                onChange={(e) => setFxForm({ ...fxForm, from_currency: e.target.value.toUpperCase() })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700">Rate to USD</label>
              <input
                type="number"
                step="0.000001"
                value={fxForm.rate}
                onChange={(e) => setFxForm({ ...fxForm, rate: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700">Effective Date</label>
              <input
                type="date"
                value={fxForm.effective_date}
                onChange={(e) => setFxForm({ ...fxForm, effective_date: e.target.value })}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-700">Source</label>
              <input
                type="text"
                value={fxForm.source}
                onChange={(e) => setFxForm({ ...fxForm, source: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setRateModal(false)} className="rounded-lg border px-3 py-1.5">
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 font-semibold text-white">
              Save FX Rate
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
