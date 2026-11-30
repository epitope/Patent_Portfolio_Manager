from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.domain import (
    ForecastAssumptionCreate,
    ForecastAssumptionUpdate,
    ForecastGenerateRequest,
    ForecastItemCreate,
    ForecastItemUpdate,
    ForecastScenarioCreate,
    ForecastScenarioUpdate,
)
from app.services.forecast_service import (
    compare_scenarios,
    create_forecast_assumption,
    create_forecast_item,
    create_forecast_scenario,
    delete_forecast_assumption,
    delete_forecast_item,
    delete_forecast_scenario,
    generate_scenario_forecast,
    get_scenario_summary,
    list_forecast_assumptions,
    list_forecast_scenarios,
    seed_default_forecast_assumptions,
    update_forecast_assumption,
    update_forecast_item,
    update_forecast_scenario,
)

router = APIRouter(tags=["forecast"])


@router.get("/forecast/assumptions")
def get_assumptions(
    jurisdiction_code: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return list_forecast_assumptions(db, jurisdiction_code=jurisdiction_code)


@router.post("/forecast/assumptions/seed-defaults")
def seed_assumptions_endpoint(db: Session = Depends(get_db)) -> dict[str, Any]:
    return seed_default_forecast_assumptions(db, commit=True)


@router.post("/forecast/assumptions", status_code=201)
def add_assumption(
    payload: ForecastAssumptionCreate,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return create_forecast_assumption(db, payload.model_dump())


@router.patch("/forecast/assumptions/{assumption_id}")
def patch_assumption(
    assumption_id: int,
    payload: ForecastAssumptionUpdate,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return update_forecast_assumption(db, assumption_id, payload.model_dump(exclude_unset=True))


@router.delete("/forecast/assumptions/{assumption_id}")
def remove_assumption(assumption_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    return delete_forecast_assumption(db, assumption_id)


@router.get("/forecast/scenarios")
def get_scenarios(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return list_forecast_scenarios(db)


@router.get("/forecast/scenarios/compare")
def compare_scenarios_endpoint(
    scenario_ids: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    parsed_ids = [int(x.strip()) for x in scenario_ids.split(",") if x.strip()] if scenario_ids else None
    return compare_scenarios(db, scenario_ids=parsed_ids)


@router.post("/forecast/scenarios", status_code=201)
def add_scenario(
    payload: ForecastScenarioCreate,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return create_forecast_scenario(db, payload.model_dump())


@router.patch("/forecast/scenarios/{scenario_id}")
def patch_scenario(
    scenario_id: int,
    payload: ForecastScenarioUpdate,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return update_forecast_scenario(db, scenario_id, payload.model_dump(exclude_unset=True))


@router.delete("/forecast/scenarios/{scenario_id}")
def remove_scenario(scenario_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    return delete_forecast_scenario(db, scenario_id)


@router.get("/forecast/scenarios/{scenario_id}/summary")
def get_scenario_summary_endpoint(
    scenario_id: int,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_scenario_summary(db, scenario_id)


@router.post("/forecast/scenarios/{scenario_id}/generate")
def generate_scenario_endpoint(
    scenario_id: int,
    payload: ForecastGenerateRequest | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    req = payload or ForecastGenerateRequest()
    return generate_scenario_forecast(
        db,
        scenario_id=scenario_id,
        replace_existing=req.replace_existing,
        target_national_jurisdictions=req.target_national_jurisdictions,
        cost_multiplier=req.cost_multiplier,
    )


@router.post("/forecast/scenarios/{scenario_id}/items", status_code=201)
def add_forecast_item_endpoint(
    scenario_id: int,
    payload: ForecastItemCreate,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return create_forecast_item(db, scenario_id, payload.model_dump())


@router.patch("/forecast/items/{item_id}")
def patch_forecast_item_endpoint(
    item_id: int,
    payload: ForecastItemUpdate,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return update_forecast_item(db, item_id, payload.model_dump(exclude_unset=True))


@router.delete("/forecast/items/{item_id}")
def remove_forecast_item_endpoint(
    item_id: int,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return delete_forecast_item(db, item_id)
