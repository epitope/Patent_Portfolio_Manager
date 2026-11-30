export interface DiskUsageInfo {
  path: string;
  volume_mounted: boolean;
  reason: string;
  total_bytes: number | null;
  used_bytes: number | null;
  free_bytes: number | null;
  free_gb: number | null;
  used_pct: number | null;
}

export interface VaultHealth {
  state: "online" | "offline_unmounted" | "offline_missing_dir" | "uninitialized" | "mismatch_sentinel" | "read_only";
  vault_path: string;
  expected_vault_id: string | null;
  actual_vault_id: string | null;
  volume_mounted: boolean;
  writable: boolean;
  can_read_files: boolean;
  can_write_files: boolean;
  message: string;
}

export interface SystemHealth {
  status: string;
  base_currency: string;
  database_path: string;
  database_id?: string | null;
  vault: VaultHealth;
  internal_ssd_disk: DiskUsageInfo;
  vault_disk: DiskUsageInfo;
  calendar_sync?: {
    is_enabled: boolean;
    connection_status: string;
    account_label: string | null;
  };
  runtime?: {
    active_port: number;
    preferred_port: number;
    using_fallback_port: boolean;
    port_warning: string | null;
  };
}

export interface PatentFamily {
  id: number;
  internal_ref: string;
  title: string;
  short_name: string | null;
  technology_area: string | null;
  earliest_priority_date: string | null;
  confidentiality_level: "unpublished_secret" | "published";
  overall_status: string;
  notes: string | null;
  application_count?: number;
  granted_count?: number;
  jurisdictions?: string[];
}

export interface PatentApplication {
  id: number;
  family_id: number;
  jurisdiction_code: string;
  application_type: string;
  application_number: string | null;
  publication_number: string | null;
  patent_number: string | null;
  title: string | null;
  filing_date: string | null;
  effective_priority_date: string | null;
  publication_date: string | null;
  grant_date: string | null;
  expiration_date: string | null;
  pta_pte_days: number;
  status: string;
  entity_size: string;
  notes: string | null;
  family_internal_ref?: string;
  family_short_name?: string | null;
}

export interface ApplicationRelationship {
  id: number;
  parent_application_id: number;
  child_application_id: number;
  relationship_type: string;
  relationship_date: string | null;
  notes: string | null;
}

export interface ProsecutionEvent {
  id: number;
  application_id: number;
  event_type: string;
  event_date: string;
  mail_date: string | null;
  official_reference: string | null;
  summary: string;
  notes: string | null;
}

export interface DeadlineRule {
  id: number;
  rule_code: string;
  jurisdiction_code: string;
  name: string;
  deadline_type: string;
  classification: "statutory_non_extendable" | "statutory_extendable" | "annuity" | "procedural";
  trigger_event_type: string;
  period_value: number;
  period_unit: "days" | "months" | "years";
  extension_period_value: number | null;
  extension_period_unit: string | null;
  calculation_notes: string | null;
  legal_basis: string;
  official_source: string;
  official_source_url: string | null;
  effective_from: string;
  effective_to: string | null;
  superseded_by_rule_id: number | null;
  verification_status: "draft" | "verified" | "deprecated";
  verified_at: string | null;
  verification_notes: string | null;
}

export interface DeadlineRuleSnapshot {
  id: number;
  rule_code: string;
  name: string;
  jurisdiction_code: string;
  period_value: number;
  period_unit: string;
  effective_from: string;
  effective_to: string | null;
  is_historical: boolean;
  legal_basis: string;
  verification_status: string;
  superseded_by_rule_id: number | null;
}

export interface DeadlineReminderDate {
  days_before: number;
  date: string;
  is_due_or_past: boolean;
}

export interface DeadlineItem {
  id: number;
  application_id: number;
  prosecution_event_id: number | null;
  rule_id: number | null;
  title: string;
  classification: "statutory_non_extendable" | "statutory_extendable" | "annuity" | "internal_reminder";
  due_date: string;
  final_extended_date: string | null;
  status: "upcoming" | "completed" | "waived" | "missed";
  source_type: "manual" | "rule_generated" | "ai_extracted";
  verification_status: "provisional" | "verified" | "rejected";
  verified_at: string | null;
  reminder_days_json?: string;
  reminder_days?: number[];
  reminder_dates?: DeadlineReminderDate[];
  days_remaining?: number;
  is_overdue?: boolean;
  display_state?: string;
  rule_snapshot?: DeadlineRuleSnapshot | null;
  notes: string | null;
  jurisdiction_code?: string;
  application_number?: string | null;
  family_id?: number;
  family_internal_ref?: string;
  is_statutory?: boolean;
  gcal_sync_enabled?: boolean;
  gcal_privacy_mode?: string;
  gcal_event_id?: string | null;
  gcal_last_synced_at?: string | null;
  gcal_sync_status?: string;
}

