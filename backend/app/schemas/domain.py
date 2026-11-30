from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Jurisdictions ---
class JurisdictionOut(ORMModel):
    code: str
    name: str
    default_currency: str
    default_language: str
    notes: Optional[str] = None


class JurisdictionCreate(BaseModel):
    code: str = Field(min_length=2, max_length=20)
    name: str = Field(min_length=2, max_length=120)
    default_currency: str = Field(min_length=3, max_length=10)
    default_language: str = Field(default="English", max_length=40)
    notes: Optional[str] = None


# --- Families & Applications ---
class PatentFamilyCreate(BaseModel):
    internal_ref: str = Field(min_length=2, max_length=40)
    title: str = Field(min_length=2, max_length=300)
    short_name: Optional[str] = Field(default=None, max_length=120)
    technology_area: Optional[str] = Field(default=None, max_length=120)
    earliest_priority_date: Optional[date] = None
    confidentiality_level: Literal["unpublished_secret", "published"] = "unpublished_secret"
    overall_status: str = Field(default="active", max_length=40)
    notes: Optional[str] = None


class PatentFamilyUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=2, max_length=300)
    short_name: Optional[str] = Field(default=None, max_length=120)
    technology_area: Optional[str] = Field(default=None, max_length=120)
    earliest_priority_date: Optional[date] = None
    confidentiality_level: Optional[Literal["unpublished_secret", "published"]] = None
    overall_status: Optional[str] = Field(default=None, max_length=40)
    notes: Optional[str] = None


class PatentFamilyOut(ORMModel):
    id: int
    internal_ref: str
    title: str
    short_name: Optional[str] = None
    technology_area: Optional[str] = None
    earliest_priority_date: Optional[date] = None
    confidentiality_level: str
    overall_status: str
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class PatentApplicationCreate(BaseModel):
    family_id: int
    jurisdiction_code: str = Field(min_length=2, max_length=20)
    application_type: str = Field(min_length=2, max_length=40)
    application_number: Optional[str] = Field(default=None, max_length=80)
    publication_number: Optional[str] = Field(default=None, max_length=80)
    patent_number: Optional[str] = Field(default=None, max_length=80)
    title: Optional[str] = Field(default=None, max_length=300)
    filing_date: Optional[date] = None
    effective_priority_date: Optional[date] = None
    publication_date: Optional[date] = None
    grant_date: Optional[date] = None
    expiration_date: Optional[date] = None
    pta_pte_days: int = Field(default=0, ge=0)
    status: str = Field(default="drafting", max_length=40)
    entity_size: str = Field(default="small", max_length=30)
    notes: Optional[str] = None


class PatentApplicationUpdate(BaseModel):
    jurisdiction_code: Optional[str] = Field(default=None, min_length=2, max_length=20)
    application_type: Optional[str] = Field(default=None, min_length=2, max_length=40)
    application_number: Optional[str] = Field(default=None, max_length=80)
    publication_number: Optional[str] = Field(default=None, max_length=80)
    patent_number: Optional[str] = Field(default=None, max_length=80)
    title: Optional[str] = Field(default=None, max_length=300)
    filing_date: Optional[date] = None
    effective_priority_date: Optional[date] = None
    publication_date: Optional[date] = None
    grant_date: Optional[date] = None
    expiration_date: Optional[date] = None
    pta_pte_days: Optional[int] = Field(default=None, ge=0)
    status: Optional[str] = Field(default=None, max_length=40)
    entity_size: Optional[str] = Field(default=None, max_length=30)
    notes: Optional[str] = None


class PatentApplicationOut(ORMModel):
    id: int
    family_id: int
    jurisdiction_code: str
    application_type: str
    application_number: Optional[str] = None
    publication_number: Optional[str] = None
    patent_number: Optional[str] = None
    title: Optional[str] = None
    filing_date: Optional[date] = None
    effective_priority_date: Optional[date] = None
    publication_date: Optional[date] = None
    grant_date: Optional[date] = None
    expiration_date: Optional[date] = None
    pta_pte_days: int
    status: str
    entity_size: str
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class RelationshipCreate(BaseModel):
    parent_application_id: int
    child_application_id: int
    relationship_type: Literal[
        "priority_claim",
        "pct_national_phase",
        "continuation",
        "divisional",
        "cip",
        "ep_validation",
    ]
    relationship_date: Optional[date] = None
    notes: Optional[str] = None


