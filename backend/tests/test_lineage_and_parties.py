from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from app.models.parties import (
    ApplicationApplicant,
    ApplicationAttorney,
    ApplicationInventor,
    ApplicationOwnership,
)
from app.models.portfolio import ApplicationRelationship, PatentApplication, PatentFamily


def test_multi_priority_lineage_and_self_link_rejection(isolated_env):
    client = isolated_env["client"]
    SessionFactory = isolated_env["SessionFactory"]

    with SessionFactory() as db:
        fam = db.execute(select(PatentFamily).where(PatentFamily.internal_ref == "PF-001")).scalar_one()
        pct = db.execute(
            select(PatentApplication).where(
                PatentApplication.family_id == fam.id,
                PatentApplication.application_type == "pct",
            )
        ).scalar_one()
        priority_parents = db.execute(
            select(ApplicationRelationship).where(
                ApplicationRelationship.child_application_id == pct.id,
                ApplicationRelationship.relationship_type == "priority_claim",
            )
        ).scalars().all()
        assert len(priority_parents) == 2

    # API must reject self-referential parent == child links
    resp = client.post(
        "/api/relationships",
        json={
            "parent_application_id": pct.id,
            "child_application_id": pct.id,
            "relationship_type": "continuation",
        },
    )
    assert resp.status_code == 400


def test_ownership_transfer_and_counsel_change_preserve_history(isolated_env):
    client = isolated_env["client"]
    SessionFactory = isolated_env["SessionFactory"]

    with SessionFactory() as db:
        us_nat = db.execute(
            select(PatentApplication).where(PatentApplication.application_number == "US 00/000,003")
        ).scalar_one()
        app_id = us_nat.id
        inventors = db.execute(
            select(ApplicationInventor).where(ApplicationInventor.application_id == app_id)
        ).scalars().all()
        assert len(inventors) == 3

    # Transfer ownership from Sample BioLabs Inc. (100%) to co-owners (70% / 30%)
    entities = client.get("/api/legal-entities").json()
    company = next(e for e in entities if "Sample BioLabs Inc." in e["name"])
    partner = next(e for e in entities if "Pacific BioInstitute" in e["name"])

    resp = client.post(
        f"/api/applications/{app_id}/ownerships/transfer",
        json={
            "effective_date": "2026-12-01",
            "transfer_type": "co_ownership",
            "close_previous_current": True,
            "new_owners": [
                {"legal_entity_id": company["id"], "ownership_share_pct": 70, "recordation_ref": "TEST-REEL-1"},
                {"legal_entity_id": partner["id"], "ownership_share_pct": 30, "recordation_ref": "TEST-REEL-1"},
            ],
        },
    )
    assert resp.status_code == 201

    with SessionFactory() as db:
        all_owners = (
            db.execute(
                select(ApplicationOwnership)
                .where(ApplicationOwnership.application_id == app_id)
                .order_by(ApplicationOwnership.id.asc())
            )
            .scalars()
            .all()
        )
        historical = [o for o in all_owners if not o.is_current]
        current = [o for o in all_owners if o.is_current]
        assert len(historical) == 1
        assert historical[0].effective_to == date(2026, 11, 30)
        assert len(current) == 2
        assert sum(float(o.ownership_share_pct) for o in current) == 100.0

        # Verify PF-001 provisional retains historical applicant + historical counsel rows
        p1 = db.execute(
            select(PatentApplication).where(PatentApplication.application_number == "US 00/000,001")
        ).scalar_one()
        applicants = db.execute(
            select(ApplicationApplicant).where(ApplicationApplicant.application_id == p1.id)
        ).scalars().all()
        counsel = db.execute(
            select(ApplicationAttorney).where(ApplicationAttorney.application_id == p1.id)
        ).scalars().all()
        assert any(not a.is_current for a in applicants)
        assert any(a.is_current for a in applicants)
        assert any(not c.is_current for c in counsel)
        assert any(c.is_current for c in counsel)