export interface BackupRecord {
  id: number;
  archive_path: string;
  archive_sha256: string;
  db_sha256: string;
  vault_included: boolean;
  file_count: number;
  size_bytes: number;
  verification_status: string;
  secondary_copy_path: string | null;
  secondary_verified: boolean;
  notes: string | null;
  created_at: string;
}

export interface DocumentLinkItem {
  id: number;
  entity_type: string;
  entity_id: number;
  link_role: string | null;
  label: string;
  sublabel: string | null;
}

export interface DocumentVersionItem {
  id: number;
  version_number: number;
  is_latest_version: boolean;
  original_filename: string;
  original_source_path?: string | null;
  vault_relative_path: string;
  file_size_bytes: number;
  sha256_hash: string;
  ocr_applied: boolean;
  extraction_method: string | null;
  uploaded_at: string | null;
  notes: string | null;
}

export interface DocumentItem {
  id: number;
  document_type: string;
  title: string;
  original_filename: string;
  original_source_path?: string | null;
  vault_relative_path: string;
  mime_type: string;
  file_size_bytes: number;
  sha256_hash: string;
  version_number: number;
  parent_document_id: number | null;
  is_latest_version: boolean;
  page_count: number | null;
  extraction_method: string | null;
  ocr_applied: boolean;
  document_date: string | null;
  tags: string | null;
  notes: string | null;
  is_confidential: boolean;
  exclude_from_ai_index: boolean;
  text_extraction_status: string;
  uploaded_at: string | null;
  links: DocumentLinkItem[];
  chunk_count: number;
  lm_studio_ready: boolean;
  snippet?: string | null;
  matched_page?: number | null;
  extracted_text?: string;
  versions?: DocumentVersionItem[];
}

export interface RepresentationItem {
  assignment_id: number;
  application_id: number;
  family_id: number;
  family_internal_ref: string;
  jurisdiction_code: string;
  application_number: string | null;
  attorney_id: number;
  attorney_name: string;
  law_firm_id: number;
  law_firm_name: string;
  role: string;
  attorney_docket_number: string | null;
  effective_from: string | null;
  effective_to: string | null;
  is_current: boolean;
  is_primary: boolean;
  notes: string | null;
}

export interface LawFirmItem {
  id: number;
  name: string;
  country: string | null;
  covered_jurisdictions: string | null;
  default_currency: string;
  billing_terms: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  address: string | null;
  website: string | null;
  notes: string | null;
  attorney_count?: number;
  active_representations?: RepresentationItem[];
  historical_representations?: RepresentationItem[];
}

export interface AttorneyItem {
  id: number;
  law_firm_id: number;
  law_firm_name?: string;
  full_name: string;
  role: string;
  email: string | null;
  phone: string | null;
  specialty: string | null;
  is_active: boolean;
  notes: string | null;
  active_representations?: RepresentationItem[];
  historical_representations?: RepresentationItem[];
}

export interface FinancialDocRef {
  id: number;
  title: string;
  document_type: string;
  original_filename: string;
  sha256_hash: string;
  version_number: number;
  vault_relative_path: string;
}

export interface ExchangeRateItem {
  id: number;
  from_currency: string;
  to_currency: string;
  rate: number | string;
  effective_date: string;
  source: string;
  notes: string | null;
}

export interface QuotationItem {
  id: number;
  law_firm_id: number;
  law_firm_name: string | null;
  attorney_id: number | null;
  attorney_name: string | null;
  family_id: number | null;
  family_internal_ref: string | null;
  application_id: number | null;
  application_number: string | null;
  jurisdiction_code: string;
  stage: string;
  quote_reference: string | null;
  quote_date: string;
  valid_until: string | null;
  currency: string;
  fx_rate_to_usd: number;
  fx_rate_date: string;
  total_original: number;
  total_usd: number;
  status: string;
  source_document_id: number | null;
  source_document: FinancialDocRef | null;
  notes: string | null;
  line_items: any[];
  linked_invoices: any[];
  invoiced_total_usd: number | null;
  quote_vs_invoiced_variance_usd: number | null;
}

