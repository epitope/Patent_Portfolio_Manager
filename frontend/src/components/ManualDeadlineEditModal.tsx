import React, { useEffect, useState } from "react";
import { Lock, AlertTriangle } from "lucide-react";
import { Modal } from "./Modal";
import { api } from "../api/client";
import { DeadlineItem } from "../types";

interface Props {
  deadline: DeadlineItem | null;
  onClose: () => void;
  onSaved: () => void;
}

export const ManualDeadlineEditModal: React.FC<Props> = ({ deadline, onClose, onSaved }) => {
  const [title, setTitle] = useState("");
  const [dueDate, setDueDate] = useState("");
  const [finalExtendedDate, setFinalExtendedDate] = useState("");
  const [classification, setClassification] = useState<string>("statutory_non_extendable");
  const [status, setStatus] = useState<string>("upcoming");
  const [reminderDays, setReminderDays] = useState<string>("90, 60, 30, 7");
  const [notes, setNotes] = useState("");
  const [reason, setReason] = useState("");
  const [changelog, setChangelog] = useState<any[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!deadline) return;
    setTitle(deadline.title);
    setDueDate(deadline.due_date);
    setFinalExtendedDate(deadline.final_extended_date || "");
    setClassification(deadline.classification);
    setStatus(deadline.status);
    setReminderDays(
      deadline.reminder_days && deadline.reminder_days.length > 0
        ? deadline.reminder_days.join(", ")
        : "90, 60, 30, 7"
    );
    setNotes(deadline.notes || "");
    setReason("");
    setError(null);
    api.getDeadlineChangelog(deadline.id).then(setChangelog).catch(() => setChangelog([]));
  }, [deadline]);

  if (!deadline) return null;

  const isVerified = deadline.verification_status === "verified";

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (reason.trim().length < 4) {
      setError("Please enter a clear reason (at least 4 characters) for auditing.");
      return;
    }
    setSaving(true);
    try {
      await api.manualEditDeadline(deadline.id, {
        reason: reason.trim(),
        title: title.trim(),
        due_date: dueDate,
        final_extended_date: finalExtendedDate || null,
        classification,
        status,
        reminder_days_json: reminderDays,
        notes,
      });
      onSaved();
      onClose();
    } catch (err: any) {
      setError(err.message || "Failed to update deadline");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={!!deadline}
      onClose={onClose}
      title={isVerified ? "Unlock & Manually Edit Verified Deadline" : "Edit Provisional Deadline"}
      subtitle={
        isVerified
          ? "SQLite protection active: edits require an explicit reason and are logged immutably."
          : "All manual modifications are logged to the deadline audit trail."
      }
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {isVerified && (
          <div className="flex items-start gap-2.5 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
            <Lock className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
            <div>
              <strong>Verified Deadline Protection:</strong> Automated rules and AI updates cannot modify this deadline. Submitting this form temporarily unlocks this row for this single transaction and records every field change.
            </div>
          </div>
        )}

        {error && (
          <div className="flex items-center gap-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700 ring-1 ring-rose-200">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <div>
          <label className="block text-xs font-medium text-slate-700">Deadline Title</label>
          <input
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            required
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm focus:border-teal-600 focus:outline-none"
          />
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-medium text-slate-700">Due Date</label>
            <input
              type="date"
              value={dueDate}
              onChange={(e) => setDueDate(e.target.value)}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm focus:border-teal-600 focus:outline-none"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Final Extended Date (optional)</label>
            <input
              type="date"
              value={finalExtendedDate}
              onChange={(e) => setFinalExtendedDate(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm focus:border-teal-600 focus:outline-none"
            />
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-medium text-slate-700">Classification</label>
            <select
              value={classification}
              onChange={(e) => setClassification(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm focus:border-teal-600 focus:outline-none"
            >
              <option value="statutory_non_extendable">Statutory · Non-Extendable</option>
              <option value="statutory_extendable">Statutory · Extendable</option>
              <option value="annuity">Annuity / Renewal</option>
              <option value="internal_reminder">Internal Reminder</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Status</label>
            <select
              value={status}
              onChange={(e) => setStatus(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm focus:border-teal-600 focus:outline-none"
            >
              <option value="upcoming">Upcoming</option>
              <option value="completed">Completed</option>
              <option value="waived">Waived</option>
              <option value="missed">Missed</option>
            </select>
          </div>
        </div>

        {deadline.rule_snapshot && (
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
            <strong>Historical Rule Used:</strong>{" "}
            <span className="font-mono text-teal-800">{deadline.rule_snapshot.rule_code}</span> ·{" "}
            {deadline.rule_snapshot.period_value} {deadline.rule_snapshot.period_unit} (Effective{" "}
            {deadline.rule_snapshot.effective_from} → {deadline.rule_snapshot.effective_to || "Present"})
            {deadline.rule_snapshot.is_historical && " · Historical Version Preserved"}
          </div>
        )}

        <div>
          <label className="block text-xs font-medium text-slate-700">
            Reminder Lead Days Before Due Date (comma-separated, e.g. 90, 60, 30, 7)
          </label>
          <input
            type="text"
            value={reminderDays}
            onChange={(e) => setReminderDays(e.target.value)}
            placeholder="90, 60, 30, 7"
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 font-mono text-xs focus:border-teal-600 focus:outline-none"
          />
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-700">Notes</label>
          <textarea
            rows={2}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm focus:border-teal-600 focus:outline-none"
          />
        </div>

        <div>
          <label className="block text-xs font-semibold text-slate-800">
            Audit Reason for Manual Change <span className="text-rose-600">*</span>
          </label>
          <input
            type="text"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="e.g., Confirmed corrected USPTO mailing date from official notice"
            required
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm focus:border-teal-600 focus:outline-none"
          />
        </div>

        {changelog.length > 0 && (
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="mb-1.5 text-xs font-semibold text-slate-700">Recent Audit Log</div>
            <div className="max-h-28 space-y-1 overflow-y-auto text-[11px] text-slate-600">
              {changelog.map((c) => (
                <div key={c.id} className="flex justify-between gap-2 border-b border-slate-200/70 pb-1 last:border-none">
                  <span>
                    <strong className="text-slate-800">{c.field_name}</strong>: {c.old_value ?? "∅"} → {c.new_value ?? "∅"}{" "}
                    <span className="text-slate-500">({c.reason})</span>
                  </span>
                  <span className="shrink-0 font-mono text-[10px] text-slate-400">
                    {c.changed_at.slice(0, 10)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-300 px-4 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={saving}
            className="rounded-lg bg-teal-700 px-4 py-1.5 text-sm font-medium text-white hover:bg-teal-800 disabled:opacity-50"
          >
            {saving ? "Saving..." : isVerified ? "Unlock, Save & Re-Lock" : "Save Changes"}
          </button>
        </div>
      </form>
    </Modal>
  );
};
