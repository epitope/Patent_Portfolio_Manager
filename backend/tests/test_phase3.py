from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.exc import DBAPIError

from app.core.database import get_engine, get_session_factory
from app.core.vault import initialize_vault
from app.models.deadlines import Deadline
from app.services.backup_service import create_verified_backup, verify_backup_archive


def test_law_firms_and_attorneys_crud_and_historical_representation(isolated_env):
    client = isolated_env["client"]

    # 1. Create and edit fictional law firm with contacts & jurisdictions
    firm_resp = client.post(
        "/api/law-firms",
        json={
            "name": "Nordic BioIP Partners AB (Fictional)",
            "country": "Sweden",
            "covered_jurisdictions": "EPO,WIPO",
            "default_currency": "EUR",
            "billing_terms": "Net 45",
            "contact_email": "docket@nordicbioip.example",
            "contact_phone": "+46-8-555-0192",
            "address": "Kungsgatan 18, Stockholm (Fictional)",
            "notes": "Specializes in enzyme therapeutics.",
        },
    )
    assert firm_resp.status_code == 201, firm_resp.text
    firm = firm_resp.json()
    assert firm["contact_email"] == "docket@nordicbioip.example"

    patch_firm = client.patch(
        f"/api/law-firms/{firm['id']}",
        json={"billing_terms": "Net 60", "notes": "Updated European prosecution rates."},
    )
    assert patch_firm.status_code == 200
    assert patch_firm.json()["billing_terms"] == "Net 60"

    # 2. Create and edit two attorneys at the firm
    att1 = client.post(
        "/api/attorneys",
        json={
            "law_firm_id": firm["id"],
            "full_name": "Astrid Lindholm (Fictional)",
            "role": "partner",
            "email": "astrid@nordicbioip.example",
            "phone": "+46-8-555-0193",
            "specialty": "EPO Opposition & Enzyme Claims",
            "notes": "Lead European Patent Attorney",
        },
    ).json()
    att2 = client.post(
        "/api/attorneys",
        json={
            "law_firm_id": firm["id"],
            "full_name": "Henrik Solberg (Fictional)",
            "role": "associate",
            "email": "henrik@nordicbioip.example",
            "specialty": "Divisional filings",
        },
    ).json()

    patch_att = client.patch(
        f"/api/attorneys/{att2['id']}",
        json={"role": "senior_associate", "notes": "Promoted Q4 2026"},
    )
    assert patch_att.status_code == 200
    assert patch_att.json()["role"] == "senior_associate"

    # 3. Assign concurrent & sequential counsel on EP application, then end & replace
    apps = client.get("/api/applications").json()
    ep_app = next(a for a in apps if a["jurisdiction_code"] == "EPO")

    a1 = client.post(
        f"/api/applications/{ep_app['id']}/attorneys/assign",
        json={
            "attorney_id": att1["id"],
            "law_firm_id": firm["id"],
            "role": "foreign_associate",
            "attorney_docket_number": "NB-2026-EP1",
            "is_primary": False,
            "effective_from": "2026-09-01",
            "replace_current_for_role": False,
            "notes": "Added co-counsel for oral proceedings",
        },
    )
    assert a1.status_code == 201
    assign1_id = a1.json()["id"]

    # Switch same role while preserving historical record
    a2 = client.post(
        f"/api/applications/{ep_app['id']}/attorneys/assign",
        json={
            "attorney_id": att2["id"],
            "law_firm_id": firm["id"],
            "role": "foreign_associate",
            "attorney_docket_number": "NB-2026-EP2",
            "effective_from": "2026-11-15",
            "replace_current_for_role": True,
            "notes": "Transitioned foreign associate role",
        },
    )
    assert a2.status_code == 201
    assign2_id = a2.json()["id"]

    # Explicitly end remaining active assignment
    end_resp = client.post(
        f"/api/applications/{ep_app['id']}/attorneys/{assign2_id}/end",
        json={"effective_to": "2026-11-28", "notes": "Completed regional transition"},
    )
    assert end_resp.status_code == 200
    assert end_resp.json()["is_current"] is False
    assert end_resp.json()["effective_to"] == "2026-11-28"

    # Verify application detail retains BOTH historical rows cleanly
    detail = client.get(f"/api/applications/{ep_app['id']}").json()
    hist_ids = {row["id"] for row in detail["attorneys"] if not row["is_current"]}
    assert {assign1_id, assign2_id}.issubset(hist_ids)

    # Verify Law Firm & Attorney endpoints show historical representations
    firms_list = client.get("/api/law-firms").json()
    nordic = next(f for f in firms_list if f["id"] == firm["id"])
    assert len(nordic["historical_representations"]) == 2
    atts_list = client.get("/api/attorneys").json()
    astrid_row = next(a for a in atts_list if a["id"] == att1["id"])
    assert len(astrid_row["historical_representations"]) == 1


