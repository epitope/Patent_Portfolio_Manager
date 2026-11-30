const API_BASE = "/api";

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(options?.headers || {}),
    },
    ...options,
  });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    let detailObj: any = null;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") msg = body.detail;
      else if (body?.detail?.message) {
        msg = body.detail.message;
        detailObj = body.detail;
      }
    } catch {
      // ignore non-json error body
    }
    const err: any = new Error(msg);
    err.status = res.status;
    err.detail = detailObj;
    throw err;
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

async function requestFormData<T>(path: string, formData: FormData): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    body: formData,
  });
  if (!res.ok) {
    let msg = `Upload failed (${res.status})`;
    let detailObj: any = null;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") msg = body.detail;
      else if (body?.detail?.message) {
        msg = body.detail.message;
        detailObj = body.detail;
      }
    } catch {
      // ignore
    }
    const err: any = new Error(msg);
    err.status = res.status;
    err.detail = detailObj;
    throw err;
  }
  return res.json() as Promise<T>;
}

export const api = {
  getHealth: () => request<any>("/health"),
  getDashboard: () => request<any>("/dashboard/summary"),
  getJurisdictions: () => request<any[]>("/jurisdictions"),

  // Families & Applications
  getFamilies: (q?: string) => request<any[]>(`/families${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  createFamily: (data: any) => request<any>("/families", { method: "POST", body: JSON.stringify(data) }),
  updateFamily: (id: number, data: any) =>
    request<any>(`/families/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  getFamilyLineage: (id: number) => request<any>(`/families/${id}/lineage`),
  getApplications: (params?: Record<string, string>) => {
    const qs = params ? new URLSearchParams(params).toString() : "";
    return request<any[]>(`/applications${qs ? `?${qs}` : ""}`);
  },
  createApplication: (data: any) => request<any>("/applications", { method: "POST", body: JSON.stringify(data) }),
  getApplicationDetail: (id: number) => request<any>(`/applications/${id}`),
  updateApplication: (id: number, data: any) =>
    request<any>(`/applications/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  createRelationship: (data: any) =>
    request<any>("/relationships", { method: "POST", body: JSON.stringify(data) }),

  // Prosecution & Parties
  createEvent: (appId: number, data: any) =>
    request<any>(`/applications/${appId}/events`, { method: "POST", body: JSON.stringify(data) }),
  addInventor: (appId: number, data: any) =>
    request<any>(`/applications/${appId}/inventors`, { method: "POST", body: JSON.stringify(data) }),
  addApplicant: (appId: number, data: any) =>
    request<any>(`/applications/${appId}/applicants`, { method: "POST", body: JSON.stringify(data) }),
  transferOwnership: (appId: number, data: any) =>
    request<any>(`/applications/${appId}/ownerships/transfer`, { method: "POST", body: JSON.stringify(data) }),
  assignAttorney: (appId: number, data: any) =>
    request<any>(`/applications/${appId}/attorneys/assign`, { method: "POST", body: JSON.stringify(data) }),
  endAttorneyAssignment: (appId: number, assignmentId: number, data?: { effective_to?: string; notes?: string }) =>
    request<any>(`/applications/${appId}/attorneys/${assignmentId}/end`, {
      method: "POST",
      body: JSON.stringify(data || {}),
    }),

  // Deadlines & Rules
  getDeadlineRules: (params?: { jurisdiction_code?: string; include_historical?: boolean }) => {
    const sp = new URLSearchParams();
    if (params?.jurisdiction_code) sp.set("jurisdiction_code", params.jurisdiction_code);
    if (params?.include_historical !== undefined)
      sp.set("include_historical", String(params.include_historical));
    const qs = sp.toString();
    return request<any[]>(`/deadline-rules${qs ? `?${qs}` : ""}`);
  },
  createDeadlineRule: (data: any) =>
    request<any>("/deadline-rules", { method: "POST", body: JSON.stringify(data) }),
  updateDeadlineRule: (ruleId: number, data: any) =>
    request<any>(`/deadline-rules/${ruleId}`, { method: "PATCH", body: JSON.stringify(data) }),
  verifyDeadlineRule: (ruleId: number, data?: any) =>
    request<any>(`/deadline-rules/${ruleId}/verify`, {
      method: "POST",
      body: JSON.stringify(data || {}),
    }),
  supersedeDeadlineRule: (ruleId: number, data: any) =>
    request<any>(`/deadline-rules/${ruleId}/supersede`, { method: "POST", body: JSON.stringify(data) }),

  getDeadlines: (params?: Record<string, string>) => {
    const qs = params ? new URLSearchParams(params).toString() : "";
    return request<any[]>(`/deadlines${qs ? `?${qs}` : ""}`);
  },
  createDeadline: (data: any) => request<any>("/deadlines", { method: "POST", body: JSON.stringify(data) }),
  previewRuleDeadlines: (appId: number) =>
    request<any[]>(`/applications/${appId}/deadlines/preview-rules`, { method: "POST" }),
  generateRuleDeadlines: (appId: number, data: any) =>
    request<any[]>(`/applications/${appId}/deadlines/generate`, { method: "POST", body: JSON.stringify(data) }),
  verifyDeadline: (deadlineId: number) =>
    request<any>(`/deadlines/${deadlineId}/verify`, { method: "POST" }),
  manualEditDeadline: (deadlineId: number, data: any) =>
    request<any>(`/deadlines/${deadlineId}/manual-edit`, { method: "POST", body: JSON.stringify(data) }),
  completeDeadline: (deadlineId: number, reason: string) =>
    request<any>(`/deadlines/${deadlineId}/complete`, { method: "POST", body: JSON.stringify({ reason }) }),
  cancelDeadline: (deadlineId: number, reason: string) =>
    request<any>(`/deadlines/${deadlineId}/cancel`, { method: "POST", body: JSON.stringify({ reason }) }),
  deleteDeadline: (deadlineId: number, reason: string) =>
    request<any>(`/deadlines/${deadlineId}?reason=${encodeURIComponent(reason)}`, { method: "DELETE" }),
  getDeadlineChangelog: (deadlineId: number) => request<any[]>(`/deadlines/${deadlineId}/changelog`),

  // Directory
  getLawFirms: () => request<any[]>("/law-firms"),
  createLawFirm: (data: any) => request<any>("/law-firms", { method: "POST", body: JSON.stringify(data) }),
  updateLawFirm: (firmId: number, data: any) =>
    request<any>(`/law-firms/${firmId}`, { method: "PATCH", body: JSON.stringify(data) }),
  getAttorneys: () => request<any[]>("/attorneys"),
  createAttorney: (data: any) => request<any>("/attorneys", { method: "POST", body: JSON.stringify(data) }),
  updateAttorney: (attorneyId: number, data: any) =>
    request<any>(`/attorneys/${attorneyId}`, { method: "PATCH", body: JSON.stringify(data) }),
  getPeople: () => request<any[]>("/people"),
  createPerson: (data: any) => request<any>("/people", { method: "POST", body: JSON.stringify(data) }),
  updatePerson: (personId: number, data: any) =>
    request<any>(`/people/${personId}`, { method: "PATCH", body: JSON.stringify(data) }),
  getLegalEntities: () => request<any[]>("/legal-entities"),
  createLegalEntity: (data: any) =>
    request<any>("/legal-entities", { method: "POST", body: JSON.stringify(data) }),
  updateLegalEntity: (entityId: number, data: any) =>
    request<any>(`/legal-entities/${entityId}`, { method: "PATCH", body: JSON.stringify(data) }),

  // Storage & Backups
  getStorageStatus: () => request<any>("/system/storage"),
  checkVault: () => request<any>("/system/storage/vault/check", { method: "POST" }),
  configureVault: (data: { new_vault_path: string; mode: string }) =>
    request<any>("/system/storage/vault/configure", { method: "POST", body: JSON.stringify(data) }),
  relocateDatabase: (new_database_path: string) =>
    request<any>("/system/storage/database/relocate", {
      method: "POST",
      body: JSON.stringify({ new_database_path }),
    }),
  verifyDbIntegrity: () => request<any>("/system/storage/db-integrity", { method: "POST" }),
  getBackups: () => request<any[]>("/system/backups"),
  createBackup: (data: any) =>
    request<any>("/system/backups", { method: "POST", body: JSON.stringify(data) }),
  verifyBackup: (archive_path: string) =>
    request<any>("/system/backups/verify", { method: "POST", body: JSON.stringify({ archive_path }) }),
  testRestoreBackup: (data: { archive_path: string; restore_dir?: string; keep_restored_files?: boolean }) =>
    request<any>("/system/backups/test-restore", { method: "POST", body: JSON.stringify(data) }),
  getNetworkAudit: () => request<any>("/system/network-audit"),

  // Documents (Phase 2)
  getDocuments: (params?: {
    q?: string;
    document_type?: string;
    family_id?: number;
    application_id?: number;
    latest_only?: boolean;
    ocr_only?: boolean;
  }) => {
    const sp = new URLSearchParams();
    if (params?.q) sp.set("q", params.q);
    if (params?.document_type) sp.set("document_type", params.document_type);
    if (params?.family_id !== undefined) sp.set("family_id", String(params.family_id));
    if (params?.application_id !== undefined) sp.set("application_id", String(params.application_id));
    if (params?.latest_only !== undefined) sp.set("latest_only", String(params.latest_only));
    if (params?.ocr_only !== undefined) sp.set("ocr_only", String(params.ocr_only));
    const qs = sp.toString();
    return request<any[]>(`/documents${qs ? `?${qs}` : ""}`);
  },
  uploadDocument: (formData: FormData) => requestFormData<any>("/documents/upload", formData),
  uploadDocumentVersion: (docId: number, formData: FormData) =>
    requestFormData<any>(`/documents/${docId}/versions`, formData),
  getDocumentDetail: (docId: number) => request<any>(`/documents/${docId}`),
  updateDocument: (docId: number, data: any) =>
    request<any>(`/documents/${docId}`, { method: "PATCH", body: JSON.stringify(data) }),
  addDocumentLinks: (docId: number, data: { family_ids: number[]; application_ids: number[]; link_role?: string }) =>
    request<any>(`/documents/${docId}/links`, { method: "POST", body: JSON.stringify(data) }),
  removeDocumentLink: (docId: number, linkId: number) =>
    request<any>(`/documents/${docId}/links/${linkId}`, { method: "DELETE" }),
  runDocumentOcr: (docId: number, forceOcr = true) =>
    request<any>(`/documents/${docId}/ocr?force_ocr=${forceOcr}`, { method: "POST" }),
  verifyDocument: (docId: number) => request<any>(`/documents/${docId}/verify`, { method: "POST" }),
  verifyAllDocuments: () => request<any>("/documents/verify-all", { method: "POST" }),
  openDocumentInWord: (docId: number) => request<any>(`/documents/${docId}/open-in-word`, { method: "POST" }),
  openDocumentExternal: (docId: number) => request<any>(`/documents/${docId}/open-external`, { method: "POST" }),
  getDocumentKeywordRules: () => request<any>("/documents/import/keyword-rules"),
  updateDocumentKeywordRules: (rules: { document_type: string; keywords: string[] }[]) =>
    request<any>("/documents/import/keyword-rules", {
      method: "PUT",
      body: JSON.stringify({ rules }),
    }),
  resetDocumentKeywordRules: () =>
    request<any>("/documents/import/keyword-rules/reset", { method: "POST" }),
  pickImportFolder: () => request<{ cancelled: boolean; folder_path: string | null }>("/documents/import/pick-folder", { method: "POST" }),
  previewFolderImport: (data: { family_id: number; folder_path: string }) =>
    request<any>("/documents/import/preview", { method: "POST", body: JSON.stringify(data) }),
  commitFolderImport: (data: any) =>
    request<any>("/documents/import/commit", { method: "POST", body: JSON.stringify(data) }),

  // Financial Ledger & USD Reports (Phase 3)
  getExchangeRates: () => request<any[]>("/financials/exchange-rates"),
  createExchangeRate: (data: any) =>
    request<any>("/financials/exchange-rates", { method: "POST", body: JSON.stringify(data) }),

  getQuotations: () => request<any[]>("/financials/quotations"),
  createQuotation: (data: any) =>
    request<any>("/financials/quotations", { method: "POST", body: JSON.stringify(data) }),
  updateQuotation: (id: number, data: any) =>
    request<any>(`/financials/quotations/${id}`, { method: "PATCH", body: JSON.stringify(data) }),

  getCostApprovals: () => request<any[]>("/financials/approvals"),
  createCostApproval: (data: any) =>
    request<any>("/financials/approvals", { method: "POST", body: JSON.stringify(data) }),
  updateCostApproval: (id: number, data: any) =>
    request<any>(`/financials/approvals/${id}`, { method: "PATCH", body: JSON.stringify(data) }),

  getInvoices: () => request<any[]>("/financials/invoices"),
  createInvoice: (data: any) =>
    request<any>("/financials/invoices", { method: "POST", body: JSON.stringify(data) }),
  updateInvoice: (id: number, data: any) =>
    request<any>(`/financials/invoices/${id}`, { method: "PATCH", body: JSON.stringify(data) }),

  getPayments: () => request<any[]>("/financials/payments"),
  createPayment: (data: any) =>
    request<any>("/financials/payments", { method: "POST", body: JSON.stringify(data) }),

  getFinancialReports: (params?: {
    financial_year?: string;
    family_id?: string;
    jurisdiction_code?: string;
    law_firm_id?: string;
    attorney_id?: string;
  }) => {
    const sp = new URLSearchParams();
    if (params?.financial_year) sp.set("financial_year", params.financial_year);
    if (params?.family_id) sp.set("family_id", params.family_id);
    if (params?.jurisdiction_code) sp.set("jurisdiction_code", params.jurisdiction_code);
    if (params?.law_firm_id) sp.set("law_firm_id", params.law_firm_id);
    if (params?.attorney_id) sp.set("attorney_id", params.attorney_id);
    const qs = sp.toString();
    return request<any>(`/financials/reports${qs ? `?${qs}` : ""}`);
  },

  // Google Calendar Integration (Phase 4)
  getCalendarStatus: () => request<any>("/calendar/status"),
  updateCalendarSettings: (data: any) =>
    request<any>("/calendar/settings", { method: "PATCH", body: JSON.stringify(data) }),
  startCalendarAuth: (data: {
    client_id: string;
    client_secret?: string;
    redirect_uri: string;
    calendar_id?: string;
    explicit_user_consent: boolean;
  }) => request<any>("/calendar/auth/start", { method: "POST", body: JSON.stringify(data) }),
  disconnectCalendar: () => request<any>("/calendar/disconnect", { method: "POST" }),
  updateCalendarDeadlineSelection: (deadline_ids: number[], gcal_sync_enabled: boolean) =>
    request<any>("/calendar/deadlines/selection", {
      method: "POST",
      body: JSON.stringify({ deadline_ids, gcal_sync_enabled }),
    }),
  getCalendarPreview: () => request<any>("/calendar/preview"),
  syncCalendar: (deadline_ids?: number[]) =>
    request<any>("/calendar/sync", {
      method: "POST",
      body: JSON.stringify(deadline_ids ? { deadline_ids } : {}),
    }),
  getCalendarAuditLog: (limit = 50) => request<any[]>(`/calendar/audit-log?limit=${limit}`),

  // Local LM Studio AI Analysis & Quotation Extraction (Phase 5)
  getAiStatus: () => request<any>("/ai/status"),
  updateAiSettings: (data: {
    ai_enabled?: boolean;
    lm_studio_url?: string;
    ai_selected_model?: string | null;
    ai_timeout_seconds?: number;
  }) => request<any>("/ai/settings", { method: "PATCH", body: JSON.stringify(data) }),
  getAiAnalyses: (documentId?: number) =>
    request<any[]>(`/ai/analyses${documentId ? `?document_id=${documentId}` : ""}`),
  analyzeDocument: (
    documentId: number,
    data: { analysis_type: string; custom_prompt?: string; model?: string }
  ) => request<any>(`/ai/documents/${documentId}/analyze`, { method: "POST", body: JSON.stringify(data) }),
  extractQuotationPdf: (data: {
    document_id: number;
    family_id?: number | null;
    application_id?: number | null;
    model?: string;
  }) => request<any>("/ai/quotations/extract-pdf", { method: "POST", body: JSON.stringify(data) }),
  extractQuotationEmailForm: (formData: FormData) =>
    requestFormData<any>("/ai/quotations/extract-email", formData),
  extractQuotationEmailText: (data: {
    email_text: string;
    subject?: string;
    sender?: string;
    email_date?: string;
    family_id?: number | null;
    application_id?: number | null;
    model?: string;
  }) => request<any>("/ai/quotations/extract-email-text", { method: "POST", body: JSON.stringify(data) }),
  getAiDrafts: (params?: {
    review_status?: string;
    target_entity_type?: string;
    document_id?: number;
  }) => {
    const sp = new URLSearchParams();
    if (params?.review_status) sp.set("review_status", params.review_status);
    if (params?.target_entity_type) sp.set("target_entity_type", params.target_entity_type);
    if (params?.document_id !== undefined) sp.set("document_id", String(params.document_id));
    const qs = sp.toString();
    return request<any[]>(`/ai/drafts${qs ? `?${qs}` : ""}`);
  },
  verifyAiDraft: (draftId: number, data?: { overrides?: Record<string, any>; notes?: string }) =>
    request<any>(`/ai/drafts/${draftId}/verify`, { method: "POST", body: JSON.stringify(data || {}) }),
  rejectAiDraft: (draftId: number, reason?: string) =>
    request<any>(`/ai/drafts/${draftId}/reject`, { method: "POST", body: JSON.stringify({ reason }) }),

  // Quotation Comparison & Expenditure Forecasting (Phase 5)
  compareQuotations: (params?: {
    jurisdiction_code?: string;
    stage?: string;
    family_id?: number;
    application_id?: number;
    include_provisional_drafts?: boolean;
  }) => {
    const sp = new URLSearchParams();
    if (params?.jurisdiction_code) sp.set("jurisdiction_code", params.jurisdiction_code);
    if (params?.stage) sp.set("stage", params.stage);
    if (params?.family_id !== undefined) sp.set("family_id", String(params.family_id));
    if (params?.application_id !== undefined) sp.set("application_id", String(params.application_id));
    if (params?.include_provisional_drafts !== undefined)
      sp.set("include_provisional_drafts", String(params.include_provisional_drafts));
    const qs = sp.toString();
    return request<any>(`/financials/quotations/compare${qs ? `?${qs}` : ""}`);
  },
  getForecastAssumptions: (jurisdictionCode?: string) =>
    request<any[]>(
      `/forecast/assumptions${jurisdictionCode ? `?jurisdiction_code=${encodeURIComponent(jurisdictionCode)}` : ""}`
    ),
  seedForecastDefaults: () => request<any>("/forecast/assumptions/seed-defaults", { method: "POST" }),
  createForecastAssumption: (data: any) =>
    request<any>("/forecast/assumptions", { method: "POST", body: JSON.stringify(data) }),
  updateForecastAssumption: (id: number, data: any) =>
    request<any>(`/forecast/assumptions/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteForecastAssumption: (id: number) =>
    request<any>(`/forecast/assumptions/${id}`, { method: "DELETE" }),
  getForecastScenarios: () => request<any[]>("/forecast/scenarios"),
  createForecastScenario: (data: any) =>
    request<any>("/forecast/scenarios", { method: "POST", body: JSON.stringify(data) }),
  updateForecastScenario: (id: number, data: any) =>
    request<any>(`/forecast/scenarios/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteForecastScenario: (id: number) =>
    request<any>(`/forecast/scenarios/${id}`, { method: "DELETE" }),
  getForecastScenarioSummary: (scenarioId: number) =>
    request<any>(`/forecast/scenarios/${scenarioId}/summary`),
  generateForecastScenario: (scenarioId: number, data?: any) =>
    request<any>(`/forecast/scenarios/${scenarioId}/generate`, {
      method: "POST",
      body: JSON.stringify(data || {}),
    }),
  compareForecastScenarios: (scenarioIds?: number[]) =>
    request<any>(
      `/forecast/scenarios/compare${
        scenarioIds && scenarioIds.length > 0 ? `?scenario_ids=${scenarioIds.join(",")}` : ""
      }`
    ),
  createForecastItem: (scenarioId: number, data: any) =>
    request<any>(`/forecast/scenarios/${scenarioId}/items`, { method: "POST", body: JSON.stringify(data) }),
  updateForecastItem: (itemId: number, data: any) =>
    request<any>(`/forecast/items/${itemId}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteForecastItem: (itemId: number) =>
    request<any>(`/forecast/items/${itemId}`, { method: "DELETE" }),
};
