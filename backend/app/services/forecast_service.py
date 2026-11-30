from __future__ import annotations

import json
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from dateutil.relativedelta import relativedelta
from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.deadlines import Deadline, DeadlineRule
from app.models.documents_system import AuditLog
from app.models.financials import ForecastAssumption, ForecastItem, ForecastScenario
from app.models.portfolio import Jurisdiction, PatentApplication, PatentFamily
from app.services.financial_service import resolve_fx_rate

Q4 = Decimal("0.0001")
Q2 = Decimal("0.01")

DEFAULT_FALLBACK_FX: dict[str, Decimal] = {
    "USD": Decimal("1.000000"),
    "EUR": Decimal("1.085000"),
    "CAD": Decimal("0.725000"),
    "SGD": Decimal("0.745000"),
    "CNY": Decimal("0.138000"),
    "INR": Decimal("0.011800"),
    "VND": Decimal("0.000039"),
    "CHF": Decimal("1.130000"),
}

DEFAULT_FORECAST_ASSUMPTIONS: list[dict[str, Any]] = [
    # WIPO / PCT
    {"jurisdiction_code": "WIPO", "stage": "PCT Filing", "description": "Fictional PCT International Filing & Transmittal (Attorney + WIPO)", "currency": "CHF", "estimated_amount_original": "3800.00", "annuity_year": None},
    {"jurisdiction_code": "WIPO", "stage": "Office Action Response", "description": "Fictional PCT Chapter II / Written Opinion Response", "currency": "CHF", "estimated_amount_original": "1900.00", "annuity_year": None},
    # USPTO
    {"jurisdiction_code": "USPTO", "stage": "National Phase Entry", "description": "Fictional US 371 National Stage Entry (Small Entity + Counsel)", "currency": "USD", "estimated_amount_original": "2900.00", "annuity_year": None},
    {"jurisdiction_code": "USPTO", "stage": "Examination Request", "description": "Fictional USPTO Examination & IDS Prep", "currency": "USD", "estimated_amount_original": "950.00", "annuity_year": None},
    {"jurisdiction_code": "USPTO", "stage": "Office Action Response", "description": "Fictional USPTO Non-Final / Final Office Action Response", "currency": "USD", "estimated_amount_original": "3400.00", "annuity_year": None},
    {"jurisdiction_code": "USPTO", "stage": "Grant & Issuance", "description": "Fictional USPTO Issue Fee & Post-Allowance Review (Small Entity)", "currency": "USD", "estimated_amount_original": "1850.00", "annuity_year": None},
    {"jurisdiction_code": "USPTO", "stage": "Annuity / Maintenance", "description": "Fictional USPTO 3.5-Year Maintenance Fee (Small Entity)", "currency": "USD", "estimated_amount_original": "1000.00", "annuity_year": 4},
    {"jurisdiction_code": "USPTO", "stage": "Annuity / Maintenance", "description": "Fictional USPTO 7.5-Year Maintenance Fee (Small Entity)", "currency": "USD", "estimated_amount_original": "2000.00", "annuity_year": 8},
    # EPO
    {"jurisdiction_code": "EPO", "stage": "National Phase Entry", "description": "Fictional EPO Regional Phase Entry (Rule 159 EPC)", "currency": "EUR", "estimated_amount_original": "4100.00", "annuity_year": None},
    {"jurisdiction_code": "EPO", "stage": "Examination Request", "description": "Fictional EPO Examination & Designation Fees", "currency": "EUR", "estimated_amount_original": "1950.00", "annuity_year": None},
    {"jurisdiction_code": "EPO", "stage": "Office Action Response", "description": "Fictional EPO Art. 94(3) Response", "currency": "EUR", "estimated_amount_original": "3200.00", "annuity_year": None},
    {"jurisdiction_code": "EPO", "stage": "Grant & Issuance", "description": "Fictional EPO Rule 71(3) Grant & Unitary Patent / Validation", "currency": "EUR", "estimated_amount_original": "2600.00", "annuity_year": None},
    {"jurisdiction_code": "EPO", "stage": "Annuity / Maintenance", "description": "Fictional EPO Year 3 Renewal Fee", "currency": "EUR", "estimated_amount_original": "550.00", "annuity_year": 3},
    {"jurisdiction_code": "EPO", "stage": "Annuity / Maintenance", "description": "Fictional EPO Year 4 Renewal Fee", "currency": "EUR", "estimated_amount_original": "700.00", "annuity_year": 4},
    {"jurisdiction_code": "EPO", "stage": "Annuity / Maintenance", "description": "Fictional EPO Year 5 Renewal Fee", "currency": "EUR", "estimated_amount_original": "960.00", "annuity_year": 5},
    # CIPO
    {"jurisdiction_code": "CIPO", "stage": "National Phase Entry", "description": "Fictional CIPO National Phase Entry", "currency": "CAD", "estimated_amount_original": "2400.00", "annuity_year": None},
    {"jurisdiction_code": "CIPO", "stage": "Examination Request", "description": "Fictional CIPO Request for Examination + Small Entity Fee", "currency": "CAD", "estimated_amount_original": "1450.00", "annuity_year": None},
    {"jurisdiction_code": "CIPO", "stage": "Office Action Response", "description": "Fictional CIPO Examiner Report Response", "currency": "CAD", "estimated_amount_original": "2600.00", "annuity_year": None},
    {"jurisdiction_code": "CIPO", "stage": "Grant & Issuance", "description": "Fictional CIPO Final Fee & Issue Counsel Fee", "currency": "CAD", "estimated_amount_original": "1100.00", "annuity_year": None},
    {"jurisdiction_code": "CIPO", "stage": "Annuity / Maintenance", "description": "Fictional CIPO Year 3 Maintenance Fee", "currency": "CAD", "estimated_amount_original": "320.00", "annuity_year": 3},
    {"jurisdiction_code": "CIPO", "stage": "Annuity / Maintenance", "description": "Fictional CIPO Year 4 Maintenance Fee", "currency": "CAD", "estimated_amount_original": "340.00", "annuity_year": 4},
    # IPOS (Singapore)
    {"jurisdiction_code": "IPOS", "stage": "National Phase Entry", "description": "Fictional IPOS National Phase Entry", "currency": "SGD", "estimated_amount_original": "2600.00", "annuity_year": None},
    {"jurisdiction_code": "IPOS", "stage": "Examination Request", "description": "Fictional IPOS Search & Examination Request", "currency": "SGD", "estimated_amount_original": "2100.00", "annuity_year": None},
    {"jurisdiction_code": "IPOS", "stage": "Office Action Response", "description": "Fictional IPOS Written Opinion Response", "currency": "SGD", "estimated_amount_original": "2400.00", "annuity_year": None},
    {"jurisdiction_code": "IPOS", "stage": "Grant & Issuance", "description": "Fictional IPOS Certificate of Grant Request", "currency": "SGD", "estimated_amount_original": "950.00", "annuity_year": None},
    {"jurisdiction_code": "IPOS", "stage": "Annuity / Maintenance", "description": "Fictional IPOS Year 5 Renewal Fee", "currency": "SGD", "estimated_amount_original": "480.00", "annuity_year": 5},
    # CNIPA (China)
    {"jurisdiction_code": "CNIPA", "stage": "National Phase Entry", "description": "Fictional CNIPA National Phase + Chinese Sequence/Spec Translation", "currency": "CNY", "estimated_amount_original": "24500.00", "annuity_year": None},
    {"jurisdiction_code": "CNIPA", "stage": "Examination Request", "description": "Fictional CNIPA Substantive Examination Request", "currency": "CNY", "estimated_amount_original": "7500.00", "annuity_year": None},
    {"jurisdiction_code": "CNIPA", "stage": "Office Action Response", "description": "Fictional CNIPA First Office Action Response", "currency": "CNY", "estimated_amount_original": "13500.00", "annuity_year": None},
    {"jurisdiction_code": "CNIPA", "stage": "Grant & Issuance", "description": "Fictional CNIPA Grant Registration & Initial Annuity", "currency": "CNY", "estimated_amount_original": "6800.00", "annuity_year": None},
    {"jurisdiction_code": "CNIPA", "stage": "Annuity / Maintenance", "description": "Fictional CNIPA Year 3 Annuity Fee", "currency": "CNY", "estimated_amount_original": "3200.00", "annuity_year": 3},
    # IPVN (Viet Nam)
    {"jurisdiction_code": "IPVN", "stage": "National Phase Entry", "description": "Fictional IPVN National Phase + Vietnamese Translation", "currency": "VND", "estimated_amount_original": "48000000.00", "annuity_year": None},
    {"jurisdiction_code": "IPVN", "stage": "Examination Request", "description": "Fictional IPVN Substantive Examination Request", "currency": "VND", "estimated_amount_original": "18000000.00", "annuity_year": None},
    {"jurisdiction_code": "IPVN", "stage": "Office Action Response", "description": "Fictional IPVN Examination Office Action Response", "currency": "VND", "estimated_amount_original": "22000000.00", "annuity_year": None},
    {"jurisdiction_code": "IPVN", "stage": "Grant & Issuance", "description": "Fictional IPVN Grant Fee & Patent Publication", "currency": "VND", "estimated_amount_original": "15000000.00", "annuity_year": None},
    {"jurisdiction_code": "IPVN", "stage": "Annuity / Maintenance", "description": "Fictional IPVN Year 2 Annuity Renewal", "currency": "VND", "estimated_amount_original": "9500000.00", "annuity_year": 2},
    # IPIN (India)
    {"jurisdiction_code": "IPIN", "stage": "National Phase Entry", "description": "Fictional Indian Patent Office National Phase Entry (Startup/Small)", "currency": "INR", "estimated_amount_original": "115000.00", "annuity_year": None},
    {"jurisdiction_code": "IPIN", "stage": "Examination Request", "description": "Fictional IP India Form 18 Examination Request", "currency": "INR", "estimated_amount_original": "48000.00", "annuity_year": None},
    {"jurisdiction_code": "IPIN", "stage": "Office Action Response", "description": "Fictional IP India First Examination Report (FER) Response", "currency": "INR", "estimated_amount_original": "65000.00", "annuity_year": None},
    {"jurisdiction_code": "IPIN", "stage": "Grant & Issuance", "description": "Fictional IP India Grant & Form 27 Initial Annuity", "currency": "INR", "estimated_amount_original": "38000.00", "annuity_year": None},
    {"jurisdiction_code": "IPIN", "stage": "Annuity / Maintenance", "description": "Fictional IP India Year 3 Renewal Annuity", "currency": "INR", "estimated_amount_original": "24000.00", "annuity_year": 3},
]