def test_deadlines_reminders_overdue_and_calculated_provisional_lock(isolated_env):
    client = isolated_env["client"]
    SessionFactory = isolated_env["SessionFactory"]
    apps = client.get("/api/applications").json()
    us_app = next(a for a in apps if a["jurisdiction_code"] == "USPTO")

    # 1. SQLite trigger must abort direct DB insertion of rule_generated + verified
    with SessionFactory() as db:
        bad_calc = Deadline(
            application_id=us_app["id"],
            title="Illegal pre-verified calculated deadline",
            classification="statutory_non_extendable",
            due_date=date(2027, 6, 1),
            source_type="rule_generated",
            verification_status="verified",
        )
        db.add(bad_calc)
        with pytest.raises(DBAPIError, match="Rule-calculated deadlines must always start as provisional"):
            db.commit()
        db.rollback()

    # 2. API must reject creating ai_extracted or rule_generated as verified
    for src_t in ("ai_extracted", "rule_generated"):
        bad_api = client.post(
            "/api/deadlines",
            json={
                "application_id": us_app["id"],
                "title": f"Illegal {src_t}",
                "classification": "statutory_non_extendable",
                "due_date": "2027-06-15",
                "source_type": src_t,
                "verification_status": "verified",
            },
        )
        assert bad_api.status_code == 400

    # 3. Create configurable internal reminder (90,60,30,7) AND an overdue statutory deadline
    past_due = (date.today() - timedelta(days=5)).isoformat()
    rem_resp = client.post(
        "/api/deadlines",
        json={
            "application_id": us_app["id"],
            "title": "Internal Freedom-to-Operate Sync",
            "classification": "internal_reminder",
            "due_date": "2027-04-10",
            "reminder_days_json": "90, 60, 30, 7",
            "source_type": "manual",
            "verification_status": "verified",
            "notes": "Quarterly IP committee review",
        },
    )
    assert rem_resp.status_code == 201

    overdue_resp = client.post(
        "/api/deadlines",
        json={
            "application_id": us_app["id"],
            "title": "Overdue Fictional IDS Supplemental Check",
            "classification": "statutory_extendable",
            "due_date": past_due,
            "reminder_days_json": "[60,30,7]",
            "source_type": "manual",
            "verification_status": "provisional",
        },
    )
    assert overdue_resp.status_code == 201
    overdue_id = overdue_resp.json()["id"]

    # 4. Verify separate category filters, overdue state detection, and computed reminder dates
    rem_list = client.get("/api/deadlines", params={"category": "internal_reminder"}).json()
    assert all(d["classification"] == "internal_reminder" and d["is_statutory"] is False for d in rem_list)
    created_rem = next(d for d in rem_list if d["title"] == "Internal Freedom-to-Operate Sync")
    assert created_rem["reminder_days"] == [90, 60, 30, 7]
    assert len(created_rem["reminder_dates"]) == 4

    stat_list = client.get("/api/deadlines", params={"category": "statutory"}).json()
    assert all(d["is_statutory"] is True for d in stat_list)

    overdue_list = client.get("/api/deadlines", params={"state": "overdue"}).json()
    assert any(d["id"] == overdue_id and d["is_overdue"] is True and d["display_state"] == "overdue" for d in overdue_list)

    # 5. Manual edit on verified deadline requires audit reason and preserves lock
    short_reason = client.post(
        f"/api/deadlines/{created_rem['id']}/manual-edit",
        json={"reason": "bad", "reminder_days_json": "30, 7"},
    )
    assert short_reason.status_code == 422

    ok_edit = client.post(
        f"/api/deadlines/{created_rem['id']}/manual-edit",
        json={"reason": "Adjusted lead alerts to 60/30/7 per counsel request", "reminder_days_json": "60, 30, 7"},
    )
    assert ok_edit.status_code == 200
    changelog = client.get(f"/api/deadlines/{created_rem['id']}/changelog").json()
    assert any(c["field_name"] == "reminder_days_json" and c["change_source"] == "user_unlocked_verified" for c in changelog)