class RelationshipOut(ORMModel):
    id: int
    parent_application_id: int
    child_application_id: int
    relationship_type: str
    relationship_date: Optional[date] = None
    notes: Optional[str] = None
    created_at: datetime


class ProsecutionEventCreate(BaseModel):
    event_type: str = Field(min_length=2, max_length=80)
    event_date: date
    mail_date: Optional[date] = None
    official_reference: Optional[str] = Field(default=None, max_length=120)
    summary: str = Field(min_length=2, max_length=300)
    notes: Optional[str] = None


class ProsecutionEventOut(ORMModel):
    id: int
    application_id: int
    event_type: str
    event_date: date
    mail_date: Optional[date] = None
    official_reference: Optional[str] = None
    summary: str
    notes: Optional[str] = None
    created_at: datetime


# --- Parties (Inventors, Applicants, Owners, Firms, Attorneys) ---
class PersonCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    email: Optional[str] = None
    phone: Optional[str] = None
    affiliation: Optional[str] = None
    country: Optional[str] = None
    notes: Optional[str] = None


class PersonOut(ORMModel):
    id: int
    full_name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    affiliation: Optional[str] = None
    country: Optional[str] = None
    notes: Optional[str] = None


class LegalEntityCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    entity_type: str = Field(default="company", max_length=40)
    country: Optional[str] = None
    registration_number: Optional[str] = None
    notes: Optional[str] = None


class LegalEntityOut(ORMModel):
    id: int
    name: str
    entity_type: str
    country: Optional[str] = None
    registration_number: Optional[str] = None
    notes: Optional[str] = None


class LawFirmCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    country: Optional[str] = None
    covered_jurisdictions: Optional[str] = None
    default_currency: str = Field(default="USD", max_length=10)
    billing_terms: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    address: Optional[str] = None
    website: Optional[str] = None
    notes: Optional[str] = None


class LawFirmUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    country: Optional[str] = None
    covered_jurisdictions: Optional[str] = None
    default_currency: Optional[str] = Field(default=None, max_length=10)
    billing_terms: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    address: Optional[str] = None
    website: Optional[str] = None
    notes: Optional[str] = None


class LawFirmOut(ORMModel):
    id: int
    name: str
    country: Optional[str] = None
    covered_jurisdictions: Optional[str] = None
    default_currency: str
    billing_terms: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    address: Optional[str] = None
    website: Optional[str] = None
    notes: Optional[str] = None


class AttorneyCreate(BaseModel):
    law_firm_id: int
    full_name: str = Field(min_length=2, max_length=160)
    role: str = Field(default="partner", max_length=40)
    email: Optional[str] = None
    phone: Optional[str] = None
    specialty: Optional[str] = None
    is_active: bool = True
    notes: Optional[str] = None


class AttorneyUpdate(BaseModel):
    law_firm_id: Optional[int] = None
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    role: Optional[str] = Field(default=None, max_length=40)
    email: Optional[str] = None
    phone: Optional[str] = None
    specialty: Optional[str] = None
    is_active: Optional[bool] = None
    notes: Optional[str] = None


class AttorneyOut(ORMModel):
    id: int
    law_firm_id: int
    full_name: str
    role: str
    email: Optional[str] = None
    phone: Optional[str] = None
    specialty: Optional[str] = None
    is_active: bool
    notes: Optional[str] = None


class PersonUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    email: Optional[str] = None
    phone: Optional[str] = None
    affiliation: Optional[str] = None
    country: Optional[str] = None
    notes: Optional[str] = None


class LegalEntityUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    entity_type: Optional[str] = Field(default=None, max_length=40)
    country: Optional[str] = None
    registration_number: Optional[str] = None
    notes: Optional[str] = None


class EndAttorneyAssignmentRequest(BaseModel):
    effective_to: Optional[date] = None
    notes: Optional[str] = None


class AddInventorRequest(BaseModel):
    person_id: int
    inventor_order: int = Field(default=1, ge=1)
    effective_from: Optional[date] = None
    notes: Optional[str] = None


class AddApplicantRequest(BaseModel):
    legal_entity_id: int
    jurisdiction_scope: Optional[str] = None
    effective_from: Optional[date] = None
    replace_existing_current: bool = False
    notes: Optional[str] = None