export interface InvoiceItem {
  id: number;
  law_firm_id: number;
  law_firm_name: string | null;
  attorney_id: number | null;
  attorney_name: string | null;
  quotation_id: number | null;
  cost_approval_id: number | null;
  invoice_number: string;
  invoice_date: string;
  due_date: string | null;
  currency: string;
  fx_rate_to_usd: number;
  fx_rate_date: string;
  subtotal_original: number;
  tax_original: number;
  total_original: number;
  total_usd: number;
  paid_original: number;
  paid_usd: number;
  outstanding_original: number;
  outstanding_usd: number;
  status: string;
  source_document_id: number | null;
  source_document: FinancialDocRef | null;
  notes: string | null;
  allocated_applications_summary: string[];
  line_items: any[];
  payments: any[];
  quotation_summary: {
    id: number;
    quote_reference: string | null;
    quote_date: string;
    currency: string;
    total_original: number;
    total_usd: number;
    variance_original: number | null;
    variance_usd: number;
  } | null;
}

export interface ExpenditureReportResponse {
  base_currency: string;
  summary_usd: {
    quoted_usd: number;
    approved_usd: number;
    invoiced_usd: number;
    paid_settled_usd: number;
    bank_fees_usd: number;
    outstanding_usd: number;
    quote_to_invoice_variance_usd: number;
    invoice_count: number;
    open_invoice_count: number;
    partial_invoice_count: number;
    paid_invoice_count: number;
  };
  available_filters: {
    financial_years: number[];
  };
  by_family: any[];
  by_application: any[];
  by_jurisdiction: any[];
  by_law_firm: any[];
  by_attorney: any[];
  by_financial_year: any[];
}

export interface BackupStorageTopology {
  database_volume: string;
  vault_volume: string;
  backup_volume: string;
  project_volume: string;
  backup_dedicated_folder_separate: boolean;
  same_physical_volume_as_vault: boolean;
  same_physical_volume_as_project: boolean;
  secondary_off_drive_copy_present: boolean;
  protected_against_physical_drive_failure: boolean;
  single_drive_warning: string | null;
  recent_verified_backup_count: number;
  archives_on_disk_count: number;
  recommended_min_backups: number;
  retention_healthy: boolean;
}

export interface BackupTestRestoreReport {
  valid: boolean;
  archive_path: string;
  archive_sha256: string;
  isolated_restore_path: string | null;
  cleaned_up_temp_dir: boolean;
  vault_included: boolean;
  restored_files_checked: number;
  restored_vault_docs_verified: number;
  restored_db_integrity: string[];
  restored_fk_errors: number;
  restored_table_counts: Record<string, number>;
  live_db_untouched: boolean;
  mismatches: any[];
  tested_at: string;
}

export interface OutboundNetworkAuditReport {
  local_only_by_default: boolean;
  calendar_sync_enabled: boolean;
  calendar_connection_status: string;
  outbound_network_possible_now: boolean;
  cloud_ai_present: boolean;
  cloud_ai_findings?: string[];
  telemetry_or_analytics_present: boolean;
  telemetry_findings?: string[];
  external_cdn_assets_present: boolean;
  external_cdn_refs: string[];
  test_loopback_mode: boolean;
  allowed_hosts: string[];
  local_ai_channel_policy?: {
    channel: string;
    configured_lm_studio_url: string;
    allowed_hosts: string[];
    allowed_path_prefixes: string[];
    requires_explicit_user_permission: boolean;
    active_in_phase4: boolean;
    isolated_from_gcal_test_mode: boolean;
  };
  endpoints: {
    id: string;
    host: string;
    endpoint: string;
    purpose: string;
    trigger: string;
    active: boolean;
  }[];
  currently_authorized_fields: string[];
  currently_redacted_or_blocked: string[];
  hard_forbidden_fields: string[];
  active_synced_event_count: number;
  recent_calendar_audit_events: any[];
}