def test_jurisdiction_rule_edit_verify_and_historical_version_preservation(isolated_env):
    client = isolated_env["client"]

    # 1. Create draft jurisdiction rule, edit it, and verify it with traceable official URL
    create_r = client.post(
        "/api/deadline-rules",
        json={
            "rule_code": "EPO_GRANT_FEE_TEST",
            "jurisdiction_code": "EPO",
            "name": "EPO Rule 71(3) Grant & Printing Fee (Draft)",
            "deadline_type": "grant_fee",
            "classification": "statutory_non_extendable",
            "trigger_event_type": "Office Action Mailed",
            "period_value": 3,
            "period_unit": "months",
            "legal_basis": "EPC Rule 71(3) Draft",
            "official_source": "Draft Notes",
            "effective_from": "2025-01-01",
            "verification_status": "draft",
        },
    )
    assert create_r.status_code == 201
    rule_id = create_r.json()["id"]

    edit_draft = client.patch(
        f"/api/deadline-rules/{rule_id}",
        json={
            "name": "EPO Rule 71(3) Intention to Grant Response",
            "period_value": 4,
            "legal_basis": "EPC Rule 71(3) & Fee Rules Art. 2(1)",
            "official_source": "European Patent Office Official Guidelines C-V, 1.1",
            "official_source_url": "https://www.epo.org/en/legal/guidelines-epc",
        },
    )
    assert edit_draft.status_code == 200
    assert edit_draft.json()["period_value"] == 4

    verify_r = client.post(f"/api/deadline-rules/{rule_id}/verify", json={})
    assert verify_r.status_code == 200
    assert verify_r.json()["verification_status"] == "verified"

    # 2. Editing period on verified rule directly must be blocked -> must use Supersede
    blocked_edit = client.patch(
        f"/api/deadline-rules/{rule_id}",
        json={"period_value": 5},
    )
    assert blocked_edit.status_code == 400

    # 3. Generate deadline using rule_id, supersede rule, and verify historical rule snapshot stays intact
    apps = client.get("/api/applications").json()
    ep_app = next(a for a in apps if a["jurisdiction_code"] == "EPO")
    gen = client.post(
        f"/api/applications/{ep_app['id']}/deadlines/generate",
        json={"rule_ids": [rule_id], "include_pct_targets": False},
    )
    assert gen.status_code == 200
    assert any(d["rule_id"] == rule_id for d in gen.json())

    sup = client.post(
        f"/api/deadline-rules/{rule_id}/supersede",
        json={
            "new_effective_from": "2028-01-01",
            "period_value": 5,
            "period_unit": "months",
            "legal_basis": "EPC Rule 71(3) Hypothetical 2028 Update",
            "official_source": "EPO Official Journal",
            "verification_status": "draft",
        },
    )
    assert sup.status_code == 200

    all_dls = client.get("/api/deadlines", params={"application_id": ep_app["id"]}).json()
    matched_dl = next(d for d in all_dls if d["rule_id"] == rule_id)
    assert matched_dl["rule_snapshot"]["period_value"] == 4
    assert matched_dl["rule_snapshot"]["is_historical"] is True
    assert matched_dl["rule_snapshot"]["effective_to"] == "2027-12-31"