class OwnershipSlice(BaseModel):
    legal_entity_id: int
    ownership_share_pct: Decimal = Field(gt=Decimal("0"), le=Decimal("100"))
    recordation_ref: Optional[str] = None
    recorded_date: Optional[date] = None
    notes: Optional[str] = None


class OwnershipTransferRequest(BaseModel):
    effective_date: date
    transfer_type: Literal[
        "original_assignment",
        "reassignment",
        "merger",
        "co_ownership",
        "correction",
    ] = "reassignment"
    new_owners: list[OwnershipSlice] = Field(min_length=1)
    close_previous_current: bool = True
    notes: Optional[str] = None


class AssignAttorneyRequest(BaseModel):
    attorney_id: int
    law_firm_id: Optional[int] = None
    role: str = Field(default="lead_counsel", max_length=40)
    attorney_docket_number: Optional[str] = None
    is_primary: bool = False
    effective_from: Optional[date] = None
    replace_current_for_role: bool = False
    notes: Optional[str] = None


# --- Deadline Rules & Deadlines ---
class DeadlineRuleCreate(BaseModel):
    rule_code: str = Field(min_length=2, max_length=80)
    jurisdiction_code: str = Field(min_length=2, max_length=20)
    name: str = Field(min_length=2, max_length=200)
    deadline_type: str = Field(min_length=2, max_length=80)
    classification: Literal[
        "statutory_non_extendable",
        "statutory_extendable",
        "annuity",
        "procedural",
    ]
    trigger_event_type: str = Field(min_length=2, max_length=80)
    period_value: int = Field(ge=0)
    period_unit: Literal["days", "months", "years"]
    extension_period_value: Optional[int] = Field(default=None, ge=0)
    extension_period_unit: Optional[Literal["days", "months", "years"]] = None
    calculation_notes: Optional[str] = None
    legal_basis: str = Field(min_length=2, max_length=300)
    official_source: str = Field(min_length=2, max_length=300)
    official_source_url: Optional[str] = None
    effective_from: date
    effective_to: Optional[date] = None
    verification_status: Literal["draft", "verified", "deprecated"] = "draft"
    verification_notes: Optional[str] = None


class DeadlineRuleSupersedeRequest(BaseModel):
    new_effective_from: date
    period_value: int = Field(ge=0)
    period_unit: Literal["days", "months", "years"]
    extension_period_value: Optional[int] = Field(default=None, ge=0)
    extension_period_unit: Optional[Literal["days", "months", "years"]] = None
    name: Optional[str] = None
    calculation_notes: Optional[str] = None
    legal_basis: str = Field(min_length=2, max_length=300)
    official_source: str = Field(min_length=2, max_length=300)
    official_source_url: Optional[str] = None
    verification_status: Literal["draft", "verified"] = "draft"
    verification_notes: Optional[str] = None


class DeadlineRuleVerifyRequest(BaseModel):
    legal_basis: Optional[str] = Field(default=None, max_length=300)
    official_source: Optional[str] = Field(default=None, max_length=300)
    official_source_url: Optional[str] = Field(default=None, max_length=500)
    verification_notes: Optional[str] = None


class DeadlineRuleUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    deadline_type: Optional[str] = Field(default=None, min_length=2, max_length=80)
    classification: Optional[
        Literal["statutory_non_extendable", "statutory_extendable", "annuity", "procedural"]
    ] = None
    trigger_event_type: Optional[str] = Field(default=None, min_length=2, max_length=80)
    period_value: Optional[int] = Field(default=None, ge=0)
    period_unit: Optional[Literal["days", "months", "years"]] = None
    extension_period_value: Optional[int] = Field(default=None, ge=0)
    extension_period_unit: Optional[Literal["days", "months", "years"]] = None
    calculation_notes: Optional[str] = None
    legal_basis: Optional[str] = Field(default=None, min_length=2, max_length=300)
    official_source: Optional[str] = Field(default=None, min_length=2, max_length=300)
    official_source_url: Optional[str] = None
    effective_from: Optional[date] = None
    verification_notes: Optional[str] = None


class DeadlineRuleOut(ORMModel):
    id: int
    rule_code: str
    jurisdiction_code: str
    name: str
    deadline_type: str
    classification: str
    trigger_event_type: str
    period_value: int
    period_unit: str
    extension_period_value: Optional[int] = None
    extension_period_unit: Optional[str] = None
    calculation_notes: Optional[str] = None
    legal_basis: str
    official_source: str
    official_source_url: Optional[str] = None
    effective_from: date
    effective_to: Optional[date] = None
    superseded_by_rule_id: Optional[int] = None
    verification_status: str
    verified_at: Optional[datetime] = None
    verification_notes: Optional[str] = None