export interface CalendarConnectionStatus {
  id: number;
  provider: string;
  is_enabled: boolean;
  connection_status: "disconnected" | "pending_auth" | "connected" | "revoked_or_expired" | "network_error";
  account_label: string | null;
  calendar_id: string;
  calendar_summary: string | null;
  client_id: string | null;
  allow_provisional_sync: boolean;
  include_deadline_title: boolean;
  include_application_number: boolean;
  include_patent_title: boolean;
  create_advance_reminder_events: boolean;
  connected_at: string | null;
  last_sync_at: string | null;
  last_sync_status: string | null;
  last_error_message: string | null;
  has_stored_token: boolean;
  token_storage_path: string;
  token_file_mode: string | null;
  synced_event_count: number;
  selected_deadline_count: number;
}

export interface CalendarPreviewDeadline {
  deadline_id: number;
  application_id: number;
  family_internal_ref: string;
  jurisdiction_code: string;
  application_number: string | null;
  local_title: string;
  due_date: string;
  status: string;
  classification: string;
  is_statutory: boolean;
  verification_status: string;
  source_type: string;
  gcal_sync_enabled: boolean;
  eligibility: string;
  privacy_block_reason?: string | null;
  sync_state: string;
  gcal_event_id: string | null;
  gcal_last_synced_at: string | null;
  outbound_events: {
    event_role: string;
    due_date: string;
    payload: {
      summary: string;
      description: string;
      start: { date: string };
      end: { date: string };
      transparency: string;
      reminders: { useDefault: boolean; overrides: { method: string; minutes: number }[] };
      extendedProperties: { private: Record<string, string> };
    };
    payload_hash: string;
  }[];
}

export interface CalendarAuditLogItem {
  id: number;
  action: string;
  entity_type: string;
  entity_id: string | null;
  detail: Record<string, any> | null;
  created_at: string;
}

// Phase 5: Local LM Studio AI & Forecasting Types
export interface AIAnalysisCoverage {
  analyzed_chars: number;
  total_chars: number;
  truncated: boolean;
  analyzed_page_start: number;
  analyzed_page_end: number;
  total_pages: number;
  summary: string;
}

export interface AIStatus {
  available: boolean;
  state:
    | "online"
    | "lm_studio_offline"
    | "lm_studio_timeout"
    | "vault_offline"
    | "disabled"
    | "no_model_loaded"
    | "invalid_config";
  ai_enabled: boolean;
  vault_online: boolean;
  vault_state: string;
  lm_studio_url: string;
  lm_studio_reachable: boolean;
  available_models: string[];
  selected_model: string | null;
  timeout_seconds: number;
  loopback_only: boolean;
  openai_sdk_installed: boolean;
  message: string;
}

export interface AIDraftItem {
  id: number;
  analysis_id: number;
  document_id: number | null;
  source_document: FinancialDocRef | null;
  analysis_type: string | null;
  model_name: string | null;
  extraction_status?: string;
  coverage?: AIAnalysisCoverage | null;
  analysis_warnings?: string[];
  pdf_attachments?: string[];
  target_entity_type: "quotation" | "deadline" | string;
  proposed_payload: Record<string, any>;
  citations: { page?: number; quote?: string; note?: string }[];
  review_status: "pending_review" | "verified" | "committed_provisional" | "rejected";
  committed_record_id: number | null;
  committed_deadline_verification_status: string | null;
  reviewed_at: string | null;
  created_at: string | null;
}

export interface AIAnalysisItem {
  id: number;
  document_id: number;
  source_document: FinancialDocRef | null;
  analysis_type: string;
  model_name: string;
  prompt_version: string;
  extraction_status?: "completed" | "extraction_failed" | string;
  coverage?: AIAnalysisCoverage | null;
  warnings?: string[];
  pdf_attachments?: string[];
  output_markdown: string;
  citations: { page?: number; quote?: string; note?: string }[];
  drafts: AIDraftItem[];
  created_at: string | null;
}

export interface QuotationComparisonResponse {
  base_currency: string;
  quotation_count: number;
  lowest_total_usd: number;
  highest_total_usd: number;
  average_total_usd: number;
  spread_usd: number;
  quotations: any[];
  groups: any[];
  provisional_ai_draft_count: number;
  provisional_ai_drafts: any[];
}

export interface ForecastAssumptionItem {
  id: number;
  jurisdiction_code: string;
  stage: string;
  description: string;
  currency: string;
  estimated_amount_original: number;
  estimated_amount_usd: number;
  annuity_year: number | null;
  source: string;
  notes: string | null;
  updated_at: string | null;
}

