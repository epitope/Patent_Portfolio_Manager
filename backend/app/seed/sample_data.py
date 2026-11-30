from __future__ import annotations

import json
import os
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pymupdf
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import load_config
from app.core.database import get_session_factory, sha256_file
from app.core.migrations import run_migrations
from app.core.vault import check_vault_health, initialize_vault
from app.models.deadlines import Deadline, DeadlineChangeLog, DeadlineRule
from app.models.documents_system import Document, DocumentChunk, DocumentLink
from app.models.financials import (
    CostApproval,
    CostApprovalLineItem,
    ExchangeRate,
    ForecastScenario,
    Invoice,
    InvoiceLineItem,
    Payment,
    PaymentAllocation,
    Quotation,
    QuotationLineItem,
)
from app.models.parties import (
    ApplicationApplicant,
    ApplicationAttorney,
    ApplicationInventor,
    ApplicationOwnership,
    Attorney,
    LawFirm,
    LegalEntity,
    Person,
)
from app.models.portfolio import (
    ApplicationRelationship,
    Jurisdiction,
    PatentApplication,
    PatentFamily,
    ProsecutionEvent,
)

JURISDICTIONS = [
    ("USPTO", "United States Patent and Trademark Office", "USD", "English", "30-month PCT national stage; small/micro entity fees."),
    ("EPO", "European Patent Office", "EUR", "English/French/German", "31-month PCT regional phase; post-grant Unitary Patent / validations."),
    ("CIPO", "Canadian Intellectual Property Office", "CAD", "English/French", "30-month PCT national phase; request for exam within 4 years (post-2019)."),
    ("WIPO", "World Intellectual Property Organization (PCT)", "CHF", "English", "International phase PCT receiving/searching authority."),
    ("IPOS", "Intellectual Property Office of Singapore", "SGD", "English", "30-month PCT national phase; ASPEC/PPH options."),
    ("CNIPA", "China National Intellectual Property Administration", "CNY", "Chinese", "30-month PCT national phase; Chinese translation required."),
    ("IPVN", "Intellectual Property Office of Viet Nam", "VND", "Vietnamese", "31-month PCT national phase; Vietnamese translation required."),
    ("IPIN", "Indian Patent Office (CGPDTM)", "INR", "English", "31-month PCT national phase; startup/small entity discount."),
]


def _write_sample_pdf(target_path: Path, title: str, lines: list[str]) -> tuple[int, str, str]:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 55), "FICTIONAL SAMPLE DOCUMENT - FOR TESTING ONLY", fontsize=11, color=(0.75, 0.15, 0.15))
    page.insert_text((50, 85), title, fontsize=15, color=(0.1, 0.2, 0.35))
    y = 120
    for line in lines:
        page.insert_text((50, y), line, fontsize=10.5, color=(0.15, 0.15, 0.15))
        y += 18
    tmp_path = target_path.with_suffix(".pdf.tmp")
    doc.save(str(tmp_path))
    doc.close()
    os.replace(tmp_path, target_path)
    extracted = title + "\n" + "\n".join(lines)
    return target_path.stat().st_size, sha256_file(target_path), extracted