class DeadlineCreate(BaseModel):
    application_id: int
    prosecution_event_id: Optional[int] = None
    rule_id: Optional[int] = None
    title: str = Field(min_length=2, max_length=240)
    classification: Literal[
        "statutory_non_extendable",
        "statutory_extendable",
        "annuity",
        "internal_reminder",
    ]
    due_date: date
    final_extended_date: Optional[date] = None
    source_type: Literal["manual", "rule_generated", "ai_extracted"] = "manual"
    verification_status: Literal["provisional", "verified"] = "provisional"
    reminder_days_json: str = "[90,60,30,7]"
    notes: Optional[str] = None


class DeadlineManualEditRequest(BaseModel):
    reason: str = Field(min_length=4, max_length=500)
    title: Optional[str] = Field(default=None, min_length=2, max_length=240)
    classification: Optional[
        Literal[
            "statutory_non_extendable",
            "statutory_extendable",
            "annuity",
            "internal_reminder",
        ]
    ] = None
    due_date: Optional[date] = None
    final_extended_date: Optional[date] = None
    status: Optional[Literal["upcoming", "completed", "waived", "missed"]] = None
    reminder_days_json: Optional[str] = None
    notes: Optional[str] = None


class DeadlineCancelRequest(BaseModel):
    reason: str = Field(default="Cancelled / waived by user", min_length=4, max_length=500)


class DeadlineCompleteRequest(BaseModel):
    reason: str = Field(default="Completed by user", min_length=2, max_length=300)


class DeadlineGenerateRequest(BaseModel):
    rule_ids: Optional[list[int]] = None
    include_pct_targets: bool = True


class DeadlineOut(ORMModel):
    id: int
    application_id: int
    prosecution_event_id: Optional[int] = None
    rule_id: Optional[int] = None
    title: str
    classification: str
    due_date: date
    final_extended_date: Optional[date] = None
    status: str
    source_type: str
    verification_status: str
    verified_at: Optional[datetime] = None
    reminder_days_json: str
    gcal_sync_enabled: bool
    gcal_privacy_mode: str
    gcal_event_id: Optional[str] = None
    gcal_last_synced_at: Optional[datetime] = None
    gcal_sync_hash: Optional[str] = None
    notes: Optional[str] = None


# --- Storage & Backups ---
class VaultConfigureRequest(BaseModel):
    new_vault_path: str = Field(min_length=1)
    mode: Literal["reconnect", "initialize_new"] = "reconnect"
    confirm_reset_vault: bool = False


class DatabaseRelocateRequest(BaseModel):
    new_database_path: str = Field(min_length=1)


class BackupCreateRequest(BaseModel):
    target_dir: Optional[str] = None
    include_vault: bool = True
    secondary_copy_dir: Optional[str] = None
    notes: Optional[str] = None


class BackupVerifyRequest(BaseModel):
    archive_path: str = Field(min_length=1)


class BackupTestRestoreRequest(BaseModel):
    archive_path: str = Field(min_length=1)
    restore_dir: Optional[str] = None
    keep_restored_files: bool = False


# --- Documents (Phase 2) ---
class DocumentUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=240)
    document_type: Optional[str] = Field(default=None, min_length=1, max_length=60)
    document_date: Optional[date] = None
    tags: Optional[str] = Field(default=None, max_length=300)
    notes: Optional[str] = None
    is_confidential: Optional[bool] = None
    exclude_from_ai_index: Optional[bool] = None


class DocumentLinkRequest(BaseModel):
    family_ids: list[int] = Field(default_factory=list)
    application_ids: list[int] = Field(default_factory=list)
    link_role: str = Field(default="associated", max_length=60)


# --- Financial Ledger (Phase 3) ---
class ExchangeRateCreate(BaseModel):
    from_currency: str = Field(min_length=3, max_length=10)
    rate: Decimal = Field(gt=Decimal("0"))
    effective_date: date
    source: str = Field(default="manual", min_length=2, max_length=60)
    notes: Optional[str] = None