export interface ForecastScenarioItem {
  id: number;
  name: string;
  description: string | null;
  horizon_years: number;
  is_baseline: boolean;
  item_count: number;
  total_unweighted_usd: number;
  total_weighted_usd: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface ForecastScenarioSummary {
  base_currency: string;
  scenario: {
    id: number;
    name: string;
    description: string | null;
    horizon_years: number;
    is_baseline: boolean;
  };
  totals_usd: {
    item_count: number;
    unweighted_usd: number;
    weighted_usd: number;
  };
  by_year: Record<string, any>[];
  by_jurisdiction: any[];
  by_family: any[];
  by_stage: any[];
  items: any[];
}

export interface DocumentKeywordRule {
  document_type: string;
  keywords: string[];
}

export interface KeywordRulesResponse {
  rules: DocumentKeywordRule[];
  is_custom: boolean;
  available_document_types: string[];
  updated_at: string | null;
}

export interface FolderSubfolderMapping {
  subfolder_name: string;
  file_count: number;
  supported_file_count: number;
  mode: "existing" | "create_new" | "same_as" | "family" | "excluded";
  existing_application_id: number | null;
  same_as_subfolder?: string | null;
  parent_subfolder?: string | null;
  depth?: number;
  new_jurisdiction_code: string | null;
  new_application_type: string | null;
  new_title: string | null;
  requires_type_confirmation?: boolean;
  type_confirmed?: boolean;
  suggested_application_type?: string | null;
  guess_reason?: string;
}

export interface FolderImportPreviewFile {
  relative_path: string;
  filename: string;
  subfolder_name: string;
  file_size_bytes: number;
  extension: string;
  sha256_hash: string | null;
  status: "new" | "duplicate" | "unsupported";
  status_reason: string | null;
  duplicate_scope?: "none" | "vault" | "within_import";
  in_import_duplicate_paths?: string[];
  duplicate_of_document_id: number | null;
  duplicate_of_title: string | null;
  duplicate_of_relative_path: string | null;
  include: boolean;
  document_type: string;
  matched_keyword: string | null;
  document_date: string | null;
  document_date_source: "filename" | "pdf_metadata" | "docx_metadata" | "xlsx_metadata" | "none" | string;
  link_mode: "family" | "subfolder" | "application";
  link_application_id: number | null;
}

export interface FolderImportPreviewResponse {
  family: {
    id: number;
    internal_ref: string;
    title: string;
    short_name: string | null;
  };
  folder_path: string;
  vault_online: boolean;
  vault_state: string;
  backup_dir: string;
  existing_applications: {
    id: number;
    jurisdiction_code: string;
    application_type: string;
    application_number: string | null;
    title: string | null;
    status: string;
  }[];
  jurisdictions: { code: string; name: string }[];
  available_document_types: string[];
  subfolder_mappings: FolderSubfolderMapping[];
  files: FolderImportPreviewFile[];
  summary: {
    total_listed: number;
    new_count: number;
    duplicate_count: number;
    vault_duplicate_count?: number;
    in_import_duplicate_count?: number;
    unsupported_count: number;
    skipped_hidden_count: number;
    selected_by_default_count: number;
  };
}

export interface FolderImportCommitReport {
  family: { id: number; internal_ref: string; title: string };
  folder_path: string;
  completed_at: string;
  backup: {
    id: number;
    archive_path: string;
    archive_sha256: string;
    verification_status: string;
  };
  created_applications: {
    id: number;
    subfolder_name: string;
    jurisdiction_code: string;
    application_type: string;
    title: string | null;
    application_number: string | null;
    filing_date: string | null;
  }[];
  imported_documents: {
    id: number;
    title: string;
    original_filename: string;
    original_source_path: string | null;
    document_type: string;
    document_date: string | null;
    mime_type: string;
    vault_relative_path: string;
    sha256_hash: string;
    extraction_method: string | null;
    ocr_applied: boolean;
    family_ids: number[];
    application_ids: number[];
  }[];
  linked_existing_documents: {
    document_id: number;
    title: string;
    original_filename: string;
    source_relative_path: string;
    added_links: number;
  }[];
  counts: {
    imported_count: number;
    pdf_imported_count: number;
    docx_imported_count: number;
    xlsx_imported_count?: number;
    image_imported_count?: number;
    ocr_applied_count: number;
    linked_existing_count: number;
    created_applications_count: number;
    skipped_duplicates: number;
    skipped_unsupported: number;
    skipped_excluded: number;
  };
  no_financial_or_deadline_records_created: boolean;
}
