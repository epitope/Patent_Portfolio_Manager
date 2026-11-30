import React from "react";
import { ShieldCheck, AlertTriangle, Clock, Lock, Sparkles, BookOpen, Bell } from "lucide-react";

export const ClassificationBadge: React.FC<{ classification: string }> = ({ classification }) => {
  switch (classification) {
    case "statutory_non_extendable":
      return (
        <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-700 ring-1 ring-rose-200">
          <AlertTriangle className="h-3 w-3" /> Statutory · Non-Extendable
        </span>
      );
    case "statutory_extendable":
      return (
        <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-800 ring-1 ring-amber-200">
          <Clock className="h-3 w-3" /> Statutory · Extendable
        </span>
      );
    case "annuity":
      return (
        <span className="inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-700 ring-1 ring-indigo-200">
          Annuity / Renewal
        </span>
      );
    case "internal_reminder":
      return (
        <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700 ring-1 ring-slate-200">
          <Bell className="h-3 w-3" /> Internal Reminder
        </span>
      );
    default:
      return (
        <span className="inline-flex items-center rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
          {classification}
        </span>
      );
  }
};

export const VerificationBadge: React.FC<{ status: string; sourceType?: string }> = ({ status, sourceType }) => {
  if (status === "verified") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700 ring-1 ring-emerald-200">
        <ShieldCheck className="h-3 w-3" /> Verified <Lock className="h-2.5 w-2.5 opacity-75" />
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-dashed border-amber-400 bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-800">
      {sourceType === "ai_extracted" ? <Sparkles className="h-3 w-3" /> : <BookOpen className="h-3 w-3" />}
      Provisional{sourceType === "ai_extracted" ? " (AI Draft)" : ""}
    </span>
  );
};

export const AppStatusBadge: React.FC<{ status: string }> = ({ status }) => {
  const styles: Record<string, string> = {
    granted: "bg-emerald-50 text-emerald-700 ring-emerald-200",
    allowed: "bg-teal-50 text-teal-700 ring-teal-200",
    under_examination: "bg-sky-50 text-sky-700 ring-sky-200",
    published: "bg-indigo-50 text-indigo-700 ring-indigo-200",
    filed: "bg-blue-50 text-blue-700 ring-blue-200",
    drafting: "bg-slate-100 text-slate-700 ring-slate-200",
    expired: "bg-stone-100 text-stone-600 ring-stone-200",
    abandoned: "bg-rose-50 text-rose-700 ring-rose-200",
  };
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium capitalize ring-1 ${
        styles[status] || "bg-slate-100 text-slate-700 ring-slate-200"
      }`}
    >
      {status.replace(/_/g, " ")}
    </span>
  );
};
