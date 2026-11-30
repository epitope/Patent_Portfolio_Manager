import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  Ban,
  CalendarCheck,
  CheckCircle2,
  Eye,
  KeyRound,
  Lock,
  PowerOff,
  RefreshCw,
  Shield,
  ShieldAlert,
  WifiOff,
} from "lucide-react";
import { api } from "../../api/client";
import { ClassificationBadge, VerificationBadge } from "../../components/Badges";
import {
  CalendarAuditLogItem,
  CalendarConnectionStatus,
  CalendarPreviewDeadline,
  OutboundNetworkAuditReport,
} from "../../types";

interface Props {
  onOpenApplication: (appId: number) => void;
  onHealthChanged: () => void;
  authNotice?: { type: "success" | "error"; text: string } | null;
  portWarning?: string | null;
}

export const CalendarSyncPage: React.FC<Props> = ({
  onOpenApplication,
  onHealthChanged,
  authNotice,
  portWarning,
}) => {
  const [conn, setConn] = useState<CalendarConnectionStatus | null>(null);
  const [deadlines, setDeadlines] = useState<CalendarPreviewDeadline[]>([]);
  const [auditLogs, setAuditLogs] = useState<CalendarAuditLogItem[]>([]);
  const [networkAudit, setNetworkAudit] = useState<OutboundNetworkAuditReport | null>(null);
  const [selectedInspectId, setSelectedInspectId] = useState<number | null>(null);

  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [calendarId, setCalendarId] = useState("primary");
  const [explicitConsent, setExplicitConsent] = useState(false);

  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [lastSyncResult, setLastSyncResult] = useState<any>(null);

  const load = async () => {
    const [prevRes, logsRes, netRes] = await Promise.all([
      api.getCalendarPreview(),
      api.getCalendarAuditLog(30),
      api.getNetworkAudit(),
    ]);
    setConn(prevRes.connection);
    setDeadlines(prevRes.deadlines);
    setAuditLogs(logsRes);
    setNetworkAudit(netRes);
    if (prevRes.connection.client_id && !clientId) {
      setClientId(prevRes.connection.client_id);
    }
    if (prevRes.connection.calendar_id) {
      setCalendarId(prevRes.connection.calendar_id);
    }
    setSelectedInspectId((prev) => {
      if (prev && prevRes.deadlines.some((d: CalendarPreviewDeadline) => d.deadline_id === prev)) {
        return prev;
      }
      const firstSelected = prevRes.deadlines.find(
        (d: CalendarPreviewDeadline) => d.gcal_sync_enabled && d.outbound_events.length > 0
      );
      return firstSelected?.deadline_id ?? prevRes.deadlines[0]?.deadline_id ?? null;
    });
  };

  useEffect(() => {
    load().catch((err) => setErrorMsg(err.message || "Failed to load calendar status"));
  }, []);

  useEffect(() => {
    if (authNotice) {
      if (authNotice.type === "success") setStatusMsg(authNotice.text);
      else setErrorMsg(authNotice.text);
    }
  }, [authNotice]);

  if (!conn) {
    return <div className="p-8 text-sm text-slate-500">Loading Google Calendar sync state...</div>;
  }

  const handleStartAuth = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const redirectUri = `${window.location.origin}/api/calendar/auth/callback`;
      const res = await api.startCalendarAuth({
        client_id: clientId,
        client_secret: clientSecret || undefined,
        redirect_uri: redirectUri,
        calendar_id: calendarId || "primary",
        explicit_user_consent: explicitConsent,
      });
      window.location.assign(res.authorization_url);
    } catch (err: any) {
      setErrorMsg(err.message || "Failed to initiate Google Calendar authorization");
    }
  };

  const handleToggleSetting = async (field: string, value: boolean) => {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      await api.updateCalendarSettings({ [field]: value });
      await load();
      onHealthChanged();
      setStatusMsg(`Updated calendar privacy/sync setting (${field}).`);
    } catch (err: any) {
      setErrorMsg(err.message || "Setting update failed");
    }
  };

  const handleToggleDeadline = async (dl: CalendarPreviewDeadline) => {
    setErrorMsg(null);
    try {
      await api.updateCalendarDeadlineSelection([dl.deadline_id], !dl.gcal_sync_enabled);
      await load();
      setSelectedInspectId(dl.deadline_id);
    } catch (err: any) {
      setErrorMsg(err.message || "Could not update deadline selection");
    }
  };

  const handleSyncNow = async () => {
    setErrorMsg(null);
    setStatusMsg(null);
    setSyncing(true);
    try {
      const res = await api.syncCalendar();
      setLastSyncResult(res);
      setStatusMsg(
        `Sync complete: ${res.created} created, ${res.updated} updated, ${res.deleted} deleted, ${res.unchanged} unchanged` +
          (res.skipped_provisional ? `, ${res.skipped_provisional} provisional blocked` : "") +
          (res.skipped_privacy_check ? `, ${res.skipped_privacy_check} privacy blocked` : "") +
          "."
      );
      await load();
      onHealthChanged();
    } catch (err: any) {
      setErrorMsg(err.message || "Calendar sync failed");
      await load().catch(() => {});
      onHealthChanged();
    } finally {
      setSyncing(false);
    }
  };

  const handleDisconnect = async () => {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      await api.disconnectCalendar();
      setExplicitConsent(false);
      setLastSyncResult(null);
      await load();
      onHealthChanged();
      setStatusMsg(
        "Google Calendar disconnected and synchronization stopped. All local deadlines and audit history are preserved."
      );
    } catch (err: any) {
      setErrorMsg(err.message || "Disconnect failed");
    }
  };

  const inspected = deadlines.find((d) => d.deadline_id === selectedInspectId) || null;
  const isConnected = conn.connection_status === "connected" || conn.connection_status === "network_error";

  const statusBadgeClass =
    conn.connection_status === "connected" && conn.is_enabled
      ? "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200"
      : conn.connection_status === "revoked_or_expired"
      ? "bg-rose-50 text-rose-800 ring-1 ring-rose-300"
      : conn.connection_status === "network_error"
      ? "bg-amber-50 text-amber-800 ring-1 ring-amber-300"
      : "bg-slate-100 text-slate-700 ring-1 ring-slate-200";

  const statusLabel =
    conn.connection_status === "connected" && conn.is_enabled
      ? "Connected · Sync Enabled"
      : conn.connection_status === "connected"
      ? "Connected · Sync Paused"
      : conn.connection_status === "pending_auth"
      ? "Awaiting Google Consent"
      : conn.connection_status === "revoked_or_expired"
      ? "Authorization Revoked / Expired"
      : conn.connection_status === "network_error"
      ? "Network Error (Local Preserved)"
      : "Disabled · Local Only";

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">
            Google Calendar Integration &amp; Privacy Controls
          </h1>
          <p className="text-sm text-slate-500">
            Disabled by default. Requires explicit OAuth 2.0 authorization and transmits only strictly minimized reminder fields.
          </p>
        </div>
        <span className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${statusBadgeClass}`}>
          {conn.connection_status === "revoked_or_expired" ? (
            <ShieldAlert className="h-3.5 w-3.5" />
          ) : conn.connection_status === "network_error" ? (
            <WifiOff className="h-3.5 w-3.5" />
          ) : (
            <CalendarCheck className="h-3.5 w-3.5" />
          )}
          {statusLabel}
        </span>
      </div>

      {portWarning && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs font-medium text-amber-950"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
          <span>{portWarning}</span>
        </div>
      )}

      {statusMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-900">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-700" />
          <span>{statusMsg}</span>
        </div>
      )}

      {(errorMsg || conn.last_error_message) && (
        <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-700" />
          <span>{errorMsg || conn.last_error_message}</span>
        </div>
      )}

      {/* Top Grid: Connection / Authorization + Data Minimization Policy */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* Connection & OAuth Card */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <div className="rounded-lg bg-teal-50 p-2 text-teal-700">
                <KeyRound className="h-5 w-5" />
              </div>
              <div>
                <h2 className="text-sm font-semibold text-slate-900">Account Authorization &amp; Sync Control</h2>
                <p className="text-xs text-slate-500">
                  OAuth 2.0 PKCE · Credentials stored locally (0600), excluded from backups
                </p>
              </div>
            </div>
            {isConnected && (
              <button
                onClick={handleDisconnect}
                className="inline-flex items-center gap-1 rounded-lg border border-rose-300 bg-rose-50 px-2.5 py-1.5 text-xs font-semibold text-rose-800 hover:bg-rose-100"
              >
                <PowerOff className="h-3.5 w-3.5" /> Disconnect Account
              </button>
            )}
          </div>

          {isConnected ? (
            <div className="mt-4 space-y-4">
              <div className="rounded-lg bg-slate-50 p-3 text-xs space-y-1.5">
                <div className="flex justify-between">
                  <span className="text-slate-500">Connected Account:</span>
                  <strong className="text-slate-800">{conn.account_label || "Authorized Account"}</strong>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-500">Target Calendar ID:</span>
                  <strong className="font-mono text-slate-800">{conn.calendar_id}</strong>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-500">Active Remote Events:</span>
                  <strong className="text-slate-800">{conn.synced_event_count}</strong>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-500">Last Sync:</span>
                  <span className="font-mono text-[11px] text-slate-700">
                    {conn.last_sync_at ? conn.last_sync_at.slice(0, 19).replace("T", " ") : "Never synced yet"}
                    {conn.last_sync_status ? ` (${conn.last_sync_status})` : ""}
                  </span>
                </div>
                <div className="text-[10px] font-mono text-slate-400 break-all">
                  Token file ({conn.token_file_mode || "—"}): {conn.token_storage_path}
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 p-3">
                <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-semibold text-slate-800">
                  <input
                    type="checkbox"
                    checked={conn.is_enabled}
                    onChange={(e) => handleToggleSetting("is_enabled", e.target.checked)}
                  />
                  Synchronization Enabled
                </label>

                <button
                  onClick={handleSyncNow}
                  disabled={!conn.is_enabled || syncing}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-50"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
                  {syncing ? "Synchronizing..." : "Sync Selected Deadlines Now"}
                </button>
              </div>

              {lastSyncResult && (
                <div className="grid grid-cols-3 gap-2 text-center text-[11px] sm:grid-cols-6">
                  {[
                    { k: "Created", v: lastSyncResult.created },
                    { k: "Updated", v: lastSyncResult.updated },
                    { k: "Deleted", v: lastSyncResult.deleted },
                    { k: "Unchanged", v: lastSyncResult.unchanged },
                    { k: "Prov. Blocked", v: lastSyncResult.skipped_provisional },
                    { k: "Privacy Blocked", v: lastSyncResult.skipped_privacy_check ?? 0 },
                  ].map((s) => (
                    <div key={s.k} className="rounded-lg border border-slate-200 bg-slate-50 py-1.5">
                      <div className="font-bold text-slate-900">{s.v}</div>
                      <div className="text-[10px] text-slate-500">{s.k}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <form onSubmit={handleStartAuth} className="mt-4 space-y-3">
              {conn.connection_status === "revoked_or_expired" && (
                <div className="rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-xs text-amber-900">
                  Your Google authorization was revoked or expired. Local deadlines were untouched. Re-authorize below to reconnect without creating duplicate events.
                </div>
              )}
              <div>
                <label className="block text-xs font-medium text-slate-700">Google OAuth Client ID *</label>
                <input
                  type="text"
                  value={clientId}
                  onChange={(e) => setClientId(e.target.value)}
                  placeholder="your-desktop-client-id.apps.googleusercontent.com"
                  required
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 font-mono text-xs"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-700">
                    Client Secret (Optional PKCE)
                  </label>
                  <input
                    type="password"
                    value={clientSecret}
                    onChange={(e) => setClientSecret(e.target.value)}
                    placeholder="Optional for Desktop PKCE"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 font-mono text-xs"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Target Calendar ID</label>
                  <input
                    type="text"
                    value={calendarId}
                    onChange={(e) => setCalendarId(e.target.value)}
                    required
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 font-mono text-xs"
                  />
                </div>
              </div>
              <label className="flex items-start gap-2 rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs text-slate-700">
                <input
                  type="checkbox"
                  checked={explicitConsent}
                  onChange={(e) => setExplicitConsent(e.target.checked)}
                  className="mt-0.5"
                />
                <span>
                  I explicitly authorize connecting my Google account (minimal scope{" "}
                  <code>calendar.events</code>) to sync only selected deadline reminders.
                </span>
              </label>
              <button
                type="submit"
                disabled={!explicitConsent || clientId.trim().length < 4}
                className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-50"
              >
                <KeyRound className="h-3.5 w-3.5" /> Authorize Google Calendar
              </button>
            </form>
          )}
        </div>

        {/* Privacy & Field Disclosure Policy Card */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center gap-2">
            <div className="rounded-lg bg-emerald-50 p-2 text-emerald-700">
              <Shield className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Data Minimization &amp; Disclosure Policy
              </h2>
              <p className="text-xs text-slate-500">
                All sensitive fields are redacted or blocked by default unless explicitly opted in.
              </p>
            </div>
          </div>

          <div className="mt-4 space-y-2 text-xs">
            {[
              {
                key: "allow_provisional_sync",
                val: conn.allow_provisional_sync,
                title: "Allow Provisional / AI-Extracted Deadlines",
                desc: "OFF by default. When enabled, unverified/AI dates are prefixed [PROVISIONAL - UNVERIFIED].",
              },
              {
                key: "include_deadline_title",
                val: conn.include_deadline_title,
                title: "Include Deadline Action Title",
                desc: "Redacted by default (only DL#ref, family ref, jurisdiction & statutory tag sent).",
              },
              {
                key: "include_application_number",
                val: conn.include_application_number,
                title: "Include Patent Application Number",
                desc: "Redacted by default. Enable only if you authorize sending filing numbers to Google.",
              },
              {
                key: "include_patent_title",
                val: conn.include_patent_title,
                title: "Include Invention / Patent Title",
                desc: "Redacted by default. Keep OFF for unpublished inventions.",
              },
              {
                key: "create_advance_reminder_events",
                val: conn.create_advance_reminder_events,
                title: "Create Advance Alert Events (>28 days before due date)",
                desc: "Creates additional sanitized reminder events for 90d/60d/30d schedules.",
              },
            ].map((opt) => (
              <label
                key={opt.key}
                className="flex cursor-pointer items-start justify-between gap-3 rounded-lg border border-slate-200 p-2.5 hover:bg-slate-50"
              >
                <div>
                  <div className="font-semibold text-slate-800">{opt.title}</div>
                  <div className="text-[11px] text-slate-500">{opt.desc}</div>
                </div>
                <input
                  type="checkbox"
                  checked={opt.val}
                  onChange={(e) => handleToggleSetting(opt.key, e.target.checked)}
                  className="mt-1 shrink-0"
                />
              </label>
            ))}
          </div>

          <div className="mt-4 rounded-lg border border-rose-200 bg-rose-50/70 p-3 text-xs text-rose-950">
            <div className="flex items-center gap-1.5 font-semibold">
              <Ban className="h-3.5 w-3.5 text-rose-700" /> Always Blocked — Never Transmitted to Google
            </div>
            <div className="mt-1.5 flex flex-wrap gap-1.5 text-[11px]">
              {[
                "Patent PDFs & OCR Text",
                "Law Firms & Attorneys",
                "Quotations & Invoices (USD/FX)",
                "Private Deadline Notes",
                "Inventors & Ownership Entities",
              ].map((b) => (
                <span key={b} className="rounded bg-white px-2 py-0.5 font-medium text-rose-900 ring-1 ring-rose-200">
                  {b}
                </span>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Deadline Selection & Outbound Payload Inspector */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm xl:col-span-7">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Select Deadlines &amp; Reminders to Sync ({conn.selected_deadline_count} selected)
              </h2>
              <p className="text-xs text-slate-500">
                Only checked deadlines enter sync scope. Provisional dates remain blocked unless explicitly enabled.
              </p>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-[11px] uppercase tracking-wider text-slate-500">
                  <th className="py-2 pr-2">Sync</th>
                  <th className="py-2 pr-2">Due Date</th>
                  <th className="py-2 pr-2">Matter &amp; Local Item</th>
                  <th className="py-2 pr-2">Verification</th>
                  <th className="py-2 pr-2">State</th>
                  <th className="py-2 text-right">Preview</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {deadlines.map((dl) => (
                  <tr
                    key={dl.deadline_id}
                    className={
                      selectedInspectId === dl.deadline_id ? "bg-teal-50/40" : "hover:bg-slate-50"
                    }
                  >
                    <td className="py-2.5 pr-2">
                      <input
                        type="checkbox"
                        aria-label={`Select deadline ${dl.deadline_id} for calendar sync`}
                        checked={dl.gcal_sync_enabled}
                        onChange={() => handleToggleDeadline(dl)}
                      />
                    </td>
                    <td className="whitespace-nowrap py-2.5 pr-2 font-mono font-semibold text-slate-800">
                      {dl.due_date}
                      <div className="text-[10px] font-normal capitalize text-slate-500">{dl.status}</div>
                    </td>
                    <td className="py-2.5 pr-2">
                      <button
                        onClick={() => onOpenApplication(dl.application_id)}
                        className="font-semibold text-teal-800 hover:underline"
                      >
                        {dl.family_internal_ref} · {dl.jurisdiction_code}
                      </button>
                      <div className="text-slate-700">{dl.local_title}</div>
                      <div className="mt-0.5">
                        <ClassificationBadge classification={dl.classification} />
                      </div>
                    </td>
                    <td className="whitespace-nowrap py-2.5 pr-2">
                      <VerificationBadge status={dl.verification_status} sourceType={dl.source_type} />
                    </td>
                    <td className="whitespace-nowrap py-2.5 pr-2">
                      {dl.sync_state === "synced" ? (
                        <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700 ring-1 ring-emerald-200">
                          Synced
                        </span>
                      ) : dl.sync_state === "blocked_privacy_check" ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2 py-0.5 text-[10px] font-semibold text-rose-800 ring-1 ring-rose-200">
                          <ShieldAlert className="h-2.5 w-2.5" /> Blocked (Privacy)
                        </span>
                      ) : dl.sync_state === "blocked_provisional" ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-800 ring-1 ring-amber-200">
                          <Lock className="h-2.5 w-2.5" /> Blocked (Prov.)
                        </span>
                      ) : dl.sync_state.startsWith("pending") ? (
                        <span className="rounded-full bg-sky-50 px-2 py-0.5 text-[10px] font-semibold text-sky-700 ring-1 ring-sky-200">
                          {dl.sync_state.replace(/_/g, " ")}
                        </span>
                      ) : (
                        <span className="text-[11px] text-slate-400">{dl.sync_state.replace(/_/g, " ")}</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap py-2.5 text-right">
                      <button
                        onClick={() => setSelectedInspectId(dl.deadline_id)}
                        className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                      >
                        <Eye className="h-3 w-3" /> Inspect
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Outbound Payload Inspector */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm xl:col-span-5">
          <div className="flex items-center gap-2">
            <Eye className="h-4 w-4 text-teal-700" />
            <h2 className="text-sm font-semibold text-slate-900">Exact Outbound Payload Preview</h2>
          </div>
          <p className="mt-0.5 text-xs text-slate-500">
            Verify the exact JSON fields permitted to leave your Mac for the selected item before syncing.
          </p>

          {!inspected ? (
            <div className="mt-4 rounded-lg bg-slate-50 p-4 text-xs text-slate-500">
              Select a deadline row to inspect its sanitized Google Calendar payload.
            </div>
          ) : inspected.outbound_events.length === 0 ? (
            <div
              className={`mt-4 rounded-lg border p-4 text-xs ${
                inspected.eligibility === "blocked_privacy_check"
                  ? "border-rose-200 bg-rose-50 text-rose-950"
                  : "border-amber-200 bg-amber-50 text-amber-950"
              }`}
            >
              <div className="font-semibold">
                Nothing Transmitted ({inspected.eligibility.replace(/_/g, " ")})
              </div>
              <p className="mt-1">
                {inspected.eligibility === "blocked_privacy_check"
                  ? inspected.privacy_block_reason ||
                    "Blocked by local privacy check: unauthorized variable content detected."
                  : inspected.eligibility === "blocked_provisional"
                  ? "This deadline is provisional / unverified and provisional sync is OFF. Verify it first or explicitly allow provisional sync."
                  : inspected.eligibility === "inactive"
                  ? "Completed, cancelled/waived, or rejected deadlines are removed from Google Calendar rather than uploaded."
                  : "Check the Sync box for this deadline to preview and include its sanitized calendar payload."}
              </p>
            </div>
          ) : (
            <div className="mt-4 space-y-3">
              {inspected.outbound_events.map((ev) => (
                <div
                  key={ev.event_role}
                  className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs space-y-2"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[10px] font-semibold uppercase text-teal-800">
                      Role: {ev.event_role} · {ev.due_date}
                    </span>
                    <span className="font-mono text-[10px] text-slate-400">Hash {ev.payload_hash.slice(0, 10)}</span>
                  </div>
                  <div>
                    <div className="text-[10px] font-semibold uppercase text-slate-500">Summary</div>
                    <div className="mt-0.5 font-semibold text-slate-900">{ev.payload.summary}</div>
                  </div>
                  <div>
                    <div className="text-[10px] font-semibold uppercase text-slate-500">Description</div>
                    <pre className="mt-0.5 whitespace-pre-wrap rounded bg-white p-2 font-mono text-[11px] text-slate-700 ring-1 ring-slate-200">
                      {ev.payload.description}
                    </pre>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Bottom Grid: Calendar Sync Audit Log & Outbound Network Audit */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-900">Calendar Synchronization Audit Log</h2>
          <p className="text-xs text-slate-500">
            Local audit trail of authorizations, creations, updates, deletions, revocations, and disconnects.
          </p>
          <div className="mt-3 max-h-72 overflow-y-auto divide-y divide-slate-100 text-xs">
            {auditLogs.length === 0 ? (
              <div className="py-4 text-slate-400">No calendar sync events recorded yet.</div>
            ) : (
              auditLogs.map((log) => (
                <div key={log.id} className="py-2">
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-semibold text-slate-800">{log.action}</span>
                    <span className="font-mono text-[10px] text-slate-400">
                      {log.created_at.slice(0, 19).replace("T", " ")}
                    </span>
                  </div>
                  {log.detail && (
                    <div className="mt-0.5 truncate font-mono text-[10px] text-slate-500">
                      {JSON.stringify(log.detail)}
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        </div>

        {networkAudit && (
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="text-sm font-semibold text-slate-900">Outbound Network &amp; Privacy Audit</h2>
            <p className="text-xs text-slate-500">
              Complete inventory of every external destination the application can ever contact.
            </p>
            <div className="mt-3 flex flex-wrap gap-2 text-[11px]">
              <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 font-semibold text-emerald-700 ring-1 ring-emerald-200">
                Cloud AI: {networkAudit.cloud_ai_present ? "Present" : "None (Blocked)"}
              </span>
              <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 font-semibold text-emerald-700 ring-1 ring-emerald-200">
                Telemetry / Analytics: {networkAudit.telemetry_or_analytics_present ? "Present" : "None"}
              </span>
              <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 font-semibold text-emerald-700 ring-1 ring-emerald-200">
                External CDNs: {networkAudit.external_cdn_assets_present ? "Detected" : "None (100% Local Assets)"}
              </span>
            </div>
            <div className="mt-3 space-y-2 text-xs">
              {networkAudit.endpoints.map((ep) => (
                <div key={ep.id} className="rounded-lg border border-slate-200 bg-slate-50 p-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] font-semibold text-slate-800">{ep.endpoint}</span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                        ep.active ? "bg-teal-50 text-teal-800 ring-1 ring-teal-200" : "bg-slate-200 text-slate-600"
                      }`}
                    >
                      {ep.active ? "Authorized" : "Inactive"}
                    </span>
                  </div>
                  <div className="mt-0.5 text-[11px] text-slate-500">{ep.purpose}</div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