def test_financial_four_stage_variance_multi_app_and_partial_payments(isolated_env):
    client = isolated_env["client"]
    vault_path: Path = isolated_env["vault_path"]

    pdfs_before = sorted(vault_path.rglob("*.pdf"))
    docs = client.get("/api/documents").json()
    quote_doc = next(d for d in docs if d["document_type"] == "Quotation")
    oa_doc = next(d for d in docs if d["document_type"] == "Office Action")

    firms = client.get("/api/law-firms").json()
    ep_firm = next(f for f in firms if "EuroBio" in f["name"])
    atts = client.get("/api/attorneys").json()
    ep_att = next(a for a in atts if a["law_firm_id"] == ep_firm["id"])
    apps = client.get("/api/applications").json()
    ep_apps = [a for a in apps if a["jurisdiction_code"] == "EPO"]
    assert len(ep_apps) >= 2
    app_a, app_b = ep_apps[0], ep_apps[1]

    # 1. Create EUR Quotation (5,000 EUR @ 1.1000 = $5,500.00 USD) linked to existing Vault PDF
    q_resp = client.post(
        "/api/financials/quotations",
        json={
            "law_firm_id": ep_firm["id"],
            "attorney_id": ep_att["id"],
            "jurisdiction_code": "EPO",
            "stage": "Examination & Divisional Reply",
            "quote_reference": "EB-Q-2026-220",
            "quote_date": "2026-10-15",
            "currency": "EUR",
            "fx_rate_to_usd": "1.100000",
            "source_document_id": quote_doc["id"],
            "line_items": [
                {"application_id": app_a["id"], "fee_category": "attorney_fee", "description": "EP Oral Prep", "amount_original": "3000.00"},
                {"application_id": app_b["id"], "fee_category": "official_fee", "description": "Divisional Claims Fee", "amount_original": "2000.00"},
            ],
        },
    )
    assert q_resp.status_code == 201, q_resp.text
    quote = q_resp.json()
    assert quote["total_original"] == 5000.0
    assert quote["total_usd"] == 5500.0
    assert quote["source_document"]["id"] == quote_doc["id"]

    # 2. Create Cost Approval from Quotation
    ca_resp = client.post(
        "/api/financials/approvals",
        json={
            "quotation_id": quote["id"],
            "law_firm_id": ep_firm["id"],
            "attorney_id": ep_att["id"],
            "approval_date": "2026-10-18",
            "description": "Approved EB-Q-2026-220",
            "currency": "EUR",
            "fx_rate_to_usd": "1.100000",
            "source_document_id": quote_doc["id"],
            "line_items": [
                {"application_id": app_a["id"], "fee_category": "attorney_fee", "stage": "Exam", "description": "EP Oral Prep", "approved_amount_original": "3000.00"},
                {"application_id": app_b["id"], "fee_category": "official_fee", "stage": "Div", "description": "Divisional Fee", "approved_amount_original": "2000.00"},
            ],
        },
    )
    assert ca_resp.status_code == 201
    approval = ca_resp.json()

    # 3. Record Final Multi-App Invoice whose final cost DIFFERS from Quotation (5,450 + 50 tax = 5,500 EUR @ 1.12 = $6,160.00 USD)
    inv_resp = client.post(
        "/api/financials/invoices",
        json={
            "law_firm_id": ep_firm["id"],
            "attorney_id": ep_att["id"],
            "quotation_id": quote["id"],
            "cost_approval_id": approval["id"],
            "invoice_number": "INV-EB-2026-999",
            "invoice_date": "2026-11-22",
            "due_date": "2026-12-22",
            "currency": "EUR",
            "fx_rate_to_usd": "1.120000",
            "tax_original": "50.00",
            "source_document_id": oa_doc["id"],
            "line_items": [
                {"application_id": app_a["id"], "fee_category": "attorney_fee", "stage": "Exam", "description": "Actual Oral Prep Hours", "amount_original": "3450.00"},
                {"application_id": app_b["id"], "fee_category": "official_fee", "stage": "Div", "description": "Divisional Official Filing", "amount_original": "2000.00"},
            ],
        },
    )
    assert inv_resp.status_code == 201, inv_resp.text
    inv = inv_resp.json()
    assert inv["total_original"] == 5500.0
    assert inv["total_usd"] == 6160.0
    assert inv["outstanding_original"] == 5500.0
    assert inv["quotation_summary"]["total_original"] == 5000.0
    assert inv["quotation_summary"]["variance_original"] == 500.0
    assert inv["quotation_summary"]["variance_usd"] == 660.0
    assert len(inv["line_items"]) == 2
    assert inv["source_document"]["id"] == oa_doc["id"]

    # Confirm original quotation amounts were preserved untouched
    quotes_after = client.get("/api/financials/quotations").json()
    q_preserved = next(q for q in quotes_after if q["id"] == quote["id"])
    assert q_preserved["total_original"] == 5000.0
    assert q_preserved["quote_vs_invoiced_variance_usd"] == 660.0

    # 4. Partial Payment (2,000 EUR @ actual FX 1.11 + $30 bank fee)
    pay1 = client.post(
        "/api/financials/payments",
        json={
            "payment_date": "2026-11-25",
            "payment_method": "wire_transfer",
            "currency_paid": "EUR",
            "amount_paid_original": "2000.00",
            "actual_fx_rate_to_usd": "1.110000",
            "bank_fee_usd": "30.00",
            "reference_number": "WIRE-PARTIAL-01",
            "receipt_document_id": oa_doc["id"],
            "allocations": [{"invoice_id": inv["id"], "allocated_original": "2000.00"}],
        },
    )
    assert pay1.status_code == 201, pay1.text
    assert pay1.json()["total_settled_usd"] == 2250.0

    inv_mid = next(i for i in client.get("/api/financials/invoices").json() if i["id"] == inv["id"])
    assert inv_mid["status"] == "partially_paid"
    assert inv_mid["paid_original"] == 2000.0
    assert inv_mid["outstanding_original"] == 3500.0
    assert inv_mid["outstanding_usd"] == 3920.0

    # Prevent overpayment beyond remaining balance
    overpay = client.post(
        "/api/financials/payments",
        json={
            "payment_date": "2026-11-26",
            "payment_method": "wire_transfer",
            "currency_paid": "EUR",
            "amount_paid_original": "4000.00",
            "actual_fx_rate_to_usd": "1.110000",
            "allocations": [{"invoice_id": inv["id"], "allocated_original": "4000.00"}],
        },
    )
    assert overpay.status_code == 400

    # 5. Final settlement payment (3,500 EUR)
    pay2 = client.post(
        "/api/financials/payments",
        json={
            "payment_date": "2026-11-28",
            "payment_method": "wire_transfer",
            "currency_paid": "EUR",
            "amount_paid_original": "3500.00",
            "actual_fx_rate_to_usd": "1.115000",
            "bank_fee_usd": "0.00",
            "reference_number": "WIRE-FINAL-02",
            "allocations": [{"invoice_id": inv["id"], "allocated_original": "3500.00"}],
        },
    )
    assert pay2.status_code == 201

    inv_done = next(i for i in client.get("/api/financials/invoices").json() if i["id"] == inv["id"])
    assert inv_done["status"] == "paid"
    assert inv_done["outstanding_original"] == 0.0
    assert inv_done["outstanding_usd"] == 0.0

    # 6. Confirm zero duplicate files written in Document Vault
    pdfs_after = sorted(vault_path.rglob("*.pdf"))
    assert pdfs_after == pdfs_before


