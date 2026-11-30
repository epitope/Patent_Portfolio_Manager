import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  Archive,
  BookOpen,
  CalendarCheck,
  CalendarClock,
  Cpu,
  Database,
  Dna,
  DollarSign,
  FileSearch,
  FolderKanban,
  HardDrive,
  LayoutDashboard,
  RefreshCw,
  Users,
} from "lucide-react";
import { api } from "./api/client";
import { AIStatus, SystemHealth } from "./types";
import { DashboardPage } from "./features/dashboard/DashboardPage";
import { PortfolioPage } from "./features/portfolio/PortfolioPage";
import { DocumentsPage } from "./features/documents/DocumentsPage";
import { DeadlinesAndRulesPage } from "./features/deadlines/DeadlinesAndRulesPage";
import { CalendarSyncPage } from "./features/calendar/CalendarSyncPage";
import { DirectoryPage } from "./features/directory/DirectoryPage";
import { FinancialsPage, FinTab } from "./features/financials/FinancialsPage";
import { StorageBackupsPage } from "./features/storage/StorageBackupsPage";
import { AIAssistantPage } from "./features/ai/AIAssistantPage";

type NavTab =
  | "dashboard"
  | "portfolio"
  | "documents"
  | "ai"
  | "deadlines"
  | "calendar"
  | "directory"
  | "financials"
  | "storage";

function vaultVolumeLabel(vaultPath?: string): string {
  if (vaultPath && vaultPath.startsWith("/Volumes/")) {
    const parts = vaultPath.split("/").filter(Boolean);
    if (parts.length >= 2) {
      return `Vault Online: ${parts[1]}`;
    }
  }
  return "Vault Online";
}