def seed_all(db: Session, create_sample_pdfs: bool = True) -> dict[str, Any]:
    # 1. Seed Jurisdictions (always idempotent)
    for code, name, curr, lang, notes in JURISDICTIONS:
        if not db.get(Jurisdiction, code):
            db.add(Jurisdiction(code=code, name=name, default_currency=curr, default_language=lang, notes=notes))
    db.flush()

    # Check if sample families already exist
    existing = db.execute(select(PatentFamily).where(PatentFamily.internal_ref == "PF-001")).scalar_one_or_none()
    if existing:
        return {"seeded": False, "message": "Sample data already present."}

    now = datetime.now(timezone.utc)

    # 2. Seed Configurable Jurisdiction Deadline Rules (ALL marked unverified sample test data)
    sample_rule_note = (
        "UNVERIFIED SAMPLE TEST DATA — confirm against official patent office source or counsel before relying on this rule."
    )
    cipo_hist = DeadlineRule(
        rule_code="CIPO_REQ_EXAM",
        jurisdiction_code="CIPO",
        name="Request for Examination (Pre-2019 Historical Sample Rule)",
        deadline_type="request_for_examination",
        classification="statutory_non_extendable",
        trigger_event_type="Filing",
        period_value=5,
        period_unit="years",
        calculation_notes="Applies to Canadian applications with filing date prior to 2019-10-30.",
        legal_basis="Canadian Patent Rules (pre-2019), s. 96(1) (Sample)",
        official_source="CIPO Manual of Patent Office Practice (Archived Sample)",
        official_source_url="https://ised-isde.canada.ca/site/canadian-intellectual-property-office/en",
        effective_from=date(1996, 10, 1),
        effective_to=date(2019, 10, 29),
        verification_status="draft",
        verified_at=None,
        verification_notes=sample_rule_note,
    )
    db.add(cipo_hist)
    db.flush()

    cipo_curr = DeadlineRule(
        rule_code="CIPO_REQ_EXAM",
        jurisdiction_code="CIPO",
        name="Request for Examination (Current Sample Rule)",
        deadline_type="request_for_examination",
        classification="statutory_non_extendable",
        trigger_event_type="Filing",
        period_value=4,
        period_unit="years",
        calculation_notes="Applies to Canadian applications with filing date on or after 2019-10-30.",
        legal_basis="Canadian Patent Rules SOR/2019-251, s. 81(1) (Sample)",
        official_source="CIPO Manual of Patent Office Practice (Sample)",
        official_source_url="https://ised-isde.canada.ca/site/canadian-intellectual-property-office/en",
        effective_from=date(2019, 10, 30),
        effective_to=None,
        verification_status="draft",
        verified_at=None,
        verification_notes=sample_rule_note,
    )
    db.add(cipo_curr)
    db.flush()
    cipo_hist.superseded_by_rule_id = cipo_curr.id

    rules = [
        DeadlineRule(
            rule_code="PARIS_PRIORITY_12M",
            jurisdiction_code="WIPO",
            name="12-Month Paris Convention / PCT Priority Deadline (Sample)",
            deadline_type="priority_filing",
            classification="statutory_non_extendable",
            trigger_event_type="Filing",
            period_value=12,
            period_unit="months",
            calculation_notes="File PCT or Paris convention foreign applications within 12 months of earliest provisional.",
            legal_basis="Paris Convention Art. 4C(1) / PCT Art. 8 (Sample)",
            official_source="WIPO PCT Applicant's Guide (Sample)",
            official_source_url="https://www.wipo.int/pct/en/guide/",
            effective_from=date(1978, 1, 24),
            verification_status="draft",
            verification_notes=sample_rule_note,
        ),
        DeadlineRule(
            rule_code="USPTO_PCT_NAT_PHASE",
            jurisdiction_code="USPTO",
            name="US National Stage Entry (30 Months - Sample)",
            deadline_type="pct_national_phase",
            classification="statutory_non_extendable",
            trigger_event_type="PCT_PRIORITY_DATE",
            period_value=30,
            period_unit="months",
            legal_basis="35 U.S.C. 371(b) / 37 CFR 1.495 (Sample)",
            official_source="USPTO MPEP Chapter 1893 (Sample)",
            official_source_url="https://www.uspto.gov/web/offices/pac/mpep/s1893.html",
            effective_from=date(2002, 4, 1),
            verification_status="draft",
            verification_notes=sample_rule_note,
        ),
        DeadlineRule(
            rule_code="CIPO_PCT_NAT_PHASE",
            jurisdiction_code="CIPO",
            name="Canada National Phase Entry (30 Months - Sample)",
            deadline_type="pct_national_phase",
            classification="statutory_extendable",
            trigger_event_type="PCT_PRIORITY_DATE",
            period_value=30,
            period_unit="months",
            extension_period_value=12,
            extension_period_unit="months",
            calculation_notes="Late entry up to 42 months available with late fee & unintentionality statement.",
            legal_basis="Canadian Patent Rules SOR/2019-251, s. 154(1)-(3) (Sample)",
            official_source="CIPO PCT National Phase Guide (Sample)",
            effective_from=date(2019, 10, 30),
            verification_status="draft",
            verification_notes=sample_rule_note,
        ),
        DeadlineRule(
            rule_code="IPOS_PCT_NAT_PHASE",
            jurisdiction_code="IPOS",
            name="Singapore National Phase Entry (30 Months - Sample)",
            deadline_type="pct_national_phase",
            classification="statutory_non_extendable",
            trigger_event_type="PCT_PRIORITY_DATE",
            period_value=30,
            period_unit="months",
            legal_basis="Singapore Patents Act s. 86 / Patents Rules r. 86 (Sample)",
            official_source="IPOS Patents Practice Guidelines (Sample)",
            effective_from=date(1995, 2, 23),
            verification_status="draft",
            verification_notes=sample_rule_note,
        ),
        DeadlineRule(
            rule_code="CNIPA_PCT_NAT_PHASE",
            jurisdiction_code="CNIPA",
            name="China National Phase Entry (30 Months - Sample)",
            deadline_type="pct_national_phase",
            classification="statutory_extendable",
            trigger_event_type="PCT_PRIORITY_DATE",
            period_value=30,
            period_unit="months",
            extension_period_value=2,
            extension_period_unit="months",
            calculation_notes="2-month grace period available upon payment of late entry surcharge.",
            legal_basis="Implementing Regulations of PRC Patent Law, Rule 119 (Sample)",
            official_source="CNIPA Guidelines for Patent Examination (Sample)",
            effective_from=date(2024, 1, 20),
            verification_status="draft",
            verification_notes=sample_rule_note,
        ),
        DeadlineRule(
            rule_code="EPO_PCT_NAT_PHASE",
            jurisdiction_code="EPO",
            name="European Regional Phase Entry (31 Months - Sample)",
            deadline_type="pct_national_phase",
            classification="statutory_non_extendable",
            trigger_event_type="PCT_PRIORITY_DATE",
            period_value=31,
            period_unit="months",
            legal_basis="EPC Rule 159(1) (Sample)",
            official_source="EPO Euro-PCT Guide (Sample)",
            official_source_url="https://www.epo.org/en/legal/guide-pct",
            effective_from=date(2007, 12, 13),
            verification_status="draft",
            verification_notes=sample_rule_note,
        ),
        DeadlineRule(
            rule_code="IPIN_PCT_NAT_PHASE",
            jurisdiction_code="IPIN",
            name="India National Phase Entry (31 Months - Sample)",
            deadline_type="pct_national_phase",
            classification="statutory_non_extendable",
            trigger_event_type="PCT_PRIORITY_DATE",
            period_value=31,
            period_unit="months",
            legal_basis="Indian Patents Rules 2003, Rule 20(4)(i) (Sample)",
            official_source="CGPDTM Manual of Patent Office Practice and Procedure (Sample)",
            effective_from=date(2005, 1, 1),
            verification_status="draft",
            verification_notes=sample_rule_note,
        ),
        DeadlineRule(
            rule_code="IPVN_PCT_NAT_PHASE",
            jurisdiction_code="IPVN",
            name="Viet Nam National Phase Entry (31 Months - Sample)",
            deadline_type="pct_national_phase",
            classification="statutory_non_extendable",
            trigger_event_type="PCT_PRIORITY_DATE",
            period_value=31,
            period_unit="months",
            legal_basis="Circular No. 23/2023/TT-BKHCN, Art. 27 (Sample)",
            official_source="IP Viet Nam Examination Guidelines (Sample)",
            effective_from=date(2023, 11, 30),
            verification_status="draft",
            verification_notes=sample_rule_note,
        ),
        DeadlineRule(
            rule_code="USPTO_OA_RESPONSE",
            jurisdiction_code="USPTO",
            name="USPTO Non-Final Office Action Response (3m + 3m ext. - Sample)",
            deadline_type="office_action_response",
            classification="statutory_extendable",
            trigger_event_type="Office Action Mailed",
            period_value=3,
            period_unit="months",
            extension_period_value=3,
            extension_period_unit="months",
            calculation_notes="3-month shortened statutory period; extendable up to 6 months max under 37 CFR 1.136(a).",
            legal_basis="35 U.S.C. 133 / 37 CFR 1.134 & 1.136(a) (Sample)",
            official_source="USPTO MPEP 710.02(b) (Sample)",
            effective_from=date(1995, 6, 8),
            verification_status="draft",
            verification_notes=sample_rule_note,
        ),
        DeadlineRule(
            rule_code="EPO_OA_RESPONSE",
            jurisdiction_code="EPO",
            name="EPO Art. 94(3) Communication Response (Sample)",
            deadline_type="office_action_response",
            classification="statutory_extendable",
            trigger_event_type="Office Action Mailed",
            period_value=4,
            period_unit="months",
            extension_period_value=2,
            extension_period_unit="months",
            legal_basis="EPC Art. 94(3) & Rule 132(2) (Sample)",
            official_source="EPO Guidelines for Examination E-VIII, 1.6 (Sample)",
            effective_from=date(2007, 12, 13),
            verification_status="draft",
            verification_notes=sample_rule_note,
        ),
        DeadlineRule(
            rule_code="IPOS_REQ_EXAM",
            jurisdiction_code="IPOS",
            name="IPOS Request for Examination (36 Months from Priority - Sample)",
            deadline_type="request_for_examination",
            classification="statutory_non_extendable",
            trigger_event_type="Priority Date",
            period_value=36,
            period_unit="months",
            legal_basis="Singapore Patents Act s. 29 / Rules r. 43 (Sample)",
            official_source="IPOS Patent Examination Guidelines (Sample)",
            effective_from=date(2014, 2, 14),
            verification_status="draft",
            verification_notes=sample_rule_note,
        ),
        DeadlineRule(
            rule_code="CNIPA_REQ_EXAM",
            jurisdiction_code="CNIPA",
            name="CNIPA Substantive Examination Request (3 Years from Priority - Sample)",
            deadline_type="request_for_examination",
            classification="statutory_non_extendable",
            trigger_event_type="Priority Date",
            period_value=3,
            period_unit="years",
            legal_basis="PRC Patent Law Art. 35 (Sample)",
            official_source="CNIPA Guidelines for Patent Examination (Sample)",
            effective_from=date(2009, 10, 1),
            verification_status="draft",
            verification_notes=sample_rule_note,
        ),
    ]
    db.add_all(rules)
    db.flush()
    rule_map = {r.rule_code: r for r in rules}

    # 3. Seed Fictional People, Legal Entities, Law Firms, Attorneys
    inv1 = Person(full_name="Dr. Maya Lin (Fictional)", email="maya.lin@samplebio.example", affiliation="Sample BioLabs Inc.", country="USA")
    inv2 = Person(full_name="Dr. Samuel Okafor (Fictional)", email="s.okafor@samplebio.example", affiliation="Sample BioLabs Inc.", country="Canada")
    inv3 = Person(full_name="Dr. Priya Nair (Fictional)", email="p.nair@samplebio.example", affiliation="Sample BioLabs Inc.", country="Singapore")
    db.add_all([inv1, inv2, inv3])

    ent_company = LegalEntity(name="Sample BioLabs Inc. (Fictional)", entity_type="company", country="USA", registration_number="DE-8841209")
    ent_founders = LegalEntity(name="Sample BioLabs Founders Trust (Fictional)", entity_type="research_institute", country="USA", registration_number="TRUST-001")
    ent_partner = LegalEntity(name="Pacific BioInstitute (Fictional)", entity_type="university", country="Canada", registration_number="PBI-4410")
    db.add_all([ent_company, ent_founders, ent_partner])

    firm_hist = LawFirm(
        name="Pacific Coast IP LLP (Fictional)",
        country="USA",
        covered_jurisdictions="USPTO,WIPO",
        default_currency="USD",
        billing_terms="Net 30",
        contact_email="billing@pacificcoastip.example",
        contact_phone="+1-415-555-0101",
        address="500 Embarcadero Center, San Francisco, CA (Fictional)",
    )
    firm_us = LawFirm(
        name="Cascadia Biotech IP LLP (Fictional)",
        country="USA",
        covered_jurisdictions="USPTO,WIPO",
        default_currency="USD",
        billing_terms="Net 45",
        contact_email="counsel@cascadiabiotech.example",
        contact_phone="+1-206-555-0142",
        address="1201 Third Ave, Seattle, WA (Fictional)",
    )
    firm_ep = LawFirm(
        name="EuroBio Patentanwaelte (Fictional)",
        country="Germany",
        covered_jurisdictions="EPO",
        default_currency="EUR",
        billing_terms="Net 30",
        contact_email="munich@eurobiopatent.example",
        contact_phone="+49-89-555-0190",
        address="Maximilianstrasse 42, Munich (Fictional)",
    )
    firm_ca = LawFirm(
        name="MapleLeaf IP Counsel (Fictional)",
        country="Canada",
        covered_jurisdictions="CIPO",
        default_currency="CAD",
        billing_terms="Net 30",
        contact_email="ottawa@mapleleafip.example",
        contact_phone="+1-613-555-0177",
        address="90 Sparks St, Ottawa, ON (Fictional)",
    )
    firm_asia = LawFirm(
        name="Pacific Rim IP Associates (Fictional)",
        country="Singapore",
        covered_jurisdictions="IPOS,CNIPA,IPVN,IPIN",
        default_currency="SGD",
        billing_terms="Net 30",
        contact_email="asia@pacificrimip.example",
        contact_phone="+65-6555-0188",
        address="10 Marina Blvd, Singapore (Fictional)",
    )
    db.add_all([firm_hist, firm_us, firm_ep, firm_ca, firm_asia])
    db.flush()

    att_hist = Attorney(law_firm_id=firm_hist.id, full_name="Arthur Vance, Esq. (Fictional)", role="partner", email="avance@pcip.example", specialty="Biochemistry")
    att_us = Attorney(law_firm_id=firm_us.id, full_name="Elena Rostova, Ph.D., Esq. (Fictional)", role="partner", email="erostova@cascadiaip.example", specialty="Enzyme Engineering & Biologics")
    att_ep = Attorney(law_firm_id=firm_ep.id, full_name="Dr. Lukas Weber (Fictional)", role="foreign_associate", email="weber@eurobio.example", specialty="EPO Biotech Opposition & Prosecution")
    att_ca = Attorney(law_firm_id=firm_ca.id, full_name="Claire Tremblay (Fictional)", role="foreign_associate", email="ctremblay@mapleleafip.example", specialty="Canadian Life Sciences")
    att_sg = Attorney(law_firm_id=firm_asia.id, full_name="Wei Ming Tan (Fictional)", role="foreign_associate", email="wmtan@pacrimip.example", specialty="ASEAN & China Patent Prosecution")
    db.add_all([att_hist, att_us, att_ep, att_ca, att_sg])
    db.flush()

    # 4. Seed Fictional Patent Family PF-001 (Multi-priority -> PCT -> 7 National Phases -> US Cont & EP Div)
    fam1 = PatentFamily(
        internal_ref="PF-001",
        title="Thermostable PET-Degrading Hydrolase Variants and Methods of Use (Fictional Sample)",
        short_name="PET-Hydrolase Variants",
        technology_area="Industrial Enzyme Engineering",
        earliest_priority_date=date(2025, 5, 15),
        confidentiality_level="unpublished_secret",
        overall_status="active",
        notes="Flagship fictional sample family demonstrating dual priority claims, 8-jurisdiction branching, ownership assignment history, and counsel switches.",
    )
    fam2 = PatentFamily(
        internal_ref="PF-002",
        title="Cell-Free Continuous Biocatalytic Synthesis Platform (Fictional Sample)",
        short_name="Cell-Free Biocatalysis",
        technology_area="Cell-Free Systems",
        earliest_priority_date=date(2026, 3, 20),
        confidentiality_level="unpublished_secret",
        overall_status="active",
        notes="Early-stage co-owned fictional family with Pacific BioInstitute.",
    )
    fam3 = PatentFamily(
        internal_ref="PF-003",
        title="Stabilized Lyophilized Enzyme Formulation (Fictional Sample)",
        short_name="Lyophilized Formulation",
        technology_area="Enzyme Formulation",
        earliest_priority_date=date(2018, 6, 12),
        confidentiality_level="published",
        overall_status="granted_core",
        notes="Granted US patent + legacy CIPO filing demonstrating pre-2019 historical CIPO rule lookup.",
    )
    db.add_all([fam1, fam2, fam3])
    db.flush()

    # Applications for PF-001
    p1 = PatentApplication(
        family_id=fam1.id, jurisdiction_code="USPTO", application_type="provisional",
        application_number="US 00/000,001", title="PET-Hydrolase Variants I (Fictional)",
        filing_date=date(2025, 5, 15), effective_priority_date=date(2025, 5, 15),
        status="expired", entity_size="small",
    )
    p2 = PatentApplication(
        family_id=fam1.id, jurisdiction_code="USPTO", application_type="provisional",
        application_number="US 00/000,002", title="PET-Hydrolase Variants II (Fictional)",
        filing_date=date(2025, 11, 10), effective_priority_date=date(2025, 11, 10),
        status="expired", entity_size="small",
    )
    pct = PatentApplication(
        family_id=fam1.id, jurisdiction_code="WIPO", application_type="pct",
        application_number="PCT/XX2026/000001", publication_number="WO 2026/000001 A1",
        title="Thermostable PET-Degrading Hydrolase Variants (Fictional PCT)",
        filing_date=date(2026, 5, 14), effective_priority_date=date(2025, 5, 15),
        publication_date=date(2026, 11, 19), status="published", entity_size="small",
    )
    us_nat = PatentApplication(
        family_id=fam1.id, jurisdiction_code="USPTO", application_type="national_phase",
        application_number="US 00/000,003", title="Thermostable PET-Degrading Hydrolase Variants (US)",
        filing_date=date(2026, 10, 12), effective_priority_date=date(2025, 5, 15),
        status="under_examination", entity_size="small",
    )
    ep_nat = PatentApplication(
        family_id=fam1.id, jurisdiction_code="EPO", application_type="national_phase",
        application_number="EP 00000001.0", title="Thermostable PET-Degrading Hydrolase Variants (EP)",
        filing_date=date(2026, 10, 20), effective_priority_date=date(2025, 5, 15),
        status="under_examination", entity_size="small",
    )
    ca_nat = PatentApplication(
        family_id=fam1.id, jurisdiction_code="CIPO", application_type="national_phase",
        application_number="CA 0,000,001", filing_date=date(2026, 10, 22),
        effective_priority_date=date(2025, 5, 15), status="filed", entity_size="small",
    )
    sg_nat = PatentApplication(
        family_id=fam1.id, jurisdiction_code="IPOS", application_type="national_phase",
        application_number="SG 00000000001X", filing_date=date(2026, 10, 25),
        effective_priority_date=date(2025, 5, 15), status="filed", entity_size="small",
    )
    cn_nat = PatentApplication(
        family_id=fam1.id, jurisdiction_code="CNIPA", application_type="national_phase",
        application_number="CN 000000000001.0", filing_date=date(2026, 10, 28),
        effective_priority_date=date(2025, 5, 15), status="filed", entity_size="small",
    )
    vn_nat = PatentApplication(
        family_id=fam1.id, jurisdiction_code="IPVN", application_type="national_phase",
        application_number="VN 0-0000-00001", filing_date=date(2026, 11, 2),
        effective_priority_date=date(2025, 5, 15), status="filed", entity_size="small",
    )
    in_nat = PatentApplication(
        family_id=fam1.id, jurisdiction_code="IPIN", application_type="national_phase",
        application_number="IN 000000000001", filing_date=date(2026, 11, 4),
        effective_priority_date=date(2025, 5, 15), status="filed", entity_size="startup",
    )
    us_cont = PatentApplication(
        family_id=fam1.id, jurisdiction_code="USPTO", application_type="continuation",
        application_number="US 00/000,004", title="PET-Hydrolase Variants - Method Claims (Fictional Cont.)",
        filing_date=date(2026, 11, 18), effective_priority_date=date(2025, 5, 15),
        status="filed", entity_size="small",
    )
    ep_div = PatentApplication(
        family_id=fam1.id, jurisdiction_code="EPO", application_type="divisional",
        application_number="EP 00000002.0", title="PET-Hydrolase Variants - Immobilized Biocatalyst (Fictional Div.)",
        filing_date=date(2026, 11, 20), effective_priority_date=date(2025, 5, 15),
        status="drafting", entity_size="small",
    )

    # PF-002 Applications
    f2_prov = PatentApplication(
        family_id=fam2.id, jurisdiction_code="USPTO", application_type="provisional",
        application_number="US 00/000,005", filing_date=date(2026, 3, 20),
        effective_priority_date=date(2026, 3, 20), status="filed", entity_size="small",
    )

    # PF-003 Applications (includes pre-2019 CIPO application for historical rule check)
    f3_us = PatentApplication(
        family_id=fam3.id, jurisdiction_code="USPTO", application_type="direct_non_provisional",
        application_number="US 00/000,006", patent_number="US 00,000,001 B2",
        filing_date=date(2019, 6, 11), effective_priority_date=date(2018, 6, 12),
        grant_date=date(2025, 9, 9), expiration_date=date(2039, 10, 31),
        pta_pte_days=142, status="granted", entity_size="small",
    )
    f3_ca = PatentApplication(
        family_id=fam3.id, jurisdiction_code="CIPO", application_type="direct_non_provisional",
        application_number="CA 0,000,002",
        filing_date=date(2019, 6, 10), effective_priority_date=date(2018, 6, 12),
        status="under_examination", entity_size="small",
    )
    f3_ep = PatentApplication(
        family_id=fam3.id, jurisdiction_code="EPO", application_type="direct_non_provisional",
        application_number="EP 00000003.0",
        filing_date=date(2019, 6, 11), effective_priority_date=date(2018, 6, 12),
        status="allowed", entity_size="small",
    )

    all_apps = [p1, p2, pct, us_nat, ep_nat, ca_nat, sg_nat, cn_nat, vn_nat, in_nat, us_cont, ep_div, f2_prov, f3_us, f3_ca, f3_ep]
    db.add_all(all_apps)
    db.flush()

    # Lineage relationships (including dual priority links!)
    rels = [
        ApplicationRelationship(parent_application_id=p1.id, child_application_id=pct.id, relationship_type="priority_claim", relationship_date=date(2026, 5, 14)),
        ApplicationRelationship(parent_application_id=p2.id, child_application_id=pct.id, relationship_type="priority_claim", relationship_date=date(2026, 5, 14)),
        ApplicationRelationship(parent_application_id=pct.id, child_application_id=us_nat.id, relationship_type="pct_national_phase", relationship_date=date(2026, 10, 12)),
        ApplicationRelationship(parent_application_id=pct.id, child_application_id=ep_nat.id, relationship_type="pct_national_phase", relationship_date=date(2026, 10, 20)),
        ApplicationRelationship(parent_application_id=pct.id, child_application_id=ca_nat.id, relationship_type="pct_national_phase", relationship_date=date(2026, 10, 22)),
        ApplicationRelationship(parent_application_id=pct.id, child_application_id=sg_nat.id, relationship_type="pct_national_phase", relationship_date=date(2026, 10, 25)),
        ApplicationRelationship(parent_application_id=pct.id, child_application_id=cn_nat.id, relationship_type="pct_national_phase", relationship_date=date(2026, 10, 28)),
        ApplicationRelationship(parent_application_id=pct.id, child_application_id=vn_nat.id, relationship_type="pct_national_phase", relationship_date=date(2026, 11, 2)),
        ApplicationRelationship(parent_application_id=pct.id, child_application_id=in_nat.id, relationship_type="pct_national_phase", relationship_date=date(2026, 11, 4)),
        ApplicationRelationship(parent_application_id=us_nat.id, child_application_id=us_cont.id, relationship_type="continuation", relationship_date=date(2026, 11, 18)),
        ApplicationRelationship(parent_application_id=ep_nat.id, child_application_id=ep_div.id, relationship_type="divisional", relationship_date=date(2026, 11, 20)),
    ]
    db.add_all(rels)

    # Inventors, Applicants, Historical Ownerships & Historical Attorneys on PF-001 applications
    for app in [p1, p2, pct, us_nat, ep_nat, ca_nat, sg_nat, cn_nat, vn_nat, in_nat, us_cont, ep_div]:
        db.add_all([
            ApplicationInventor(application_id=app.id, person_id=inv1.id, inventor_order=1, effective_from=app.filing_date, is_current=True),
            ApplicationInventor(application_id=app.id, person_id=inv2.id, inventor_order=2, effective_from=app.filing_date, is_current=True),
            ApplicationInventor(application_id=app.id, person_id=inv3.id, inventor_order=3, effective_from=app.filing_date, is_current=True),
        ])

    # Historical applicant + ownership change on US Provisional I and US National Phase
    db.add_all([
        ApplicationApplicant(application_id=p1.id, legal_entity_id=ent_founders.id, jurisdiction_scope="All designated states", effective_from=date(2025, 5, 15), effective_to=date(2025, 6, 30), is_current=False, notes="Initial founder filing before corporate assignment"),
        ApplicationApplicant(application_id=p1.id, legal_entity_id=ent_company.id, jurisdiction_scope="All designated states", effective_from=date(2025, 7, 1), is_current=True),
        ApplicationOwnership(application_id=p1.id, legal_entity_id=ent_founders.id, ownership_share_pct=Decimal("100.00"), transfer_type="original_assignment", effective_from=date(2025, 5, 15), effective_to=date(2025, 6, 30), is_current=False, notes="Original founder ownership"),
        ApplicationOwnership(application_id=p1.id, legal_entity_id=ent_company.id, ownership_share_pct=Decimal("100.00"), transfer_type="reassignment", effective_from=date(2025, 7, 1), is_current=True, recorded_date=date(2025, 7, 14), recordation_ref="USPTO-Reel-000000-0001", notes="Assigned to Sample BioLabs Inc."),
    ])
    for app in [pct, us_nat, ep_nat, ca_nat, sg_nat, cn_nat, vn_nat, in_nat, us_cont, ep_div]:
        db.add_all([
            ApplicationApplicant(application_id=app.id, legal_entity_id=ent_company.id, jurisdiction_scope="All", effective_from=app.filing_date, is_current=True),
            ApplicationOwnership(application_id=app.id, legal_entity_id=ent_company.id, ownership_share_pct=Decimal("100.00"), transfer_type="original_assignment", effective_from=app.filing_date or date(2026, 5, 14), is_current=True),
        ])

    # Co-ownership sample on PF-002
    db.add_all([
        ApplicationInventor(application_id=f2_prov.id, person_id=inv1.id, inventor_order=1, effective_from=date(2026, 3, 20), is_current=True),
        ApplicationInventor(application_id=f2_prov.id, person_id=inv2.id, inventor_order=2, effective_from=date(2026, 3, 20), is_current=True),
        ApplicationApplicant(application_id=f2_prov.id, legal_entity_id=ent_company.id, jurisdiction_scope="USA", effective_from=date(2026, 3, 20), is_current=True),
        ApplicationApplicant(application_id=f2_prov.id, legal_entity_id=ent_partner.id, jurisdiction_scope="USA", effective_from=date(2026, 3, 20), is_current=True),
        ApplicationOwnership(application_id=f2_prov.id, legal_entity_id=ent_company.id, ownership_share_pct=Decimal("80.00"), transfer_type="co_ownership", effective_from=date(2026, 3, 20), is_current=True),
        ApplicationOwnership(application_id=f2_prov.id, legal_entity_id=ent_partner.id, ownership_share_pct=Decimal("20.00"), transfer_type="co_ownership", effective_from=date(2026, 3, 20), is_current=True),
    ])

    # Historical + current counsel assignments
    db.add_all([
        ApplicationAttorney(application_id=p1.id, attorney_id=att_hist.id, law_firm_id=firm_hist.id, role="lead_counsel", attorney_docket_number="PF-1001-P1", is_primary=False, effective_from=date(2025, 5, 15), effective_to=date(2026, 1, 31), is_current=False, notes="Prior US prosecution firm"),
        ApplicationAttorney(application_id=p1.id, attorney_id=att_us.id, law_firm_id=firm_us.id, role="lead_counsel", attorney_docket_number="PF-001-US1", is_primary=True, effective_from=date(2026, 2, 1), is_current=True, notes="Transferred counsel to Cascadia Biotech IP"),
        ApplicationAttorney(application_id=us_nat.id, attorney_id=att_us.id, law_firm_id=firm_us.id, role="lead_counsel", attorney_docket_number="PF-001-USNP", is_primary=True, effective_from=date(2026, 10, 12), is_current=True),
        ApplicationAttorney(application_id=ep_nat.id, attorney_id=att_ep.id, law_firm_id=firm_ep.id, role="foreign_associate", attorney_docket_number="EB-26-4410", is_primary=True, effective_from=date(2026, 10, 20), is_current=True),
        ApplicationAttorney(application_id=ca_nat.id, attorney_id=att_ca.id, law_firm_id=firm_ca.id, role="foreign_associate", attorney_docket_number="ML-2026-991", is_primary=True, effective_from=date(2026, 10, 22), is_current=True),
        ApplicationAttorney(application_id=sg_nat.id, attorney_id=att_sg.id, law_firm_id=firm_asia.id, role="foreign_associate", attorney_docket_number="PRIP-SG-112", is_primary=True, effective_from=date(2026, 10, 25), is_current=True),
    ])

    # Prosecution Events
    ev_us_oa = ProsecutionEvent(
        application_id=us_nat.id,
        event_type="Office Action Mailed",
        event_date=date(2026, 11, 20),
        mail_date=date(2026, 11, 20),
        official_reference="USPTO Art Unit 1652 Non-Final OA",
        summary="Non-Final Rejection under 35 U.S.C. 103 & Sequence Listing check (Fictional)",
    )
    ev_ep_oa = ProsecutionEvent(
        application_id=ep_nat.id,
        event_type="Office Action Mailed",
        event_date=date(2026, 11, 15),
        mail_date=date(2026, 11, 15),
        official_reference="EPO Art. 94(3) Communication",
        summary="Communication pursuant to Art. 94(3) EPC on inventive step (Fictional)",
    )
    ev_pct_isr = ProsecutionEvent(
        application_id=pct.id,
        event_type="ISR / Written Opinion",
        event_date=date(2026, 9, 10),
        mail_date=date(2026, 9, 10),
        official_reference="PCT/ISA/210 & 237",
        summary="International Search Report favorable for Claims 1-14 (Fictional)",
    )
    db.add_all([ev_us_oa, ev_ep_oa, ev_pct_isr])
    db.flush()

    # Deadlines (mix of verified statutory, provisional rule-generated, provisional AI-extracted, and internal reminder)
    d1 = Deadline(
        application_id=us_nat.id,
        prosecution_event_id=ev_us_oa.id,
        rule_id=rule_map["USPTO_OA_RESPONSE"].id,
        title="[USPTO] Non-Final Office Action Response (3m Shortened Statutory)",
        classification="statutory_extendable",
        due_date=date(2027, 2, 20),
        final_extended_date=date(2027, 5, 20),
        status="upcoming",
        source_type="rule_generated",
        verification_status="provisional",
        verified_at=None,
        notes="Verified against USPTO mailing notice dated 2026-11-20.",
    )
    d2 = Deadline(
        application_id=ep_nat.id,
        prosecution_event_id=ev_ep_oa.id,
        rule_id=rule_map["EPO_OA_RESPONSE"].id,
        title="[EPO] Art. 94(3) Examination Response",
        classification="statutory_extendable",
        due_date=date(2027, 3, 15),
        final_extended_date=date(2027, 5, 15),
        status="upcoming",
        source_type="rule_generated",
        verification_status="provisional",
        notes="Provisional rule calculation awaiting confirmation of EPO 10-day rule / notification date.",
    )
    d3 = Deadline(
        application_id=f2_prov.id,
        rule_id=rule_map["PARIS_PRIORITY_12M"].id,
        title="[WIPO/US] 12-Month PCT / Paris Conversion Deadline (PF-002)",
        classification="statutory_non_extendable",
        due_date=date(2027, 3, 20),
        status="upcoming",
        source_type="manual",
        verification_status="verified",
        verified_at=now,
        notes="Non-extendable 12-month priority deadline from 2026-03-20 provisional.",
    )
    d4 = Deadline(
        application_id=us_nat.id,
        title="Internal Technical Review with Enzyme Team Before OA Strategy Call",
        classification="internal_reminder",
        due_date=date(2026, 12, 18),
        status="upcoming",
        source_type="manual",
        verification_status="verified",
        verified_at=now,
        notes="Internal R&D team alignment meeting.",
    )
    d5 = Deadline(
        application_id=cn_nat.id,
        title="[CNIPA] Confirm Chinese Sequence Translation & Exam Request Draft (AI-Extracted Sample)",
        classification="statutory_non_extendable",
        due_date=date(2028, 5, 15),
        status="upcoming",
        source_type="ai_extracted",
        verification_status="provisional",
        notes="Sample AI-extracted provisional deadline requiring manual review before verification.",
    )
    db.add_all([d1, d2, d3, d4, d5])
    db.flush()
    d1.verification_status = "verified"
    d1.verified_at = now
    db.flush()

    db.add_all([
        DeadlineChangeLog(deadline_id=d1.id, change_source="user", field_name="verification_status", old_value="provisional", new_value="verified", reason="Verified during sample setup"),
        DeadlineChangeLog(deadline_id=d3.id, change_source="user", field_name="created", old_value=None, new_value="verified", reason="Confirmed statutory 12m priority date"),
    ])

    # 5. Seed Sample FX Rates & 4-Stage USD Financial Records (DB foundation check)
    db.add_all([
        ExchangeRate(from_currency="USD", to_currency="USD", rate=Decimal("1.000000"), effective_date=date(2026, 11, 1), source="reference"),
        ExchangeRate(from_currency="EUR", to_currency="USD", rate=Decimal("1.085000"), effective_date=date(2026, 11, 1), source="ecb_ref"),
        ExchangeRate(from_currency="CAD", to_currency="USD", rate=Decimal("0.725000"), effective_date=date(2026, 11, 1), source="boc_ref"),
        ExchangeRate(from_currency="SGD", to_currency="USD", rate=Decimal("0.745000"), effective_date=date(2026, 11, 1), source="mas_ref"),
        ExchangeRate(from_currency="CNY", to_currency="USD", rate=Decimal("0.138000"), effective_date=date(2026, 11, 1), source="pboc_ref"),
        ExchangeRate(from_currency="INR", to_currency="USD", rate=Decimal("0.011800"), effective_date=date(2026, 11, 1), source="rbi_ref"),
        ExchangeRate(from_currency="VND", to_currency="USD", rate=Decimal("0.000039"), effective_date=date(2026, 11, 1), source="sbv_ref"),
        ExchangeRate(from_currency="CHF", to_currency="USD", rate=Decimal("1.130000"), effective_date=date(2026, 11, 1), source="snb_ref"),
    ])

    q1 = Quotation(
        law_firm_id=firm_ep.id, attorney_id=att_ep.id, family_id=fam1.id, application_id=ep_nat.id,
        jurisdiction_code="EPO", stage="Regional Phase & Divisional", quote_reference="EB-Q-2026-088",
        quote_date=date(2026, 10, 1), valid_until=date(2026, 12, 31),
        currency="EUR", fx_rate_to_usd=Decimal("1.085000"), fx_rate_date=date(2026, 10, 1),
        total_original=Decimal("4000.0000"), total_usd=Decimal("4340.0000"), status="selected",
    )
    db.add(q1)
    db.flush()
    qli1 = QuotationLineItem(quotation_id=q1.id, application_id=ep_nat.id, fee_category="official_fee", description="EPO Filing & Exam Official Fees (Fictional)", amount_original=Decimal("2500.0000"), amount_usd=Decimal("2712.5000"))
    qli2 = QuotationLineItem(quotation_id=q1.id, application_id=ep_div.id, fee_category="attorney_fee", description="Divisional Preparation & Filing (Fictional)", amount_original=Decimal("1500.0000"), amount_usd=Decimal("1627.5000"))
    db.add_all([qli1, qli2])
    db.flush()

    ca1 = CostApproval(
        quotation_id=q1.id, law_firm_id=firm_ep.id, attorney_id=att_ep.id, family_id=fam1.id,
        approval_date=date(2026, 10, 5), description="Approved EPO + Divisional Budget",
        currency="EUR", fx_rate_to_usd=Decimal("1.085000"),
        approved_total_original=Decimal("4000.0000"), approved_total_usd=Decimal("4340.0000"), status="fully_invoiced",
    )
    db.add(ca1)
    db.flush()
    cali1 = CostApprovalLineItem(cost_approval_id=ca1.id, quotation_line_item_id=qli1.id, application_id=ep_nat.id, fee_category="official_fee", stage="Regional Phase", description="EPO Official Fees", approved_amount_original=Decimal("2500.0000"), approved_amount_usd=Decimal("2712.5000"))
    cali2 = CostApprovalLineItem(cost_approval_id=ca1.id, quotation_line_item_id=qli2.id, application_id=ep_div.id, fee_category="attorney_fee", stage="Divisional", description="EP Divisional Prep", approved_amount_original=Decimal("1500.0000"), approved_amount_usd=Decimal("1627.5000"))
    db.add_all([cali1, cali2])
    db.flush()

    inv = Invoice(
        law_firm_id=firm_ep.id, attorney_id=att_ep.id, quotation_id=q1.id, cost_approval_id=ca1.id,
        invoice_number="INV-EB-2026-412",
        invoice_date=date(2026, 11, 5), due_date=date(2026, 12, 5),
        currency="EUR", fx_rate_to_usd=Decimal("1.090000"), fx_rate_date=date(2026, 11, 5),
        subtotal_original=Decimal("4000.0000"), tax_original=Decimal("0.0000"),
        total_original=Decimal("4000.0000"), total_usd=Decimal("4360.0000"), status="paid",
    )
    db.add(inv)
    db.flush()
    db.add_all([
        InvoiceLineItem(invoice_id=inv.id, application_id=ep_nat.id, family_id=fam1.id, cost_approval_line_item_id=cali1.id, fee_category="official_fee", stage="Regional Phase", description="EPO Official Fees (Multi-App Invoice Line 1)", amount_original=Decimal("2500.0000"), amount_usd=Decimal("2725.0000")),
        InvoiceLineItem(invoice_id=inv.id, application_id=ep_div.id, family_id=fam1.id, cost_approval_line_item_id=cali2.id, fee_category="attorney_fee", stage="Divisional", description="EP Divisional Filing (Multi-App Invoice Line 2)", amount_original=Decimal("1500.0000"), amount_usd=Decimal("1635.0000")),
    ])
    db.flush()

    pay = Payment(
        payment_date=date(2026, 11, 18), payment_method="wire_transfer",
        currency_paid="EUR", amount_paid_original=Decimal("4000.0000"),
        actual_fx_rate_to_usd=Decimal("1.092000"), bank_fee_usd=Decimal("25.0000"),
        total_settled_usd=Decimal("4393.0000"), reference_number="WIRE-20261118-PF",
    )
    db.add(pay)
    db.flush()
    db.add(PaymentAllocation(payment_id=pay.id, invoice_id=inv.id, allocated_original=Decimal("4000.0000"), allocated_usd=Decimal("4368.0000")))

    # 6. Create 3 Watermarked Fictional Sample PDFs in Document Vault (if online)
    if create_sample_pdfs:
        cfg = load_config()
        vhealth = check_vault_health(db=db)
        if vhealth["state"] == "uninitialized":
            vhealth = initialize_vault(cfg.vault_path, db)
        if vhealth["state"] == "online":
            vault_root = Path(cfg.vault_path).expanduser()
            sample_specs = [
                (
                    "families/PF-001/USPTO_00-000003/prosecution/Fictional_USPTO_NonFinal_OA.pdf",
                    "Office Action",
                    "Fictional USPTO Non-Final Office Action (PF-001)",
                    us_nat.id,
                    [
                        "Application No.: US 00/000,003 (Fictional)",
                        "Internal Ref: PF-001 | Assignee: Sample BioLabs Inc. (Fictional)",
                        "Mail Date: 2026-11-20 | Shortened Statutory Period: 3 Months",
                        "Summary: Fictional rejection of Claims 1-8 over prior art hydrolase.",
                    ],
                ),
                (
                    "quotations/Fictional_EuroBio_Quote_EB-Q-2026-088.pdf",
                    "Quotation",
                    "Fictional EuroBio EPO Regional Phase Quotation (EUR 4,000)",
                    ep_nat.id,
                    [
                        "Law Firm: EuroBio Patentanwaelte (Fictional)",
                        "Quote Ref: EB-Q-2026-088 | Currency: EUR",
                        "EPO Official Fees: EUR 2,500.00 | Divisional Attorney Fee: EUR 1,500.00",
                        "Total Estimate: EUR 4,000.00 (Converted at historical rate in USD)",
                    ],
                ),
                (
                    "assignments_and_ownership/Fictional_Assignment_PF-001.pdf",
                    "Assignment",
                    "Fictional Founder-to-Company Assignment Agreement (Reel 000000-0001)",
                    p1.id,
                    [
                        "Assignor: Sample BioLabs Founders Trust (Fictional)",
                        "Assignee: Sample BioLabs Inc. (Fictional)",
                        "Effective Date: 2025-07-01 | Recordation: USPTO-Reel-000000-0001",
                        "Transfers 100% right, title, and interest in US 00/000,001.",
                    ],
                ),
            ]
            for rel_path, doc_type, doc_title, linked_app_id, lines in sample_specs:
                full_pdf = vault_root / rel_path
                fsize, sha, text = _write_sample_pdf(full_pdf, doc_title, lines)
                doc_row = Document(
                    document_type=doc_type,
                    title=doc_title,
                    original_filename=full_pdf.name,
                    vault_relative_path=rel_path,
                    mime_type="application/pdf",
                    file_size_bytes=fsize,
                    sha256_hash=sha,
                    version_number=1,
                    is_latest_version=True,
                    page_count=1,
                    extraction_method="native_pdf",
                    ocr_applied=False,
                    is_confidential=True,
                    extracted_text=text,
                    text_extraction_status="completed",
                )
                db.add(doc_row)
                db.flush()
                if doc_type == "Quotation":
                    q1.source_document_id = doc_row.id
                    ca1.source_document_id = doc_row.id
                db.add(
                    DocumentChunk(
                        document_id=doc_row.id,
                        chunk_index=0,
                        page_start=1,
                        page_end=1,
                        chunk_text=text,
                    )
                )
                db.add(DocumentLink(document_id=doc_row.id, entity_type="patent_application", entity_id=linked_app_id, link_role="primary"))

    # 7. Seed Fictional Forecast Cost Assumptions & Baseline 5-Year Scenario (Phase 5)
    from app.services.forecast_service import generate_scenario_forecast, seed_default_forecast_assumptions

    seed_default_forecast_assumptions(db, commit=False)
    baseline_sc = ForecastScenario(
        name="Baseline 5-Year Pipeline (Fictional)",
        description="Portfolio-driven 5-year USD projection using fictional 8-jurisdiction benchmark assumptions.",
        horizon_years=5,
        is_baseline=True,
    )
    db.add(baseline_sc)
    db.flush()
    generate_scenario_forecast(db, scenario_id=baseline_sc.id, commit=False)

    db.commit()
    return {"seeded": True, "message": "Fictional sample patent portfolio seeded successfully."}


def run_cli_seed() -> None:
    run_migrations()
    SessionFactory = get_session_factory()
    with SessionFactory() as db:
        cfg = load_config()
        health = check_vault_health(db=db)
        if health["state"] in ("uninitialized", "offline_missing_dir"):
            # Only initialize if underlying volume is actually mounted
            if health["volume_mounted"]:
                initialize_vault(cfg.vault_path, db)
        result = seed_all(db, create_sample_pdfs=True)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    run_cli_seed()