def test_financial_usd_expenditure_reports_all_six_dimensions(isolated_env):
    client = isolated_env["client"]

    # Add a secondary USPTO invoice in FY 2027 so multiple years, jurisdictions, firms & attorneys appear
    firms = client.get("/api/law-firms").json()
    us_firm = next(f for f in firms if "Cascadia" in f["name"])
    apps = client.get("/api/applications").json()
    us_app = next(a for a in apps if a["jurisdiction_code"] == "USPTO" and a["application_number"] == "US 00/000,003")

    inv_us = client.post(
        "/api/financials/invoices",
        json={
            "law_firm_id": us_firm["id"],
            "invoice_number": "INV-US-2027-015",
            "invoice_date": "2027-02-10",
            "currency": "USD",
            "line_items": [
                {
                    "application_id": us_app["id"],
                    "fee_category": "attorney_fee",
                    "stage": "OA Response",
                    "description": "Draft Response to Non-Final OA",
                    "amount_original": "1850.00",
                }
            ],
        },
    )
    assert inv_us.status_code == 201

    rep = client.get("/api/financials/reports").json()
    assert rep["base_currency"] == "USD"
    for dim in ("by_family", "by_application", "by_jurisdiction", "by_law_firm", "by_attorney", "by_financial_year"):
        assert len(rep[dim]) >= 1

    years = {r["financial_year"] for r in rep["by_financial_year"]}
    assert {2026, 2027}.issubset(years)

    jurs = {r["jurisdiction_code"] for r in rep["by_jurisdiction"]}
    assert {"EPO", "USPTO"}.issubset(jurs)

    # Filter report strictly to FY 2027
    fy2027 = client.get("/api/financials/reports", params={"financial_year": "2027"}).json()
    assert fy2027["summary_usd"]["invoiced_usd"] == 1850.0
    assert fy2027["summary_usd"]["outstanding_usd"] == 1850.0


