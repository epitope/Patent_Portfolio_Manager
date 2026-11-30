from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from app.models.deadlines import Deadline, DeadlineChangeLog, DeadlineRule
from app.models.portfolio import PatentApplication, PatentFamily
from app.services.deadline_engine import (
    generate_provisional_deadlines,
    manual_unlock_and_update_deadline,
    preview_rule_deadlines,
    supersede_deadline_rule,
)


def test_historical_cipo_rule_resolution_without_hardcoding(isolated_env):
    SessionFactory = isolated_env["SessionFactory"]
    with SessionFactory() as db:
        fam = db.execute(select(PatentFamily).where(PatentFamily.internal_ref == "PF-003")).scalar_one()
        # Legacy CIPO filing on 2019-06-10 (prior to 2019-10-30 cutoff) -> must resolve 5-year rule (2024-06-10)
        ca_old = db.execute(
            select(PatentApplication).where(PatentApplication.application_number == "CA 0,000,002")
        ).scalar_one()
        old_preview = preview_rule_deadlines(db, ca_old.id, include_pct_targets=False)
        req_exam_old = [c for c in old_preview if c["rule_code"] == "CIPO_REQ_EXAM"]
        assert len(req_exam_old) == 1
        assert req_exam_old[0]["due_date"] == "2024-06-10"

        # New CIPO filing on 2025-06-10 (post 2019-10-30 cutoff) -> must resolve 4-year rule (2029-06-10)
        ca_new = PatentApplication(
            family_id=fam.id,
            jurisdiction_code="CIPO",
            application_type="direct_non_provisional",
            application_number="CA 0,000,099",
            filing_date=date(2025, 6, 10),
            status="filed",
        )
        db.add(ca_new)
        db.commit()
        db.refresh(ca_new)

        new_preview = preview_rule_deadlines(db, ca_new.id, include_pct_targets=False)
        req_exam_new = [c for c in new_preview if c["rule_code"] == "CIPO_REQ_EXAM"]
        assert len(req_exam_new) == 1
        assert req_exam_new[0]["due_date"] == "2029-06-10"


def test_sqlite_triggers_protect_verified_deadlines_and_ai_provisional(isolated_env):
    SessionFactory = isolated_env["SessionFactory"]

    with SessionFactory() as db:
        us_nat = db.execute(
            select(PatentApplication).where(PatentApplication.application_number == "US 00/000,003")
        ).scalar_one()

        # 1. Trigger must abort inserting an AI-extracted deadline as verified directly
        bad_ai = Deadline(
            application_id=us_nat.id,
            title="Invalid pre-verified AI deadline",
            classification="statutory_non_extendable",
            due_date=date(2027, 8, 1),
            source_type="ai_extracted",
            verification_status="verified",
        )
        db.add(bad_ai)
        with pytest.raises(DBAPIError, match="AI-generated deadlines must always start as provisional"):
            db.commit()
        db.rollback()

        # 2. Trigger must abort un-unlocked direct UPDATE on a verified deadline
        verified_dl = db.execute(
            select(Deadline).where(
                Deadline.application_id == us_nat.id,
                Deadline.verification_status == "verified",
            )
        ).scalars().first()
        assert verified_dl is not None
        original_due = verified_dl.due_date

        verified_dl.due_date = date(2027, 9, 9)
        with pytest.raises(DBAPIError, match="Verified deadline is locked"):
            db.commit()
        db.rollback()

        # 3. Trigger must abort un-unlocked direct DELETE on a verified deadline
        verified_dl = db.get(Deadline, verified_dl.id)
        assert verified_dl is not None
        db.delete(verified_dl)
        with pytest.raises(DBAPIError, match="Verified deadline cannot be deleted"):
            db.commit()
        db.rollback()

        # 4. Explicit manual unlock with reason succeeds, writes audit log, and re-locks afterward
        updated = manual_unlock_and_update_deadline(
            db=db,
            deadline_id=verified_dl.id,
            updates={"due_date": date(2027, 2, 22)},
            reason="Verified USPTO holiday shift adjustment",
        )
        assert updated.due_date == date(2027, 2, 22)

        logs = (
            db.execute(
                select(DeadlineChangeLog).where(
                    DeadlineChangeLog.deadline_id == verified_dl.id,
                    DeadlineChangeLog.change_source == "user_unlocked_verified",
                )
            )
            .scalars()
            .all()
        )
        assert len(logs) == 1
        assert logs[0].old_value == original_due.isoformat()
        assert logs[0].new_value == "2027-02-22"

        # Confirm it is immediately locked again after the transaction
        updated.title = "Unauthorized automatic overwrite"
        with pytest.raises(DBAPIError, match="Verified deadline is locked"):
            db.commit()
        db.rollback()