def _q4(val: Decimal | int | float | str) -> Decimal:
    return Decimal(str(val)).quantize(Q4, rounding=ROUND_HALF_UP)


def _f2(val: Decimal | int | float | None) -> float:
    if val is None:
        return 0.0
    return float(Decimal(str(val)).quantize(Q2, rounding=ROUND_HALF_UP))


def _resolve_fx_with_fallback(
    db: Session,
    currency: str,
    as_of_date: date,
    explicit_rate: Decimal | None = None,
) -> Decimal:
    code = currency.strip().upper()
    if explicit_rate is not None:
        return Decimal(str(explicit_rate))
    try:
        rate, _rdate = resolve_fx_rate(db, code, as_of_date, None, None)
        return rate
    except HTTPException:
        if code in DEFAULT_FALLBACK_FX:
            return DEFAULT_FALLBACK_FX[code]
        raise


def _serialize_assumption(row: ForecastAssumption) -> dict[str, Any]:
    return {
        "id": row.id,
        "jurisdiction_code": row.jurisdiction_code,
        "stage": row.stage,
        "description": row.description,
        "currency": row.currency,
        "estimated_amount_original": _f2(row.estimated_amount_original),
        "estimated_amount_usd": _f2(row.estimated_amount_usd),
        "annuity_year": row.annuity_year,
        "source": row.source,
        "notes": row.notes,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def seed_default_forecast_assumptions(db: Session, commit: bool = True) -> dict[str, Any]:
    existing = {
        (a.jurisdiction_code, a.stage, a.annuity_year)
        for a in db.execute(select(ForecastAssumption)).scalars().all()
    }
    today = date.today()
    inserted = 0
    for tpl in DEFAULT_FORECAST_ASSUMPTIONS:
        jur = tpl["jurisdiction_code"]
        if not db.get(Jurisdiction, jur):
            continue
        key = (jur, tpl["stage"], tpl["annuity_year"])
        if key in existing:
            continue
        orig = _q4(tpl["estimated_amount_original"])
        rate = _resolve_fx_with_fallback(db, tpl["currency"], today)
        usd = _q4(orig * rate)
        db.add(
            ForecastAssumption(
                jurisdiction_code=jur,
                stage=tpl["stage"],
                description=tpl["description"],
                currency=tpl["currency"],
                estimated_amount_original=orig,
                estimated_amount_usd=usd,
                annuity_year=tpl["annuity_year"],
                source="fictional_benchmark",
                notes="UNVERIFIED FICTIONAL BENCHMARK — customize with counsel estimates before budgeting.",
            )
        )
        inserted += 1

    if inserted and commit:
        db.commit()
    elif inserted:
        db.flush()
    return {"inserted": inserted, "total": len(existing) + inserted}


def list_forecast_assumptions(
    db: Session,
    jurisdiction_code: str | None = None,
) -> list[dict[str, Any]]:
    stmt = select(ForecastAssumption).order_by(
        ForecastAssumption.jurisdiction_code.asc(),
        ForecastAssumption.stage.asc(),
        ForecastAssumption.annuity_year.asc(),
    )
    if jurisdiction_code:
        stmt = stmt.where(ForecastAssumption.jurisdiction_code == jurisdiction_code.strip().upper())
    rows = db.execute(stmt).scalars().all()
    return [_serialize_assumption(r) for r in rows]


def create_forecast_assumption(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    jur = payload["jurisdiction_code"].strip().upper()
    if not db.get(Jurisdiction, jur):
        raise HTTPException(status_code=404, detail=f"Jurisdiction '{jur}' not found.")
    curr = payload["currency"].strip().upper()
    orig = _q4(payload["estimated_amount_original"])
    rate = _resolve_fx_with_fallback(db, curr, date.today(), payload.get("fx_rate_to_usd"))
    usd = _q4(orig * rate)

    row = ForecastAssumption(
        jurisdiction_code=jur,
        stage=payload["stage"].strip(),
        description=payload["description"].strip(),
        currency=curr,
        estimated_amount_original=orig,
        estimated_amount_usd=usd,
        annuity_year=payload.get("annuity_year"),
        source=payload.get("source", "manual"),
        notes=payload.get("notes"),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _serialize_assumption(row)


def update_forecast_assumption(db: Session, assumption_id: int, updates: dict[str, Any]) -> dict[str, Any]:
    row = db.get(ForecastAssumption, assumption_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Forecast assumption {assumption_id} not found.")
    for field in ("stage", "description", "annuity_year", "source", "notes"):
        if field in updates:
            setattr(row, field, updates[field])
    if "currency" in updates and updates["currency"] is not None:
        row.currency = updates["currency"].strip().upper()
    if "estimated_amount_original" in updates and updates["estimated_amount_original"] is not None:
        row.estimated_amount_original = _q4(updates["estimated_amount_original"])

    explicit_fx = updates.get("fx_rate_to_usd")
    if (
        "currency" in updates
        or "estimated_amount_original" in updates
        or explicit_fx is not None
    ):
        rate = _resolve_fx_with_fallback(db, row.currency, date.today(), explicit_fx)
        row.estimated_amount_usd = _q4(Decimal(str(row.estimated_amount_original)) * rate)

    db.commit()
    db.refresh(row)
    return _serialize_assumption(row)


def delete_forecast_assumption(db: Session, assumption_id: int) -> dict[str, Any]:
    row = db.get(ForecastAssumption, assumption_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Forecast assumption {assumption_id} not found.")
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": assumption_id}


def _serialize_scenario(db: Session, sc: ForecastScenario) -> dict[str, Any]:
    items = db.execute(select(ForecastItem).where(ForecastItem.scenario_id == sc.id)).scalars().all()
    unweighted = sum((Decimal(str(i.estimated_usd)) for i in items), Decimal("0"))
    weighted = sum(
        (Decimal(str(i.estimated_usd)) * Decimal(i.probability_pct) / Decimal("100") for i in items),
        Decimal("0"),
    )
    return {
        "id": sc.id,
        "name": sc.name,
        "description": sc.description,
        "horizon_years": sc.horizon_years,
        "is_baseline": sc.is_baseline,
        "item_count": len(items),
        "total_unweighted_usd": _f2(unweighted),
        "total_weighted_usd": _f2(weighted),
        "created_at": sc.created_at.isoformat() if sc.created_at else None,
        "updated_at": sc.updated_at.isoformat() if sc.updated_at else None,
    }


def list_forecast_scenarios(db: Session) -> list[dict[str, Any]]:
    rows = db.execute(
        select(ForecastScenario).order_by(ForecastScenario.is_baseline.desc(), ForecastScenario.id.asc())
    ).scalars().all()
    return [_serialize_scenario(db, sc) for sc in rows]


def create_forecast_scenario(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("is_baseline"):
        for other in db.execute(select(ForecastScenario).where(ForecastScenario.is_baseline.is_(True))).scalars().all():
            other.is_baseline = False
    sc = ForecastScenario(
        name=payload["name"].strip(),
        description=payload.get("description"),
        horizon_years=int(payload.get("horizon_years", 5)),
        is_baseline=bool(payload.get("is_baseline", False)),
    )
    db.add(sc)
    db.commit()
    db.refresh(sc)
    return _serialize_scenario(db, sc)


def update_forecast_scenario(db: Session, scenario_id: int, updates: dict[str, Any]) -> dict[str, Any]:
    sc = db.get(ForecastScenario, scenario_id)
    if not sc:
        raise HTTPException(status_code=404, detail=f"Forecast scenario {scenario_id} not found.")
    if updates.get("is_baseline"):
        for other in db.execute(select(ForecastScenario).where(ForecastScenario.id != scenario_id)).scalars().all():
            other.is_baseline = False
    for field in ("name", "description", "horizon_years", "is_baseline"):
        if field in updates and updates[field] is not None:
            setattr(sc, field, updates[field])
    db.commit()
    db.refresh(sc)
    return _serialize_scenario(db, sc)


def delete_forecast_scenario(db: Session, scenario_id: int) -> dict[str, Any]:
    sc = db.get(ForecastScenario, scenario_id)
    if not sc:
        raise HTTPException(status_code=404, detail=f"Forecast scenario {scenario_id} not found.")
    db.delete(sc)
    db.commit()
    return {"deleted": True, "id": scenario_id}


def _find_assumption(
    assumptions: list[ForecastAssumption],
    jurisdiction_code: str,
    stage: str,
    annuity_year: int | None = None,
) -> ForecastAssumption | None:
    exact = [
        a for a in assumptions
        if a.jurisdiction_code == jurisdiction_code and a.stage == stage and a.annuity_year == annuity_year
    ]
    if exact:
        return exact[0]
    by_stage = [a for a in assumptions if a.jurisdiction_code == jurisdiction_code and a.stage == stage]
    return by_stage[0] if by_stage else None


def _map_deadline_to_stage(dl: Deadline, rule: DeadlineRule | None) -> str | None:
    if dl.classification == "internal_reminder":
        return None
    dtype = (rule.deadline_type if rule else "").lower()
    low_title = dl.title.lower()
    if "office_action" in dtype or "office action" in low_title or "art. 94(3)" in low_title:
        return "Office Action Response"
    if "exam" in dtype or "examination" in low_title:
        return "Examination Request"
    if "pct_national" in dtype or "national phase" in low_title or "national stage" in low_title or "regional phase" in low_title:
        return "National Phase Entry"
    if "priority" in dtype or "pct" in low_title or "paris" in low_title:
        return "PCT Filing"
    if dl.classification == "annuity" or "annuit" in low_title or "renewal" in low_title or "maintenance" in low_title:
        return "Annuity / Maintenance"
    return "Office Action Response"


def generate_scenario_forecast(
    db: Session,
    *,
    scenario_id: int,
    replace_existing: bool = True,
    target_national_jurisdictions: list[str] | None = None,
    cost_multiplier: Decimal = Decimal("1.0"),
    commit: bool = True,
) -> dict[str, Any]:
    """
    Generate multi-year USD expenditure projections driven by active portfolio applications,
    open statutory deadlines, and editable jurisdiction cost assumptions.
    Preserves original currency & FX rate on every projected item.
    """
    sc = db.get(ForecastScenario, scenario_id)
    if not sc:
        raise HTTPException(status_code=404, detail=f"Forecast scenario {scenario_id} not found.")

    assumptions = db.execute(select(ForecastAssumption)).scalars().all()
    if not assumptions:
        raise HTTPException(
            status_code=400,
            detail=(
                "No cost assumptions configured yet. Please add your jurisdiction cost assumptions first "
                "(or click 'Load fictional example costs' if you want placeholder examples) before generating a portfolio forecast."
            ),
        )

    if replace_existing:
        db.execute(delete(ForecastItem).where(ForecastItem.scenario_id == sc.id))
        db.flush()

    today = date.today()
    horizon_end = today + relativedelta(years=sc.horizon_years)
    target_jurs = [j.strip().upper() for j in (target_national_jurisdictions or ["USPTO", "EPO", "CIPO", "IPOS"])]

    apps = (
        db.execute(select(PatentApplication).where(PatentApplication.deleted_at.is_(None)))
        .scalars()
        .all()
    )
    apps_by_id = {a.id: a for a in apps}
    apps_by_family: dict[int, list[PatentApplication]] = {}
    for a in apps:
        apps_by_family.setdefault(a.family_id, []).append(a)

    rules_map = {r.id: r for r in db.execute(select(DeadlineRule)).scalars().all()}
    deadlines = (
        db.execute(select(Deadline).where(Deadline.status == "upcoming").order_by(Deadline.due_date.asc()))
        .scalars()
        .all()
    )

    generated: list[ForecastItem] = []
    seen_app_stage: set[tuple[int | None, str, str]] = set()

    def _add_item(
        *,
        family_id: int | None,
        application_id: int | None,
        jurisdiction_code: str,
        stage: str,
        proj_date: date,
        assumption: ForecastAssumption | None,
        probability_pct: int,
        note: str,
        dedup_key: tuple[int | None, str, str] | None = None,
    ) -> None:
        if proj_date < today or proj_date > horizon_end:
            return
        if assumption is None:
            return
        if dedup_key is not None and dedup_key in seen_app_stage:
            return
        if dedup_key is not None:
            seen_app_stage.add(dedup_key)

        orig = _q4(Decimal(str(assumption.estimated_amount_original)) * cost_multiplier)
        fx = _resolve_fx_with_fallback(db, assumption.currency, today)
        usd = _q4(orig * fx)
        item = ForecastItem(
            scenario_id=sc.id,
            family_id=family_id,
            application_id=application_id,
            jurisdiction_code=jurisdiction_code,
            stage=stage,
            projected_date=proj_date,
            currency=assumption.currency,
            estimated_original=orig,
            fx_rate_to_usd=fx,
            estimated_usd=usd,
            probability_pct=max(0, min(100, int(probability_pct))),
            notes=note,
        )
        db.add(item)
        generated.append(item)

    # 1. Open upcoming deadlines drive high-confidence near-term items
    for dl in deadlines:
        app = apps_by_id.get(dl.application_id)
        if not app:
            continue
        stage = _map_deadline_to_stage(dl, rules_map.get(dl.rule_id) if dl.rule_id else None)
        if not stage:
            continue
        target_jur = "WIPO" if stage == "PCT Filing" else app.jurisdiction_code
        asmp = _find_assumption(assumptions, target_jur, stage)
        prob = 95 if dl.verification_status == "verified" else 75
        proj_dt = dl.due_date if dl.due_date >= today else today
        _add_item(
            family_id=app.family_id,
            application_id=app.id,
            jurisdiction_code=target_jur,
            stage=stage,
            proj_date=proj_dt,
            assumption=asmp,
            probability_pct=prob,
            note=f"Driven by {dl.verification_status} deadline: {dl.title}",
            dedup_key=(app.id, target_jur, stage),
        )

    # 2. Active application lifecycle & multi-year annuities across horizon
    for app in apps:
        if app.status in ("expired", "abandoned", "lapsed", "withdrawn"):
            continue

        fam_apps = apps_by_family.get(app.family_id, [])
        existing_fam_jurs = {fa.jurisdiction_code for fa in fam_apps if fa.status != "expired"}
        anchor = app.filing_date or app.effective_priority_date or today

        if app.application_type == "provisional":
            has_pct = any(fa.application_type == "pct" for fa in fam_apps)
            if not has_pct:
                pct_dt = (app.effective_priority_date or app.filing_date or today) + relativedelta(months=12)
                if pct_dt < today:
                    pct_dt = today + relativedelta(months=2)
                _add_item(
                    family_id=app.family_id,
                    application_id=app.id,
                    jurisdiction_code="WIPO",
                    stage="PCT Filing",
                    proj_date=pct_dt,
                    assumption=_find_assumption(assumptions, "WIPO", "PCT Filing"),
                    probability_pct=85,
                    note=f"Projected PCT conversion from {app.application_number or 'provisional'}",
                    dedup_key=(app.id, "WIPO", "PCT Filing"),
                )
            for tj in target_jurs:
                if tj in existing_fam_jurs and tj != app.jurisdiction_code:
                    continue
                if tj == "WIPO":
                    continue
                np_dt = (app.effective_priority_date or app.filing_date or today) + relativedelta(months=30)
                if np_dt >= today:
                    _add_item(
                        family_id=app.family_id,
                        application_id=app.id,
                        jurisdiction_code=tj,
                        stage="National Phase Entry",
                        proj_date=np_dt,
                        assumption=_find_assumption(assumptions, tj, "National Phase Entry"),
                        probability_pct=70,
                        note=f"Planned {tj} national phase entry for family",
                        dedup_key=(app.id, tj, "National Phase Entry"),
                    )

        if app.status in ("filed", "drafting", "published") and app.application_type != "provisional":
            if app.jurisdiction_code != "WIPO":
                _add_item(
                    family_id=app.family_id,
                    application_id=app.id,
                    jurisdiction_code=app.jurisdiction_code,
                    stage="Examination Request",
                    proj_date=max(today + relativedelta(months=4), anchor + relativedelta(months=12)),
                    assumption=_find_assumption(assumptions, app.jurisdiction_code, "Examination Request"),
                    probability_pct=90,
                    note=f"Projected examination request for {app.application_number or app.jurisdiction_code}",
                    dedup_key=(app.id, app.jurisdiction_code, "Examination Request"),
                )
            _add_item(
                family_id=app.family_id,
                application_id=app.id,
                jurisdiction_code=app.jurisdiction_code,
                stage="Office Action Response",
                proj_date=max(today + relativedelta(months=10), anchor + relativedelta(months=18)),
                assumption=_find_assumption(assumptions, app.jurisdiction_code, "Office Action Response"),
                probability_pct=85,
                note=f"Projected prosecution response cycle for {app.application_number or app.jurisdiction_code}",
                dedup_key=(app.id, app.jurisdiction_code, "Office Action Response"),
            )
            if app.jurisdiction_code != "WIPO":
                _add_item(
                    family_id=app.family_id,
                    application_id=app.id,
                    jurisdiction_code=app.jurisdiction_code,
                    stage="Grant & Issuance",
                    proj_date=max(today + relativedelta(months=22), anchor + relativedelta(months=34)),
                    assumption=_find_assumption(assumptions, app.jurisdiction_code, "Grant & Issuance"),
                    probability_pct=70,
                    note=f"Projected allowance/grant fees for {app.application_number or app.jurisdiction_code}",
                    dedup_key=(app.id, app.jurisdiction_code, "Grant & Issuance"),
                )
        elif app.status == "under_examination":
            _add_item(
                family_id=app.family_id,
                application_id=app.id,
                jurisdiction_code=app.jurisdiction_code,
                stage="Office Action Response",
                proj_date=max(today + relativedelta(months=6), anchor + relativedelta(months=14)),
                assumption=_find_assumption(assumptions, app.jurisdiction_code, "Office Action Response"),
                probability_pct=85,
                note=f"Ongoing examination response reserve ({app.application_number or app.jurisdiction_code})",
                dedup_key=(app.id, app.jurisdiction_code, "Office Action Response"),
            )
            _add_item(
                family_id=app.family_id,
                application_id=app.id,
                jurisdiction_code=app.jurisdiction_code,
                stage="Grant & Issuance",
                proj_date=max(today + relativedelta(months=16), anchor + relativedelta(months=28)),
                assumption=_find_assumption(assumptions, app.jurisdiction_code, "Grant & Issuance"),
                probability_pct=75,
                note=f"Projected grant & issuance ({app.application_number or app.jurisdiction_code})",
                dedup_key=(app.id, app.jurisdiction_code, "Grant & Issuance"),
            )
        elif app.status == "allowed":
            _add_item(
                family_id=app.family_id,
                application_id=app.id,
                jurisdiction_code=app.jurisdiction_code,
                stage="Grant & Issuance",
                proj_date=today + relativedelta(months=4),
                assumption=_find_assumption(assumptions, app.jurisdiction_code, "Grant & Issuance"),
                probability_pct=95,
                note=f"Allowed application issue fee ({app.application_number or app.jurisdiction_code})",
                dedup_key=(app.id, app.jurisdiction_code, "Grant & Issuance"),
            )

        # Scheduled annuities from configured assumptions
        if app.application_type != "provisional" and app.jurisdiction_code != "WIPO":
            ann_asmps = [
                a
                for a in assumptions
                if a.jurisdiction_code == app.jurisdiction_code
                and a.stage == "Annuity / Maintenance"
                and a.annuity_year is not None
            ]
            annuity_base = app.grant_date if app.jurisdiction_code == "USPTO" and app.grant_date else anchor
            for aa in ann_asmps:
                due_dt = annuity_base + relativedelta(years=int(aa.annuity_year))
                _add_item(
                    family_id=app.family_id,
                    application_id=app.id,
                    jurisdiction_code=app.jurisdiction_code,
                    stage=f"Annuity Year {aa.annuity_year}",
                    proj_date=due_dt,
                    assumption=aa,
                    probability_pct=90 if app.status in ("granted", "allowed") else 65,
                    note=aa.description,
                    dedup_key=(app.id, app.jurisdiction_code, f"Annuity Year {aa.annuity_year}"),
                )

    db.flush()
    db.add(
        AuditLog(
            action="forecast_scenario_generated",
            entity_type="forecast_scenario",
            entity_id=str(sc.id),
            detail_json=json.dumps(
                {
                    "scenario_name": sc.name,
                    "horizon_years": sc.horizon_years,
                    "cost_multiplier": str(cost_multiplier),
                    "target_jurisdictions": target_jurs,
                    "generated_items": len(generated),
                }
            ),
        )
    )
    if commit:
        db.commit()
    return get_scenario_summary(db, sc.id)


def create_forecast_item(db: Session, scenario_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    sc = db.get(ForecastScenario, scenario_id)
    if not sc:
        raise HTTPException(status_code=404, detail=f"Forecast scenario {scenario_id} not found.")
    jur = payload["jurisdiction_code"].strip().upper()
    if not db.get(Jurisdiction, jur):
        raise HTTPException(status_code=404, detail=f"Jurisdiction '{jur}' not found.")

    fam_id = payload.get("family_id")
    app_id = payload.get("application_id")
    if app_id is not None:
        app = db.get(PatentApplication, app_id)
        if not app or app.deleted_at is not None:
            raise HTTPException(status_code=404, detail=f"Application {app_id} not found.")
        if fam_id is None:
            fam_id = app.family_id
    if fam_id is not None and not db.get(PatentFamily, fam_id):
        raise HTTPException(status_code=404, detail=f"Family {fam_id} not found.")

    curr = payload["currency"].strip().upper()
    orig = _q4(payload["estimated_original"])
    fx = _resolve_fx_with_fallback(db, curr, payload["projected_date"], payload.get("fx_rate_to_usd"))
    usd = _q4(orig * fx)

    item = ForecastItem(
        scenario_id=sc.id,
        family_id=fam_id,
        application_id=app_id,
        jurisdiction_code=jur,
        stage=payload["stage"].strip(),
        projected_date=payload["projected_date"],
        currency=curr,
        estimated_original=orig,
        fx_rate_to_usd=fx,
        estimated_usd=usd,
        probability_pct=int(payload.get("probability_pct", 100)),
        notes=payload.get("notes"),
    )
    db.add(item)
    db.commit()
    return get_scenario_summary(db, sc.id)


def update_forecast_item(db: Session, item_id: int, updates: dict[str, Any]) -> dict[str, Any]:
    item = db.get(ForecastItem, item_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Forecast item {item_id} not found.")
    for field in ("family_id", "application_id", "stage", "projected_date", "probability_pct", "notes"):
        if field in updates:
            setattr(item, field, updates[field])
    if "jurisdiction_code" in updates and updates["jurisdiction_code"] is not None:
        jur = updates["jurisdiction_code"].strip().upper()
        if not db.get(Jurisdiction, jur):
            raise HTTPException(status_code=404, detail=f"Jurisdiction '{jur}' not found.")
        item.jurisdiction_code = jur
    if "currency" in updates and updates["currency"] is not None:
        item.currency = updates["currency"].strip().upper()
    if "estimated_original" in updates and updates["estimated_original"] is not None:
        item.estimated_original = _q4(updates["estimated_original"])

    explicit_fx = updates.get("fx_rate_to_usd")
    if (
        "currency" in updates
        or "estimated_original" in updates
        or "projected_date" in updates
        or explicit_fx is not None
    ):
        fx = _resolve_fx_with_fallback(db, item.currency, item.projected_date, explicit_fx)
        item.fx_rate_to_usd = fx
        item.estimated_usd = _q4(Decimal(str(item.estimated_original)) * fx)

    db.commit()
    return get_scenario_summary(db, item.scenario_id)


def delete_forecast_item(db: Session, item_id: int) -> dict[str, Any]:
    item = db.get(ForecastItem, item_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Forecast item {item_id} not found.")
    sc_id = item.scenario_id
    db.delete(item)
    db.commit()
    return get_scenario_summary(db, sc_id)


def get_scenario_summary(db: Session, scenario_id: int) -> dict[str, Any]:
    sc = db.get(ForecastScenario, scenario_id)
    if not sc:
        raise HTTPException(status_code=404, detail=f"Forecast scenario {scenario_id} not found.")

    items = (
        db.execute(
            select(ForecastItem)
            .where(ForecastItem.scenario_id == sc.id)
            .order_by(ForecastItem.projected_date.asc(), ForecastItem.id.asc())
        )
        .scalars()
        .all()
    )
    fam_map = {f.id: f for f in db.execute(select(PatentFamily)).scalars().all()}
    app_map = {a.id: a for a in db.execute(select(PatentApplication)).scalars().all()}

    total_unweighted = Decimal("0")
    total_weighted = Decimal("0")
    by_year_map: dict[int, dict[str, Any]] = {}
    by_jur_map: dict[str, dict[str, Any]] = {}
    by_fam_map: dict[str, dict[str, Any]] = {}
    by_stage_map: dict[str, dict[str, Any]] = {}
    serialized_items: list[dict[str, Any]] = []

    for it in items:
        est_usd = Decimal(str(it.estimated_usd))
        weighted = (est_usd * Decimal(it.probability_pct)) / Decimal("100")
        total_unweighted += est_usd
        total_weighted += weighted

        fam = fam_map.get(it.family_id) if it.family_id else None
        app = app_map.get(it.application_id) if it.application_id else None
        yr = it.projected_date.year

        serialized_items.append(
            {
                "id": it.id,
                "scenario_id": it.scenario_id,
                "family_id": it.family_id,
                "family_internal_ref": fam.internal_ref if fam else None,
                "application_id": it.application_id,
                "application_number": app.application_number if app else None,
                "jurisdiction_code": it.jurisdiction_code,
                "stage": it.stage,
                "projected_date": it.projected_date.isoformat(),
                "projected_year": yr,
                "currency": it.currency,
                "estimated_original": _f2(it.estimated_original),
                "fx_rate_to_usd": float(it.fx_rate_to_usd),
                "estimated_usd": _f2(est_usd),
                "weighted_usd": _f2(weighted),
                "probability_pct": it.probability_pct,
                "notes": it.notes,
            }
        )

        yrec = by_year_map.setdefault(
            yr,
            {"year": yr, "unweighted_usd": Decimal("0"), "weighted_usd": Decimal("0"), "by_jurisdiction": {}},
        )
        yrec["unweighted_usd"] += est_usd
        yrec["weighted_usd"] += weighted
        yrec["by_jurisdiction"][it.jurisdiction_code] = (
            yrec["by_jurisdiction"].get(it.jurisdiction_code, Decimal("0")) + weighted
        )

        jrec = by_jur_map.setdefault(
            it.jurisdiction_code,
            {"jurisdiction_code": it.jurisdiction_code, "unweighted_usd": Decimal("0"), "weighted_usd": Decimal("0"), "item_count": 0},
        )
        jrec["unweighted_usd"] += est_usd
        jrec["weighted_usd"] += weighted
        jrec["item_count"] += 1

        fam_key = fam.internal_ref if fam else "Portfolio-Wide"
        frec = by_fam_map.setdefault(
            fam_key,
            {"family_id": it.family_id, "family_internal_ref": fam_key, "unweighted_usd": Decimal("0"), "weighted_usd": Decimal("0"), "item_count": 0},
        )
        frec["unweighted_usd"] += est_usd
        frec["weighted_usd"] += weighted
        frec["item_count"] += 1

        srec = by_stage_map.setdefault(
            it.stage,
            {"stage": it.stage, "unweighted_usd": Decimal("0"), "weighted_usd": Decimal("0"), "item_count": 0},
        )
        srec["unweighted_usd"] += est_usd
        srec["weighted_usd"] += weighted
        srec["item_count"] += 1

    by_year_out = []
    for yr in sorted(by_year_map):
        rec = by_year_map[yr]
        jur_flat = {k: _f2(v) for k, v in rec["by_jurisdiction"].items()}
        by_year_out.append(
            {
                "year": yr,
                "year_label": str(yr),
                "unweighted_usd": _f2(rec["unweighted_usd"]),
                "weighted_usd": _f2(rec["weighted_usd"]),
                "by_jurisdiction": jur_flat,
                **jur_flat,
            }
        )

    def _finalize_bucket(bucket: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for rec in bucket.values():
            rec["unweighted_usd"] = _f2(rec["unweighted_usd"])
            rec["weighted_usd"] = _f2(rec["weighted_usd"])
            out.append(rec)
        out.sort(key=lambda r: r["weighted_usd"], reverse=True)
        return out

    return {
        "base_currency": "USD",
        "scenario": {
            "id": sc.id,
            "name": sc.name,
            "description": sc.description,
            "horizon_years": sc.horizon_years,
            "is_baseline": sc.is_baseline,
        },
        "totals_usd": {
            "item_count": len(items),
            "unweighted_usd": _f2(total_unweighted),
            "weighted_usd": _f2(total_weighted),
        },
        "by_year": by_year_out,
        "by_jurisdiction": _finalize_bucket(by_jur_map),
        "by_family": _finalize_bucket(by_fam_map),
        "by_stage": _finalize_bucket(by_stage_map),
        "items": serialized_items,
    }


def compare_scenarios(db: Session, scenario_ids: list[int] | None = None) -> dict[str, Any]:
    stmt = select(ForecastScenario).order_by(ForecastScenario.is_baseline.desc(), ForecastScenario.id.asc())
    if scenario_ids:
        stmt = stmt.where(ForecastScenario.id.in_(scenario_ids))
    scenarios = db.execute(stmt).scalars().all()
    summaries = [get_scenario_summary(db, sc.id) for sc in scenarios]

    all_years = sorted({y["year"] for s in summaries for y in s["by_year"]})
    yearly_rows: list[dict[str, Any]] = []
    for yr in all_years:
        row: dict[str, Any] = {"year": yr, "year_label": str(yr)}
        for s in summaries:
            y_entry = next((y for y in s["by_year"] if y["year"] == yr), None)
            row[s["scenario"]["name"]] = y_entry["weighted_usd"] if y_entry else 0.0
        yearly_rows.append(row)

    return {
        "base_currency": "USD",
        "scenarios": [
            {
                **s["scenario"],
                **s["totals_usd"],
                "by_year": s["by_year"],
            }
            for s in summaries
        ],
        "yearly_comparison": yearly_rows,
    }
