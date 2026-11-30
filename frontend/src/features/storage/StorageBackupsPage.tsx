import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  Archive,
  CheckCircle2,
  Database,
  FolderCheck,
  HardDrive,
  RefreshCw,
  RotateCcw,
  Shield,
  ShieldCheck,
} from "lucide-react";
import { api } from "../../api/client";
import { Modal } from "../../components/Modal";
import { KeywordRulesEditor } from "../documents/KeywordRulesEditor";
import {
  BackupRecord,
  BackupStorageTopology,
  BackupTestRestoreReport,
  OutboundNetworkAuditReport,
} from "../../types";

interface Props {
  onHealthChanged: () => void;
}

export const StorageBackupsPage: React.FC<Props> = ({ onHealthChanged }) => {
  const [storage, setStorage] = useState<any>(null);
  const [backups, setBackups] = useState<BackupRecord[]>([]);
  const [networkAudit, setNetworkAudit] = useState<OutboundNetworkAuditReport | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [dbRelocateModal, setDbRelocateModal] = useState(false);
  const [vaultConfigModal, setVaultConfigModal] = useState(false);
  const [newDbPath, setNewDbPath] = useState("");
  const [newVaultPath, setNewVaultPath] = useState("");
  const [vaultMode, setVaultMode] = useState<"reconnect" | "initialize_new">("reconnect");

  const [backupTargetDir, setBackupTargetDir] = useState("");
  const [secondaryDir, setSecondaryDir] = useState("");
  const [includeVault, setIncludeVault] = useState(true);
  const [creatingBackup, setCreatingBackup] = useState(false);
  const [verifyReport, setVerifyReport] = useState<any>(null);
  const [testRestoreReport, setTestRestoreReport] = useState<BackupTestRestoreReport | null>(null);
  const [testingRestorePath, setTestingRestorePath] = useState<string | null>(null);

  const load = async () => {
    const [st, bks, net] = await Promise.all([
      api.getStorageStatus(),
      api.getBackups(),
      api.getNetworkAudit(),
    ]);
    setStorage(st);
    setBackups(bks);
    setNetworkAudit(net);
    setNewDbPath(st.database_path);
    setNewVaultPath(st.vault_path);
    setBackupTargetDir(st.backup_dir);
  };

  useEffect(() => {
    load();
  }, []);

  if (!storage) return <div className="p-8 text-sm text-slate-500">Checking storage health...</div>;

  const { vault_health, database_integrity, database_disk, vault_disk } = storage;
  const topology: BackupStorageTopology | undefined = storage.backup_storage_topology;

  const handleCheckIntegrity = async () => {
    setErrorMessage(null);
    const res = await api.verifyDbIntegrity();
    setStorage((prev: any) => ({ ...prev, database_integrity: res }));
    setStatusMessage(
      res.ok
        ? `SQLite integrity verified (${res.journal_mode.toUpperCase()}, synchronous=FULL, foreign_keys=ON).`
        : "Database integrity check reported issues!"
    );
  };

  const handleRecheckVault = async () => {
    setErrorMessage(null);
    const res = await api.checkVault();
    setStorage((prev: any) => ({ ...prev, vault_health: res }));
    onHealthChanged();
    setStatusMessage(res.message);
  };

  const handleCreateBackup = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    setStatusMessage(null);
    setCreatingBackup(true);
    try {
      const res = await api.createBackup({
        target_dir: backupTargetDir,
        include_vault: includeVault,
        secondary_copy_dir: secondaryDir.trim() || null,
        notes: "Manual SHA-256 verified backup from Storage & Backups screen",
      });
      setStatusMessage(
        `Verified backup created: ${res.archive_path} (SHA-256: ${res.archive_sha256.slice(0, 16)}...)`
      );
      await load();
    } catch (err: any) {
      setErrorMessage(err.message || "Backup creation failed");
    } finally {
      setCreatingBackup(false);
    }
  };

  const handleVerifyArchive = async (archivePath: string) => {
    setErrorMessage(null);
    try {
      const rep = await api.verifyBackup(archivePath);
      setVerifyReport(rep);
    } catch (err: any) {
      setErrorMessage(err.message || "Verification failed");
    }
  };

  const handleTestRestore = async (archivePath: string) => {
    setErrorMessage(null);
    setStatusMessage(null);
    setTestingRestorePath(archivePath);
    try {
      const rep = await api.testRestoreBackup({ archive_path: archivePath });
      setTestRestoreReport(rep);
      setStatusMessage(
        rep.valid && rep.live_db_untouched
          ? `Isolated test restore PASSED (${rep.restored_files_checked} files, SQLite integrity OK, live DB untouched).`
          : "Isolated test restore reported integrity mismatches!"
      );
      await load();
    } catch (err: any) {
      setErrorMessage(err.message || "Isolated test restore failed");
    } finally {
      setTestingRestorePath(null);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Storage Architecture & Verified Backups</h1>
        <p className="text-sm text-slate-500">
          Live SQLite database and external Document Vault are configured independently. All backups are verified with SHA-256 checksums.
        </p>
      </div>

      {statusMessage && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-900">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-700" />
          <span>{statusMessage}</span>
        </div>
      )}

      {errorMessage && (
        <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-900">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-700" />
          <span>{errorMessage}</span>
        </div>
      )}

      {/* Independent Database & Document Vault Cards */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* Live SQLite Database (Internal SSD) */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <div className="rounded-lg bg-teal-50 p-2 text-teal-700">
                <Database className="h-5 w-5" />
              </div>
              <div>
                <h2 className="text-sm font-semibold text-slate-900">Live SQLite Database (Internal Mac SSD)</h2>
                <p className="text-xs text-slate-500">Always mounted · Crash-safe WAL + FULL sync</p>
              </div>
            </div>
            <span
              className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                database_integrity.ok ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700"
              }`}
            >
              {database_integrity.ok ? "Integrity OK" : "Check Needed"}
            </span>
          </div>

          <div className="mt-4 space-y-2 rounded-lg bg-slate-50 p-3 text-xs">
            <div>
              <span className="text-slate-500">Database File:</span>
              <div className="mt-0.5 break-all font-mono text-[11px] font-medium text-slate-800">
                {storage.database_path}
              </div>
            </div>
            <div className="flex flex-wrap gap-4 pt-1 text-[11px] text-slate-600">
              <span>
                Internal SSD Free: <strong>{database_disk.free_gb ?? "?"} GB</strong>
              </span>
              <span>
                Journal Mode: <strong className="uppercase">{database_integrity.journal_mode}</strong>
              </span>
              <span>
                Foreign Keys: <strong>{database_integrity.foreign_keys === 1 ? "ON" : "OFF"}</strong>
              </span>
              <span>
                Base Currency: <strong>{storage.base_currency}</strong>
              </span>
            </div>
          </div>

          <div className="mt-4 flex flex-wrap gap-2">
            <button
              onClick={handleCheckIntegrity}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <ShieldCheck className="h-3.5 w-3.5 text-teal-700" /> Run PRAGMA Integrity Check
            </button>
            <button
              onClick={() => setDbRelocateModal(true)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Change Database Path
            </button>
          </div>
        </div>

        {/* Document Vault (Configurable External SSD) */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <div
                className={`rounded-lg p-2 ${
                  vault_health.state === "online" ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-700"
                }`}
              >
                <FolderCheck className="h-5 w-5" />
              </div>
              <div>
                <h2 className="text-sm font-semibold text-slate-900">Patent Document Vault (External SSD)</h2>
                <p className="text-xs text-slate-500">Independent path · Sentinel ID verified</p>
              </div>
            </div>
            <span
              className={`rounded-full px-2.5 py-0.5 text-xs font-semibold capitalize ${
                vault_health.state === "online"
                  ? "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200"
                  : "bg-amber-50 text-amber-800 ring-1 ring-amber-200"
              }`}
            >
              {vault_health.state.replace(/_/g, " ")}
            </span>
          </div>

          <div className="mt-4 space-y-2 rounded-lg bg-slate-50 p-3 text-xs">
            <div>
              <span className="text-slate-500">Vault Path:</span>
              <div className="mt-0.5 break-all font-mono text-[11px] font-medium text-slate-800">
                {vault_health.vault_path}
              </div>
            </div>
            <div className="flex flex-wrap gap-4 pt-1 text-[11px] text-slate-600">
              <span>
                Volume Mounted: <strong>{vault_health.volume_mounted ? "Yes" : "No (Disconnected)"}</strong>
              </span>
              <span>
                External SSD Free: <strong>{vault_disk.free_gb !== null ? `${vault_disk.free_gb} GB` : "Offline"}</strong>
              </span>
              <span>
                Indexed Document Rows: <strong>{storage.document_records_in_db}</strong>
              </span>
            </div>
            <div className="pt-1 font-mono text-[10px] text-slate-400">
              Expected Vault ID: {vault_health.expected_vault_id || "None"}
            </div>
          </div>

          <div className="mt-4 flex flex-wrap gap-2">
            <button
              onClick={handleRecheckVault}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw className="h-3.5 w-3.5" /> Re-Check Vault Connection
            </button>
            <button
              onClick={() => setVaultConfigModal(true)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Change / Reconnect Vault Path
            </button>
          </div>
        </div>
      </div>

      {/* SHA-256 Verified Backups */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="mb-4 flex items-center gap-2.5">
          <Archive className="h-5 w-5 text-teal-700" />
          <div>
            <h2 className="text-sm font-semibold text-slate-900">SHA-256 Verified Backups &amp; Secondary Device Copy</h2>
            <p className="text-xs text-slate-500">
              Creates timestamped online SQLite + Document Vault archives in a dedicated backup folder, verifies every file's SHA-256 checksum, and supports isolated restore verification.
            </p>
          </div>
        </div>

        {topology && (
          <div
            className={`mb-4 rounded-lg border p-3.5 text-xs ${
              topology.single_drive_warning
                ? "border-amber-300 bg-amber-50/80 text-amber-950"
                : "border-emerald-200 bg-emerald-50 text-emerald-950"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-semibold">
                <AlertTriangle
                  className={`h-4 w-4 shrink-0 ${
                    topology.single_drive_warning ? "text-amber-700" : "text-emerald-700"
                  }`}
                />
                <span>
                  {topology.single_drive_warning
                    ? "Single Physical SSD Backup Notice (Same SSD as Vault & Project)"
                    : "Multi-Device Backup Redundancy Active"}
                </span>
              </div>
              <div className="flex flex-wrap gap-2 text-[11px]">
                <span className="rounded-full bg-white/90 px-2.5 py-0.5 font-semibold ring-1 ring-slate-200">
                  Dedicated Folder: {topology.backup_dedicated_folder_separate ? "Separate" : "Overlap Warning"}
                </span>
                <span
                  className={`rounded-full px-2.5 py-0.5 font-semibold ring-1 ${
                    topology.retention_healthy
                      ? "bg-emerald-100 text-emerald-900 ring-emerald-300"
                      : "bg-white text-amber-900 ring-amber-300"
                  }`}
                >
                  Recent Verified Backups: {topology.recent_verified_backup_count} preserved (rec. ≥{" "}
                  {topology.recommended_min_backups})
                </span>
              </div>
            </div>
            {topology.single_drive_warning && (
              <p className="mt-1.5 leading-relaxed">{topology.single_drive_warning}</p>
            )}
          </div>
        )}

        <form onSubmit={handleCreateBackup} className="grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-4 md:grid-cols-3">
          <div>
            <label className="block text-xs font-medium text-slate-700">Primary Backup Directory (External SSD)</label>
            <input
              type="text"
              value={backupTargetDir}
              onChange={(e) => setBackupTargetDir(e.target.value)}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-mono text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">
              Optional Copy to Another Storage Device
            </label>
            <input
              type="text"
              value={secondaryDir}
              onChange={(e) => setSecondaryDir(e.target.value)}
              placeholder="/Volumes/SecondDrive/Patent_Backups (optional)"
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-mono text-xs"
            />
          </div>
          <div className="flex flex-col justify-between gap-2">
            <label className="inline-flex items-center gap-2 pt-1 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={includeVault}
                onChange={(e) => setIncludeVault(e.target.checked)}
              />
              Include Document Vault files (uncheck for DB-only backup when offline)
            </label>
            <button
              type="submit"
              disabled={creatingBackup}
              className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-teal-700 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-50"
            >
              <HardDrive className="h-3.5 w-3.5" />
              {creatingBackup ? "Creating & Verifying SHA-256..." : "Create SHA-256 Verified Backup"}
            </button>
          </div>
        </form>

        {verifyReport && (
          <div
            className={`mt-4 rounded-lg border p-3 text-xs ${
              verifyReport.valid
                ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                : "border-rose-200 bg-rose-50 text-rose-900"
            }`}
          >
            <div className="font-semibold">
              Verification Result: {verifyReport.valid ? "VALID — All SHA-256 Checksums & SQLite Integrity Passed" : "FAILED — Checksum or Integrity Mismatch"}
            </div>
            <div className="mt-1 font-mono text-[11px]">
              Archive SHA-256: {verifyReport.archive_sha256} · Files Checked: {verifyReport.checked_files} · SQLite Integrity: {verifyReport.db_integrity.join(", ")}
            </div>
          </div>
        )}

        {testRestoreReport && (
          <div
            className={`mt-4 rounded-lg border p-3.5 text-xs ${
              testRestoreReport.valid
                ? "border-teal-200 bg-teal-50 text-teal-950"
                : "border-rose-200 bg-rose-50 text-rose-950"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2 font-semibold">
              <span>
                Isolated Test Restore Report:{" "}
                {testRestoreReport.valid
                  ? "PASSED — Restored DB, Foreign Keys & Vault PDFs Verified"
                  : "FAILED — Integrity Mismatch"}
              </span>
              <span className="rounded-full bg-white px-2.5 py-0.5 text-[10px] font-bold text-emerald-800 ring-1 ring-emerald-300">
                Live DB Untouched: {testRestoreReport.live_db_untouched ? "YES" : "NO"}
              </span>
            </div>
            <div className="mt-1.5 font-mono text-[11px] text-slate-700">
              Files Extracted &amp; Hashed: {testRestoreReport.restored_files_checked} · Restored SQLite Integrity:{" "}
              {testRestoreReport.restored_db_integrity.join(", ")} · FK Errors: {testRestoreReport.restored_fk_errors} · Restored Vault Docs Verified:{" "}
              {testRestoreReport.restored_vault_docs_verified}
            </div>
            <div className="mt-1 text-[11px] text-slate-600">
              Restored Counts — Families: <strong>{testRestoreReport.restored_table_counts.patent_families ?? 0}</strong> · Applications:{" "}
              <strong>{testRestoreReport.restored_table_counts.patent_applications ?? 0}</strong> · Deadlines:{" "}
              <strong>{testRestoreReport.restored_table_counts.deadlines ?? 0}</strong> · Documents:{" "}
              <strong>{testRestoreReport.restored_table_counts.documents ?? 0}</strong>
            </div>
          </div>
        )}

        {/* Backup History Table */}
        <div className="mt-5 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-[11px] uppercase tracking-wider text-slate-500">
                <th className="py-2 pr-3">Timestamp</th>
                <th className="py-2 pr-3">Archive Path</th>
                <th className="py-2 pr-3">Scope</th>
                <th className="py-2 pr-3">Archive SHA-256</th>
                <th className="py-2 pr-3">Status</th>
                <th className="py-2 text-right">Verify / Test Restore</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {backups.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-4 text-center text-slate-400">
                    No backups recorded yet.
                  </td>
                </tr>
              ) : (
                backups.map((b) => (
                  <tr key={b.id} className="hover:bg-slate-50">
                    <td className="whitespace-nowrap py-2.5 pr-3 font-mono text-[11px] text-slate-600">
                      {b.created_at.slice(0, 19).replace("T", " ")}
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-[11px] text-slate-800">
                      {b.archive_path}
                      {b.secondary_copy_path && (
                        <div className="text-[10px] text-teal-700">
                          2nd Copy ({b.secondary_verified ? "Verified" : "Unverified"}): {b.secondary_copy_path}
                        </div>
                      )}
                    </td>
                    <td className="whitespace-nowrap py-2.5 pr-3">
                      {b.vault_included ? `DB + Vault (${b.file_count} files)` : "DB Only"}
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-[10px] text-slate-500">
                      {b.archive_sha256.slice(0, 18)}...
                    </td>
                    <td className="whitespace-nowrap py-2.5 pr-3">
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700 ring-1 ring-emerald-200">
                        <ShieldCheck className="h-3 w-3" /> {b.verification_status}
                      </span>
                    </td>
                    <td className="whitespace-nowrap py-2.5 text-right">
                      <div className="inline-flex gap-1.5">
                        <button
                          onClick={() => handleVerifyArchive(b.archive_path)}
                          className="rounded border border-slate-300 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                        >
                          Re-Verify SHA-256
                        </button>
                        <button
                          onClick={() => handleTestRestore(b.archive_path)}
                          disabled={testingRestorePath === b.archive_path}
                          className="inline-flex items-center gap-1 rounded border border-teal-300 bg-teal-50 px-2 py-1 text-[11px] font-semibold text-teal-800 hover:bg-teal-100 disabled:opacity-50"
                        >
                          <RotateCcw className="h-3 w-3" />
                          {testingRestorePath === b.archive_path ? "Testing..." : "Test Isolated Restore"}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Outbound Network Audit Summary */}
      {networkAudit && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <Shield className="h-5 w-5 text-emerald-700" />
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  Local-Only &amp; Outbound Network Security Audit
                </h2>
                <p className="text-xs text-slate-500">
                  Zero telemetry, zero analytics, zero external CDNs, zero cloud AI. Only explicit Google Calendar endpoints exist.
                </p>
              </div>
            </div>
            <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700 ring-1 ring-emerald-200">
              {networkAudit.outbound_network_possible_now ? "Calendar Sync Enabled" : "100% Offline Local Mode"}
            </span>
          </div>
          <div className="mt-3 grid grid-cols-1 gap-2 md:grid-cols-2 text-xs">
            {networkAudit.endpoints.map((ep) => (
              <div key={ep.id} className="rounded-lg border border-slate-200 bg-slate-50 p-2.5">
                <div className="font-mono text-[11px] font-semibold text-slate-800">{ep.endpoint}</div>
                <div className="mt-0.5 text-[11px] text-slate-500">{ep.purpose}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Document Type Keyword Settings */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <KeywordRulesEditor />
      </div>

      {/* Relocate DB Modal */}
      <Modal
        open={dbRelocateModal}
        onClose={() => setDbRelocateModal(false)}
        title="Change Live SQLite Database Location"
        subtitle="Recommended: Keep live SQLite database on your always-mounted internal Mac SSD."
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setErrorMessage(null);
            try {
              const res = await api.relocateDatabase(newDbPath);
              setDbRelocateModal(false);
              setStatusMessage(`Database safely migrated to ${res.new_database_path} (SHA-256 verified).`);
              await load();
              onHealthChanged();
            } catch (err: any) {
              setErrorMessage(err.message);
            }
          }}
          className="space-y-3"
        >
          <input
            type="text"
            value={newDbPath}
            onChange={(e) => setNewDbPath(e.target.value)}
            required
            className="w-full rounded-lg border border-slate-300 px-3 py-1.5 font-mono text-xs"
          />
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setDbRelocateModal(false)} className="rounded-lg border px-3 py-1.5 text-xs">
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white">
              Verify & Migrate Database
            </button>
          </div>
        </form>
      </Modal>

      {/* Configure Vault Modal */}
      <Modal
        open={vaultConfigModal}
        onClose={() => setVaultConfigModal(false)}
        title="Configure Document Vault Location"
        subtitle="Does not touch or delete any document records in SQLite."
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setErrorMessage(null);
            try {
              const res = await api.configureVault({ new_vault_path: newVaultPath, mode: vaultMode });
              setVaultConfigModal(false);
              setStatusMessage(res.message);
              await load();
              onHealthChanged();
            } catch (err: any) {
              setErrorMessage(err.message);
            }
          }}
          className="space-y-3"
        >
          <div>
            <label className="block text-xs font-medium text-slate-700">Vault Directory Path</label>
            <input
              type="text"
              value={newVaultPath}
              onChange={(e) => setNewVaultPath(e.target.value)}
              required
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 font-mono text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Action Mode</label>
            <select
              value={vaultMode}
              onChange={(e) => setVaultMode(e.target.value as any)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
            >
              <option value="reconnect">Reconnect to moved existing vault (verifies matching Vault ID)</option>
              <option value="initialize_new">Initialize a fresh vault directory at this path</option>
            </select>
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setVaultConfigModal(false)} className="rounded-lg border px-3 py-1.5 text-xs">
              Cancel
            </button>
            <button type="submit" className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-medium text-white">
              Apply Vault Path
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