def test_superseding_rule_does_not_modify_verified_deadlines(isolated_env):
    SessionFactory = isolated_env["SessionFactory"]
    with SessionFactory() as db:
        verified_before = db.execute(
            select(Deadline).where(Deadline.verification_status == "verified")
        ).scalars().all()
        snapshot_dates = {d.id: d.due_date for d in verified_before}

        rule = db.execute(
            select(DeadlineRule).where(
                DeadlineRule.rule_code == "EPO_OA_RESPONSE",
                DeadlineRule.effective_to.is_(None),
            )
        ).scalar_one()
        old_r, new_r = supersede_deadline_rule(
            db=db,
            rule_id=rule.id,
            new_effective_from=date(2027, 1, 1),
            payload={
                "period_value": 5,
                "period_unit": "months",
                "legal_basis": "Hypothetical EPC Rule 132 Amendment",
                "official_source": "EPO Official Journal",
                "verification_status": "draft",
            },
        )
        assert old_r.effective_to == date(2026, 12, 31)
        assert old_r.superseded_by_rule_id == new_r.id
        assert new_r.effective_to is None

        verified_after = db.execute(
            select(Deadline).where(Deadline.verification_status == "verified")
        ).scalars().all()
        assert {d.id: d.due_date for d in verified_after} == snapshot_dates


def test_all_seeded_sample_rules_are_unverified_and_require_traceable_source(isolated_env):
    client = isolated_env["client"]
    SessionFactory = isolated_env["SessionFactory"]

    with SessionFactory() as db:
        rules = db.execute(select(DeadlineRule)).scalars().all()
        assert len(rules) == 14
        # Every single sample rule must start unverified
        assert all(r.verification_status == "draft" for r in rules)
        assert all(r.verified_at is None for r in rules)

        # Pick a sample rule without an official_source_url (e.g. IPOS_PCT_NAT_PHASE)
        no_url_rule = next(r for r in rules if not r.official_source_url)
        rule_id = no_url_rule.id

        # 1. API must reject verifying a rule that lacks an official_source_url
        bad_resp = client.post(f"/api/deadline-rules/{rule_id}/verify", json={})
        assert bad_resp.status_code == 400
        assert "official_source_url" in bad_resp.json()["detail"]

        # 2. API must reject placeholder legal basis/source even if URL provided
        bad_placeholder = client.post(
            f"/api/deadline-rules/{rule_id}/verify",
            json={
                "legal_basis": "TBD",
                "official_source": "Sample",
                "official_source_url": "https://www.ipos.gov.sg",
            },
        )
        assert bad_placeholder.status_code == 400

        # 3. Direct SQL UPDATE without official_source_url must be aborted by SQLite trigger
        no_url_rule.verification_status = "verified"
        with pytest.raises(DBAPIError, match="official_source_url"):
            db.commit()
        db.rollback()

    # 4. Verifying with complete traceable source + official URL succeeds
    ok_resp = client.post(
        f"/api/deadline-rules/{rule_id}/verify",
        json={
            "legal_basis": "Singapore Patents Act 1994, s. 86; Patents Rules r. 86",
            "official_source": "Intellectual Property Office of Singapore (IPOS) Patents Act & Rules",
            "official_source_url": "https://www.ipos.gov.sg/about-ip/patents",
            "verification_notes": "Verified against official IPOS legislation portal.",
        },
    )
    assert ok_resp.status_code == 200
    body = ok_resp.json()
    assert body["verification_status"] == "verified"
    assert body["verified_at"] is not None
    assert body["official_source_url"] == "https://www.ipos.gov.sg/about-ip/patents"