def test_schema_migrations_0002_to_0004_backup_and_integrity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """
    Simulate the live upgrade path (0002 -> verified backup -> 0004 -> integrity_check + foreign_key_check)
    inside tmp_path before running against the real database.
    """
    cfg_path = tmp_path / "cfg" / "config.json"
    db_path = tmp_path / "cfg" / "live_sim.db"
    snap_dir = tmp_path / "cfg" / "snaps"
    vault_path = tmp_path / "ext" / "Vault"
    backup_dir = tmp_path / "ext" / "Backups"

    monkeypatch.setenv("PPM_CONFIG_PATH", str(cfg_path))
    monkeypatch.setenv("PPM_DB_PATH", str(db_path))
    monkeypatch.setenv("PPM_SNAPSHOTS_DIR", str(snap_dir))
    monkeypatch.setenv("PPM_VAULT_PATH", str(vault_path))
    monkeypatch.setenv("PPM_BACKUP_DIR", str(backup_dir))
    monkeypatch.setenv("PPM_ALLOW_EXTERNAL_DB_FOR_TESTS", "1")

    db_path.parent.mkdir(parents=True, exist_ok=True)
    backend_root = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_root / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")

    # 1. Start at revision 0002 with realistic Phase 1 data
    command.upgrade(alembic_cfg, "0002")
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO jurisdictions (code, name, default_currency, default_language) VALUES ('USPTO', 'United States', 'USD', 'English')"
        )
        conn.execute(
            "INSERT INTO patent_families (internal_ref, title, confidentiality_level, overall_status, created_at, updated_at) "
            "VALUES ('PF-MIG', 'Migration Test Family', 'unpublished_secret', 'active', datetime('now'), datetime('now'))"
        )
        conn.execute(
            "INSERT INTO law_firms (name, default_currency, created_at, updated_at) VALUES ('Test Firm', 'USD', datetime('now'), datetime('now'))"
        )
        conn.commit()

    get_engine(force_reload=True)
    SessionFactory = get_session_factory()
    with SessionFactory() as db:
        initialize_vault(str(vault_path), db)
        bkp = create_verified_backup(db, str(backup_dir), include_vault=True, notes="Pre-0004 simulation backup")
        vrep = verify_backup_archive(bkp["archive_path"])
        assert vrep["valid"] is True
        assert vrep["db_integrity"] == ["ok"]
    get_engine().dispose()

    # 2. Upgrade 0002 -> 0004 (Phase 3 target head)
    command.upgrade(alembic_cfg, "0004")

    with sqlite3.connect(str(db_path)) as conn:
        ver = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        assert ver == "0004"
        integrity = [r[0] for r in conn.execute("PRAGMA integrity_check;").fetchall()]
        assert integrity == ["ok"]
        fk_errs = conn.execute("PRAGMA foreign_key_check;").fetchall()
        assert fk_errs == []
        triggers = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'").fetchall()
        }
        assert {
            "trg_documents_ai",
            "trg_documents_ad",
            "trg_documents_au",
            "trg_deadlines_ai_must_be_provisional",
            "trg_deadlines_calculated_must_be_provisional",
            "trg_deadlines_protect_verified_update",
            "trg_deadlines_protect_verified_delete",
        }.issubset(triggers)
        fam_count = conn.execute("SELECT COUNT(*) FROM patent_families").fetchone()[0]
        assert fam_count == 1