export const App: React.FC = () => {
  const [activeTab, setActiveTab] = useState<NavTab>(() => {
    const params = new URLSearchParams(window.location.search);
    const t = params.get("tab");
    if (
      t === "calendar" ||
      t === "storage" ||
      t === "deadlines" ||
      t === "documents" ||
      t === "ai" ||
      t === "directory" ||
      t === "financials" ||
      t === "portfolio"
    ) {
      return t;
    }
    return "dashboard";
  });
  const [calendarAuthNotice, setCalendarAuthNotice] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [selectedFamilyId, setSelectedFamilyId] = useState<number | null>(null);
  const [selectedApplicationId, setSelectedApplicationId] = useState<number | null>(null);
  const [selectedDocumentId, setSelectedDocumentId] = useState<number | null>(null);
  const [selectedAiDocumentId, setSelectedAiDocumentId] = useState<number | null>(null);
  const [financialSubTab, setFinancialSubTab] = useState<FinTab | undefined>(undefined);
  const [health, setHealth] = useState<SystemHealth | null>(null);
  const [aiStatus, setAiStatus] = useState<AIStatus | null>(null);

  const navigateToDocument = (docId: number) => {
    setSelectedDocumentId(docId);
    setActiveTab("documents");
  };

  const navigateToAnalyzeDocument = (docId: number) => {
    setSelectedAiDocumentId(docId);
    setActiveTab("ai");
  };

  const loadHealth = () => {
    api.getHealth().then(setHealth).catch(() => {});
    api.getAiStatus().then(setAiStatus).catch(() => {});
  };

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const authStatus = params.get("calendar_auth");
    if (authStatus === "success") {
      setActiveTab("calendar");
      setCalendarAuthNotice({
        type: "success",
        text: "Google Calendar connected via explicit OAuth 2.0 authorization. Select deadlines below and click Sync Selected Deadlines Now.",
      });
      window.history.replaceState({}, "", window.location.pathname);
    } else if (authStatus === "error") {
      setActiveTab("calendar");
      setCalendarAuthNotice({
        type: "error",
        text: params.get("message") || "Google Calendar authorization did not complete.",
      });
      window.history.replaceState({}, "", window.location.pathname);
    }
    loadHealth();
  }, []);

  const navigateToFamily = (familyId: number) => {
    setSelectedApplicationId(null);
    setSelectedFamilyId(familyId);
    setActiveTab("portfolio");
  };

  const navigateToApplication = (appId: number) => {
    setSelectedApplicationId(appId);
    setActiveTab("portfolio");
  };

  const vaultOnline = health?.vault?.state === "online";

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      {/* Sidebar */}
      <aside className="flex w-64 shrink-0 flex-col border-r border-slate-200 bg-white">
        <div className="flex items-center gap-2.5 border-b border-slate-200 px-5 py-4">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-teal-700 text-white shadow-sm">
            <Dna className="h-5 w-5" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-slate-900">Patent Portfolio</div>
            <div className="text-[11px] font-medium text-slate-500">Manager · Local-First</div>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {[
            { id: "dashboard", label: "Dashboard", icon: LayoutDashboard },
            { id: "portfolio", label: "Patent Portfolio", icon: FolderKanban },
            { id: "documents", label: "Documents & Search", icon: FileSearch },
            { id: "ai", label: "AI Analysis & Quotes", icon: Cpu },
            { id: "deadlines", label: "Deadlines & Rules", icon: CalendarClock },
            { id: "calendar", label: "Calendar Sync", icon: CalendarCheck },
            { id: "directory", label: "Firms, Counsel & Owners", icon: Users },
            { id: "financials", label: "Financials & Forecast", icon: DollarSign },
            { id: "storage", label: "Storage & Backups", icon: HardDrive },
          ].map((item) => {
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => {
                  setActiveTab(item.id as NavTab);
                  if (item.id === "portfolio" && active) {
                    setSelectedApplicationId(null);
                    setSelectedFamilyId(null);
                  }
                }}
                className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-semibold transition-colors ${
                  active
                    ? "bg-teal-50 text-teal-800 ring-1 ring-teal-200"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                }`}
              >
                <item.icon className={`h-4 w-4 ${active ? "text-teal-700" : "text-slate-400"}`} />
                {item.label}
              </button>
            );
          })}
        </nav>

        {/* Bottom Local Mode Summary */}
        <div className="border-t border-slate-200 p-4 text-[11px] text-slate-500">
          <div className="font-semibold text-slate-700">Local-First Desktop App</div>
          <div className="mt-1 flex items-center gap-1.5">
            <BookOpen className="h-3.5 w-3.5 text-teal-600" />
            <span>
              {health?.calendar_sync?.is_enabled
                ? "Google Sync: Enabled"
                : aiStatus?.available
                ? "Local LM Studio Ready"
                : "Offline · Zero Cloud AI"}
            </span>
          </div>
          <div className="mt-1">Base Currency: <strong className="text-slate-800">USD</strong></div>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Global Status Header */}
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-6 py-3 text-xs">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-1 font-medium text-slate-700">
              <Database className="h-3.5 w-3.5 text-teal-700" />
              Live DB: Internal SSD ({health?.internal_ssd_disk?.free_gb ?? "—"} GB free)
            </span>

            <button
              onClick={() => setActiveTab("storage")}
              className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 font-semibold ring-1 ${
                vaultOnline
                  ? "bg-emerald-50 text-emerald-700 ring-emerald-200"
                  : "bg-amber-50 text-amber-800 ring-amber-300"
              }`}
            >
              <HardDrive className="h-3.5 w-3.5" />
              {vaultOnline
                ? `${vaultVolumeLabel(health?.vault?.vault_path)} (${health?.vault_disk?.free_gb ?? "—"} GB free)`
                : `Vault Offline (${health?.vault?.state?.replace(/_/g, " ") || "checking"})`}
            </button>

            <button
              onClick={() => setActiveTab("calendar")}
              className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 font-semibold ring-1 ${
                health?.calendar_sync?.is_enabled && health?.calendar_sync?.connection_status === "connected"
                  ? "bg-emerald-50 text-emerald-700 ring-emerald-200"
                  : health?.calendar_sync?.connection_status === "revoked_or_expired"
                  ? "bg-rose-50 text-rose-800 ring-rose-200"
                  : "bg-slate-100 text-slate-700 ring-slate-200"
              }`}
            >
              <CalendarCheck className="h-3.5 w-3.5" />
              {health?.calendar_sync?.is_enabled && health?.calendar_sync?.connection_status === "connected"
                ? "Calendar: Sync Enabled"
                : health?.calendar_sync?.connection_status === "revoked_or_expired"
                ? "Calendar: Auth Revoked"
                : "Calendar: Off (Local Only)"}
            </button>

            <button
              onClick={() => setActiveTab("ai")}
              className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 font-semibold ring-1 ${
                aiStatus?.available
                  ? "bg-emerald-50 text-emerald-700 ring-emerald-200"
                  : aiStatus?.state === "lm_studio_timeout"
                  ? "bg-rose-50 text-rose-800 ring-rose-200"
                  : "bg-amber-50 text-amber-800 ring-amber-200"
              }`}
            >
              <Cpu className="h-3.5 w-3.5" />
              {aiStatus?.available
                ? "AI: LM Studio Ready"
                : aiStatus?.state === "lm_studio_timeout"
                ? "AI: Timed Out"
                : "AI: Unavailable"}
            </button>

            <span className="rounded-full bg-teal-50 px-2.5 py-1 font-semibold text-teal-800 ring-1 ring-teal-200">
              Currency: {health?.base_currency || "USD"}
            </span>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={loadHealth}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs text-slate-600 hover:bg-slate-50"
              title="Refresh storage health"
            >
              <RefreshCw className="h-3.5 w-3.5" /> Refresh Health
            </button>
            <button
              onClick={() => setActiveTab("storage")}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1 text-xs font-medium text-white hover:bg-slate-800"
            >
              <Archive className="h-3.5 w-3.5" /> Backups
            </button>
          </div>
        </header>

        {/* Vault Offline Safe Mode Banner */}
        {health && !vaultOnline && (
          <div className="flex items-center justify-between gap-4 border-b border-amber-200 bg-amber-50 px-6 py-2.5 text-xs text-amber-900">
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 shrink-0 text-amber-700" />
              <span>
                <strong>Vault-Offline Safe Mode:</strong> {health.vault.message}
              </span>
            </div>
            <button
              onClick={() => setActiveTab("storage")}
              className="shrink-0 rounded-md bg-amber-200/70 px-2.5 py-1 font-semibold text-amber-950 hover:bg-amber-200"
            >
              Manage Storage
            </button>
          </div>
        )}

        {/* Fallback Port / Duplicate Instance Warning Banner */}
        {health?.runtime?.using_fallback_port && (
          <div
            role="alert"
            className="flex items-center justify-between gap-4 border-b border-rose-200 bg-rose-50 px-6 py-2.5 text-xs text-rose-950"
          >
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 shrink-0 text-rose-700" />
              <span>
                <strong>Port {health.runtime.preferred_port} Busy (Fallback Port {health.runtime.active_port}):</strong>{" "}
                {health.runtime.port_warning ||
                  `Another copy of Patent Portfolio Manager may be running. Google Calendar sign-in expects port ${health.runtime.preferred_port} and won't work until relaunched on port ${health.runtime.preferred_port}.`}
              </span>
            </div>
            <button
              onClick={() => setActiveTab("calendar")}
              className="shrink-0 rounded-md bg-rose-200/70 px-2.5 py-1 font-semibold text-rose-950 hover:bg-rose-200"
            >
              Calendar Sync
            </button>
          </div>
        )}

        {/* Active Page */}
        <main className="flex-1 p-6">
          {activeTab === "dashboard" && (
            <DashboardPage
              onNavigateFamily={navigateToFamily}
              onNavigateApplication={navigateToApplication}
              onNavigateTab={(t) => setActiveTab(t as NavTab)}
            />
          )}
          {activeTab === "portfolio" && (
            <PortfolioPage
              selectedFamilyId={selectedFamilyId}
              selectedApplicationId={selectedApplicationId}
              onSelectFamily={setSelectedFamilyId}
              onSelectApplication={setSelectedApplicationId}
              onOpenDocument={navigateToDocument}
            />
          )}
          {activeTab === "documents" && (
            <DocumentsPage
              vaultOnline={health?.vault?.state === "online"}
              initialDocumentId={selectedDocumentId}
              onOpenApplication={navigateToApplication}
              onAnalyzeDocument={navigateToAnalyzeDocument}
            />
          )}
          {activeTab === "ai" && (
            <AIAssistantPage
              initialDocumentId={selectedAiDocumentId}
              onOpenDocument={navigateToDocument}
              onOpenDeadlines={() => setActiveTab("deadlines")}
              onOpenFinancialsComparison={() => {
                setFinancialSubTab("compare");
                setActiveTab("financials");
              }}
              onStatusChanged={loadHealth}
            />
          )}
          {activeTab === "deadlines" && (
            <DeadlinesAndRulesPage onOpenApplication={navigateToApplication} />
          )}
          {activeTab === "calendar" && (
            <CalendarSyncPage
              onOpenApplication={navigateToApplication}
              onHealthChanged={loadHealth}
              authNotice={calendarAuthNotice}
              portWarning={health?.runtime?.using_fallback_port ? health.runtime.port_warning : null}
            />
          )}
          {activeTab === "directory" && <DirectoryPage onOpenApplication={navigateToApplication} />}
          {activeTab === "financials" && (
            <FinancialsPage
              onOpenApplication={navigateToApplication}
              onOpenDocument={navigateToDocument}
              initialTab={financialSubTab}
              onOpenAiDrafts={() => setActiveTab("ai")}
            />
          )}
          {activeTab === "storage" && <StorageBackupsPage onHealthChanged={loadHealth} />}
        </main>
      </div>
    </div>
  );
};