def test_paris_priority_12m_applies_to_first_filings_any_jurisdiction_only(isolated_env):
    SessionFactory = isolated_env["SessionFactory"]
    with SessionFactory() as db:
        paris_rule = db.execute(
            select(DeadlineRule).where(DeadlineRule.rule_code == "PARIS_PRIORITY_12M")
        ).scalar_one()
        assert paris_rule.verification_status == "draft"
        assert paris_rule.verified_at is None

        fam = db.execute(select(PatentFamily).where(PatentFamily.internal_ref == "PF-002")).scalar_one()

        # 1. USPTO provisional first filing -> must match PARIS_PRIORITY_12M & create provisional deadline
        us_prov = PatentApplication(
            family_id=fam.id,
            jurisdiction_code="USPTO",
            application_type="provisional",
            application_number="US 00/000,011",
            filing_date=date(2026, 4, 15),
            effective_priority_date=date(2026, 4, 15),
            status="filed",
        )
        db.add(us_prov)
        db.flush()

        prov_preview = preview_rule_deadlines(db, us_prov.id, include_pct_targets=False)
        prov_paris = [c for c in prov_preview if c["rule_code"] == "PARIS_PRIORITY_12M"]
        assert len(prov_paris) == 1
        assert prov_paris[0]["due_date"] == "2027-04-15"
        assert prov_paris[0]["rule_verification_status"] == "draft"

        created = generate_provisional_deadlines(db, us_prov.id, include_pct_targets=False)
        paris_deadlines = [dl for dl in created if dl.rule_id == paris_rule.id]
        assert len(paris_deadlines) == 1
        assert paris_deadlines[0].due_date == date(2027, 4, 15)
        assert paris_deadlines[0].verification_status == "provisional"
        assert paris_deadlines[0].source_type == "rule_generated"

        # 2. First direct filing in another jurisdiction (e.g. EPO) -> also gets PARIS_PRIORITY_12M
        ep_first = PatentApplication(
            family_id=fam.id,
            jurisdiction_code="EPO",
            application_type="direct_non_provisional",
            application_number="EP 00000011.0",
            filing_date=date(2026, 5, 1),
            status="filed",
        )
        db.add(ep_first)
        db.flush()
        ep_preview = preview_rule_deadlines(db, ep_first.id, include_pct_targets=False)
        ep_paris = [c for c in ep_preview if c["rule_code"] == "PARIS_PRIORITY_12M"]
        assert len(ep_paris) == 1
        assert ep_paris[0]["due_date"] == "2027-05-01"

        # 3. National-phase applications must NEVER get PARIS_PRIORITY_12M (neither fresh nor seeded)
        nat_no_parent = PatentApplication(
            family_id=fam.id,
            jurisdiction_code="USPTO",
            application_type="national_phase",
            application_number="US 00/000,012",
            filing_date=date(2026, 6, 1),
            status="filed",
        )
        db.add(nat_no_parent)
        db.flush()
        nat_preview = preview_rule_deadlines(db, nat_no_parent.id, include_pct_targets=False)
        assert not any(c["rule_code"] == "PARIS_PRIORITY_12M" for c in nat_preview)
        assert generate_provisional_deadlines(db, nat_no_parent.id, include_pct_targets=False) == []

        us_nat = db.execute(
            select(PatentApplication).where(PatentApplication.application_number == "US 00/000,003")
        ).scalar_one()
        assert not any(
            c["rule_code"] == "PARIS_PRIORITY_12M"
            for c in preview_rule_deadlines(db, us_nat.id, include_pct_targets=False)
        )

        # 4. Continuations, divisionals, CIPs, PCT claiming priority, & secondary Paris filings do NOT get PARIS_PRIORITY_12M
        cip_app = PatentApplication(
            family_id=fam.id,
            jurisdiction_code="USPTO",
            application_type="cip",
            application_number="US 00/000,013",
            filing_date=date(2026, 6, 10),
            status="filed",
        )
        db.add(cip_app)
        db.flush()
        assert not any(
            c["rule_code"] == "PARIS_PRIORITY_12M"
            for c in preview_rule_deadlines(db, cip_app.id, include_pct_targets=False)
        )

        for app_num in ("US 00/000,004", "EP 00000002.0", "PCT/XX2026/000001", "CA 0,000,002"):
            app_row = db.execute(
                select(PatentApplication).where(PatentApplication.application_number == app_num)
            ).scalar_one()
            assert not any(
                c["rule_code"] == "PARIS_PRIORITY_12M"
                for c in preview_rule_deadlines(db, app_row.id, include_pct_targets=False)
            ), f"Unexpected PARIS_PRIORITY_12M match on {app_num}"