class ExchangeRateOut(ORMModel):
    id: int
    from_currency: str
    to_currency: str
    rate: Decimal
    effective_date: date
    source: str
    notes: Optional[str] = None
    created_at: datetime


class QuotationLineItemIn(BaseModel):
    application_id: Optional[int] = None
    fee_category: str = Field(default="attorney_fee", min_length=2, max_length=40)
    description: str = Field(min_length=2, max_length=240)
    amount_original: Decimal = Field(ge=Decimal("0"))
    is_estimate: bool = True


class QuotationCreate(BaseModel):
    law_firm_id: int
    attorney_id: Optional[int] = None
    family_id: Optional[int] = None
    application_id: Optional[int] = None
    jurisdiction_code: str = Field(min_length=2, max_length=20)
    stage: str = Field(min_length=2, max_length=80)
    quote_reference: Optional[str] = Field(default=None, max_length=80)
    quote_date: date
    valid_until: Optional[date] = None
    currency: str = Field(min_length=3, max_length=10)
    fx_rate_to_usd: Optional[Decimal] = Field(default=None, gt=Decimal("0"))
    fx_rate_date: Optional[date] = None
    status: Literal["received", "under_review", "selected", "declined", "expired"] = "received"
    source_document_id: Optional[int] = None
    notes: Optional[str] = None
    line_items: list[QuotationLineItemIn] = Field(min_length=1)


class QuotationUpdate(BaseModel):
    status: Optional[Literal["received", "under_review", "selected", "declined", "expired"]] = None
    source_document_id: Optional[int] = None
    valid_until: Optional[date] = None
    notes: Optional[str] = None


class CostApprovalLineItemIn(BaseModel):
    quotation_line_item_id: Optional[int] = None
    application_id: Optional[int] = None
    fee_category: str = Field(default="attorney_fee", min_length=2, max_length=40)
    stage: str = Field(default="Prosecution", min_length=2, max_length=80)
    description: str = Field(min_length=2, max_length=240)
    approved_amount_original: Decimal = Field(ge=Decimal("0"))


class CostApprovalCreate(BaseModel):
    quotation_id: Optional[int] = None
    law_firm_id: int
    attorney_id: Optional[int] = None
    family_id: Optional[int] = None
    approval_date: date
    description: str = Field(min_length=2, max_length=240)
    currency: str = Field(min_length=3, max_length=10)
    fx_rate_to_usd: Optional[Decimal] = Field(default=None, gt=Decimal("0"))
    status: Literal["approved", "partially_invoiced", "fully_invoiced", "cancelled"] = "approved"
    source_document_id: Optional[int] = None
    notes: Optional[str] = None
    mark_quotation_selected: bool = True
    line_items: list[CostApprovalLineItemIn] = Field(min_length=1)


class CostApprovalUpdate(BaseModel):
    status: Optional[Literal["approved", "partially_invoiced", "fully_invoiced", "cancelled"]] = None
    source_document_id: Optional[int] = None
    notes: Optional[str] = None


class InvoiceLineItemIn(BaseModel):
    application_id: Optional[int] = None
    family_id: Optional[int] = None
    cost_approval_line_item_id: Optional[int] = None
    fee_category: str = Field(default="attorney_fee", min_length=2, max_length=40)
    stage: str = Field(default="Prosecution", min_length=2, max_length=80)
    description: str = Field(min_length=2, max_length=240)
    amount_original: Decimal = Field(ge=Decimal("0"))


class InvoiceCreate(BaseModel):
    law_firm_id: int
    attorney_id: Optional[int] = None
    quotation_id: Optional[int] = None
    cost_approval_id: Optional[int] = None
    invoice_number: str = Field(min_length=1, max_length=80)
    invoice_date: date
    due_date: Optional[date] = None
    currency: str = Field(min_length=3, max_length=10)
    fx_rate_to_usd: Optional[Decimal] = Field(default=None, gt=Decimal("0"))
    fx_rate_date: Optional[date] = None
    tax_original: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    source_document_id: Optional[int] = None
    notes: Optional[str] = None
    line_items: list[InvoiceLineItemIn] = Field(min_length=1)


class InvoiceUpdate(BaseModel):
    due_date: Optional[date] = None
    source_document_id: Optional[int] = None
    attorney_id: Optional[int] = None
    quotation_id: Optional[int] = None
    cost_approval_id: Optional[int] = None
    status: Optional[Literal["received", "approved", "partially_paid", "paid", "disputed", "cancelled"]] = None
    notes: Optional[str] = None


