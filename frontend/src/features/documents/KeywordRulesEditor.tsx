import React, { useEffect, useState } from "react";
import { Plus, RotateCcw, Save, Tags, Trash2 } from "lucide-react";
import { api } from "../../api/client";
import { DocumentKeywordRule } from "../../types";

interface Props {
  onSaved?: () => void;
  compact?: boolean;
}

interface EditableRuleRow {
  document_type: string;
  keywordsText: string;
}

export const KeywordRulesEditor: React.FC<Props> = ({ onSaved, compact = false }) => {
  const [rows, setRows] = useState<EditableRuleRow[]>([]);
  const [isCustom, setIsCustom] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadRules = async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await api.getDocumentKeywordRules();
      setRows(
        (res.rules || []).map((r: DocumentKeywordRule) => ({
          document_type: r.document_type,
          keywordsText: (r.keywords || []).join(", "),
        }))
      );
      setIsCustom(Boolean(res.is_custom));
    } catch (err: any) {
      setErrorMsg(err.message || "Failed to load keyword rules.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadRules();
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setStatusMsg(null);
    setErrorMsg(null);
    try {
      const cleaned = rows
        .map((r) => ({
          document_type: r.document_type.trim(),
          keywords: r.keywordsText
            .split(",")
            .map((k) => k.trim())
            .filter(Boolean),
        }))
        .filter((r) => r.document_type.length > 0);
      const res = await api.updateDocumentKeywordRules(cleaned);
      setRows(
        (res.rules || []).map((r: DocumentKeywordRule) => ({
          document_type: r.document_type,
          keywordsText: (r.keywords || []).join(", "),
        }))
      );
      setIsCustom(Boolean(res.is_custom));
      setStatusMsg("Document-type keyword rules saved.");
      if (onSaved) onSaved();
    } catch (err: any) {
      setErrorMsg(err.message || "Failed to save keyword rules.");
    } finally {
      setSaving(false);
    }
  };

  const handleReset = async () => {
    setSaving(true);
    setStatusMsg(null);
    setErrorMsg(null);
    try {
      const res = await api.resetDocumentKeywordRules();
      setRows(
        (res.rules || []).map((r: DocumentKeywordRule) => ({
          document_type: r.document_type,
          keywordsText: (r.keywords || []).join(", "),
        }))
      );
      setIsCustom(Boolean(res.is_custom));
      setStatusMsg("Restored default keyword rules.");
      if (onSaved) onSaved();
    } catch (err: any) {
      setErrorMsg(err.message || "Failed to reset keyword rules.");
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return <div className="text-xs text-slate-500">Loading document-type keyword rules...</div>;
  }

  return (
    <form onSubmit={handleSave} className="space-y-3">
      {!compact && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <Tags className="h-4 w-4 text-teal-700" />
              Document Type Auto-Guess Keywords
            </h3>
            <p className="text-xs text-slate-500">
              Matched case-insensitively in order (file name first, then folder path) when previewing a family folder import.
            </p>
          </div>
          <span
            className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
              isCustom ? "bg-teal-100 text-teal-800" : "bg-slate-100 text-slate-600"
            }`}
          >
            {isCustom ? "Custom Rules Active" : "Default Rules"}
          </span>
        </div>
      )}

      {statusMsg && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
          {statusMsg}
        </div>
      )}
      {errorMsg && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
          {errorMsg}
        </div>
      )}

      <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
        {rows.map((row, idx) => (
          <div
            key={idx}
            className="grid grid-cols-1 gap-2 rounded-lg border border-slate-200 bg-slate-50 p-2.5 sm:grid-cols-12"
          >
            <div className="sm:col-span-3">
              <label className="block text-[10px] font-semibold uppercase text-slate-500">
                Document Type
              </label>
              <input
                type="text"
                value={row.document_type}
                onChange={(e) => {
                  const next = [...rows];
                  next[idx] = { ...next[idx], document_type: e.target.value };
                  setRows(next);
                }}
                placeholder="e.g., Invoice"
                className="mt-0.5 w-full rounded border border-slate-300 bg-white px-2 py-1 text-xs font-medium"
              />
            </div>
            <div className="sm:col-span-8">
              <label className="block text-[10px] font-semibold uppercase text-slate-500">
                Comma-separated keywords
              </label>
              <input
                type="text"
                value={row.keywordsText}
                onChange={(e) => {
                  const next = [...rows];
                  next[idx] = { ...next[idx], keywordsText: e.target.value };
                  setRows(next);
                }}
                placeholder="invoice, inv_, billing, rechnung"
                className="mt-0.5 w-full rounded border border-slate-300 bg-white px-2 py-1 font-mono text-xs"
              />
            </div>
            <div className="flex items-end justify-end sm:col-span-1">
              <button
                type="button"
                onClick={() => setRows(rows.filter((_, i) => i !== idx))}
                title="Remove rule"
                className="rounded p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        ))}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setRows([...rows, { document_type: "", keywordsText: "" }])}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <Plus className="h-3.5 w-3.5" /> Add Type Rule
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={handleReset}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-40"
          >
            <RotateCcw className="h-3.5 w-3.5" /> Reset Defaults
          </button>
        </div>
        <button
          type="submit"
          disabled={saving}
          className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-40"
        >
          <Save className="h-3.5 w-3.5" /> {saving ? "Saving..." : "Save Keyword Rules"}
        </button>
      </div>
    </form>
  );
};