class PaymentAllocationIn(BaseModel):
    invoice_id: int
    allocated_original: Decimal = Field(gt=Decimal("0"))


class PaymentCreate(BaseModel):
    payment_date: date
    payment_method: str = Field(default="wire_transfer", min_length=2, max_length=60)
    currency_paid: str = Field(min_length=3, max_length=10)
    amount_paid_original: Decimal = Field(gt=Decimal("0"))
    actual_fx_rate_to_usd: Optional[Decimal] = Field(default=None, gt=Decimal("0"))
    bank_fee_usd: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    reference_number: Optional[str] = Field(default=None, max_length=120)
    receipt_document_id: Optional[int] = None
    notes: Optional[str] = None
    allocations: list[PaymentAllocationIn] = Field(min_length=1)


# --- Google Calendar Integration (Phase 4) ---
class CalendarSettingsUpdate(BaseModel):
    is_enabled: Optional[bool] = None
    calendar_id: Optional[str] = Field(default=None, min_length=1, max_length=200)
    calendar_summary: Optional[str] = Field(default=None, max_length=200)
    client_id: Optional[str] = Field(default=None, max_length=240)
    allow_provisional_sync: Optional[bool] = None
    include_deadline_title: Optional[bool] = None
    include_application_number: Optional[bool] = None
    include_patent_title: Optional[bool] = None
    create_advance_reminder_events: Optional[bool] = None


class CalendarAuthStartRequest(BaseModel):
    client_id: str = Field(min_length=4, max_length=240)
    client_secret: Optional[str] = Field(default=None, max_length=240)
    redirect_uri: str = Field(min_length=10, max_length=500)
    calendar_id: str = Field(default="primary", min_length=1, max_length=200)
    explicit_user_consent: bool = False


class CalendarSelectionRequest(BaseModel):
    deadline_ids: list[int] = Field(min_length=1)
    gcal_sync_enabled: bool


class CalendarSyncRequest(BaseModel):
    deadline_ids: Optional[list[int]] = None


# --- Local LM Studio AI Analysis & Extraction (Phase 5) ---
class AISettingsUpdate(BaseModel):
    ai_enabled: Optional[bool] = None
    lm_studio_url: Optional[str] = Field(default=None, min_length=10, max_length=240)
    ai_selected_model: Optional[str] = Field(default=None, max_length=200)
    ai_timeout_seconds: Optional[float] = Field(default=None, ge=5.0, le=300.0)


class AIDocumentAnalyzeRequest(BaseModel):
    analysis_type: Literal[
        "general_summary",
        "office_action_review",
        "extract_deadlines",
        "extract_quotation",
    ] = "general_summary"
    custom_prompt: Optional[str] = Field(default=None, max_length=2000)
    model: Optional[str] = Field(default=None, max_length=200)


class AIQuotationPdfExtractRequest(BaseModel):
    document_id: int
    family_id: Optional[int] = None
    application_id: Optional[int] = None
    model: Optional[str] = Field(default=None, max_length=200)


class AIEmailExtractRequest(BaseModel):
    email_text: str = Field(min_length=5)
    subject: Optional[str] = Field(default=None, max_length=240)
    sender: Optional[str] = Field(default=None, max_length=240)
    email_date: Optional[date] = None
    family_id: Optional[int] = None
    application_id: Optional[int] = None
    model: Optional[str] = Field(default=None, max_length=200)


class AIDraftVerifyRequest(BaseModel):
    overrides: Optional[dict[str, Any]] = None
    notes: Optional[str] = None


class AIDraftRejectRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=500)


# --- Future Expenditure Forecasting (Phase 5) ---
class ForecastAssumptionCreate(BaseModel):
    jurisdiction_code: str = Field(min_length=2, max_length=20)
    stage: str = Field(min_length=2, max_length=80)
    description: str = Field(min_length=2, max_length=240)
    currency: str = Field(min_length=3, max_length=10)
    estimated_amount_original: Decimal = Field(ge=Decimal("0"))
    fx_rate_to_usd: Optional[Decimal] = Field(default=None, gt=Decimal("0"))
    annuity_year: Optional[int] = Field(default=None, ge=1, le=25)
    source: str = Field(default="manual", min_length=2, max_length=80)
    notes: Optional[str] = None


class ForecastAssumptionUpdate(BaseModel):
    stage: Optional[str] = Field(default=None, min_length=2, max_length=80)
    description: Optional[str] = Field(default=None, min_length=2, max_length=240)
    currency: Optional[str] = Field(default=None, min_length=3, max_length=10)
    estimated_amount_original: Optional[Decimal] = Field(default=None, ge=Decimal("0"))
    fx_rate_to_usd: Optional[Decimal] = Field(default=None, gt=Decimal("0"))
    annuity_year: Optional[int] = Field(default=None, ge=1, le=25)
    source: Optional[str] = Field(default=None, min_length=2, max_length=80)
    notes: Optional[str] = None


class ForecastScenarioCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: Optional[str] = None
    horizon_years: int = Field(default=5, ge=1, le=20)
    is_baseline: bool = False


class ForecastScenarioUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    description: Optional[str] = None
    horizon_years: Optional[int] = Field(default=None, ge=1, le=20)
    is_baseline: Optional[bool] = None


class ForecastGenerateRequest(BaseModel):
    replace_existing: bool = True
    target_national_jurisdictions: Optional[list[str]] = None
    cost_multiplier: Decimal = Field(default=Decimal("1.0"), gt=Decimal("0"), le=Decimal("5.0"))


class ForecastItemCreate(BaseModel):
    family_id: Optional[int] = None
    application_id: Optional[int] = None
    jurisdiction_code: str = Field(min_length=2, max_length=20)
    stage: str = Field(min_length=2, max_length=80)
    projected_date: date
    currency: str = Field(min_length=3, max_length=10)
    estimated_original: Decimal = Field(ge=Decimal("0"))
    fx_rate_to_usd: Optional[Decimal] = Field(default=None, gt=Decimal("0"))
    probability_pct: int = Field(default=100, ge=0, le=100)
    notes: Optional[str] = None


class ForecastItemUpdate(BaseModel):
    family_id: Optional[int] = None
    application_id: Optional[int] = None
    jurisdiction_code: Optional[str] = Field(default=None, min_length=2, max_length=20)
    stage: Optional[str] = Field(default=None, min_length=2, max_length=80)
    projected_date: Optional[date] = None
    currency: Optional[str] = Field(default=None, min_length=3, max_length=10)
    estimated_original: Optional[Decimal] = Field(default=None, ge=Decimal("0"))
    fx_rate_to_usd: Optional[Decimal] = Field(default=None, gt=Decimal("0"))
    probability_pct: Optional[int] = Field(default=None, ge=0, le=100)
    notes: Optional[str] = None


# --- Folder Importer & Configurable Keyword Rules (Phase 7) ---
class KeywordRuleItem(BaseModel):
    document_type: str = Field(min_length=1, max_length=60)
    keywords: list[str] = Field(default_factory=list)


class KeywordRulesUpdateRequest(BaseModel):
    rules: list[KeywordRuleItem] = Field(default_factory=list)


class FolderImportPreviewRequest(BaseModel):
    family_id: int
    folder_path: str = Field(min_length=1, max_length=1000)


class SubfolderMappingCommitItem(BaseModel):
    subfolder_name: str = Field(min_length=1, max_length=1000)
    mode: Literal["existing", "create_new", "same_as", "family", "excluded"] = "family"
    existing_application_id: Optional[int] = None
    same_as_subfolder: Optional[str] = Field(default=None, max_length=1000)
    new_jurisdiction_code: Optional[str] = Field(default=None, max_length=20)
    new_application_type: Optional[str] = Field(default=None, max_length=40)
    new_title: Optional[str] = Field(default=None, max_length=300)
    requires_type_confirmation: bool = False
    type_confirmed: bool = False


class FolderImportFileCommitItem(BaseModel):
    relative_path: str = Field(min_length=1, max_length=1000)
    subfolder_name: str = ""
    status: str = "new"
    include: bool = True
    document_type: str = Field(default="Other", min_length=1, max_length=60)
    document_date: Optional[date] = None
    link_mode: Literal["family", "subfolder", "application"] = "family"
    link_application_id: Optional[int] = None


class FolderImportCommitRequest(BaseModel):
    family_id: int
    folder_path: str = Field(min_length=1, max_length=1000)
    subfolder_mappings: list[SubfolderMappingCommitItem] = Field(default_factory=list)
    files: list[FolderImportFileCommitItem] = Field(default_factory=list)
