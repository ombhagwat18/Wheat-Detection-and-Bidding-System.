"""Market page: cached mandi prices from data.gov.in plus links to the official trading platforms."""
from datetime import date, datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ... import repositories as repo
from ...database.session import get_db
from ...models import User
from ...services import mandi
from ..deps import client_ip, get_current_user, require_admin

router = APIRouter(prefix="/market", tags=["market"])


class CommoditySummary(BaseModel):
    commodity: str
    date: Optional[date]
    markets: int
    min_modal: Optional[float] = None
    max_modal: Optional[float] = None
    median_modal: Optional[float] = None
    previous_date: Optional[date] = None
    previous_median_modal: Optional[float] = None


class MarketRow(BaseModel):
    arrival_date: date
    state: str
    district: str
    market: str
    variety: str
    grade: str
    min_price: Optional[float]
    max_price: Optional[float]
    modal_price: float


class StateRow(BaseModel):
    state: str
    markets: int
    median_modal: float


class TrendPoint(BaseModel):
    date: date
    markets: int
    min_modal: float
    max_modal: float
    median_modal: float


class MarketOverview(BaseModel):
    configured: bool
    refreshing: bool = False
    source: str = mandi.SOURCE_URL
    unit: str = "Rs per quintal"
    last_fetched: Optional[datetime]
    commodities: List[CommoditySummary]
    official_links: List[dict] = mandi.OFFICIAL_LINKS
    note: str = ("Prices are reported by APMC markets to Agmarknet and published on data.gov.in. They are "
                 "reference prices, not offers. This app does not buy, sell or bid; use the official platforms.")


def _commodity(c: str) -> str:
    if c not in mandi.COMMODITIES:
        raise HTTPException(400, f"Unknown commodity. Use one of: {', '.join(mandi.COMMODITIES)}")
    return c


@router.get("", response_model=MarketOverview)
def overview(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from sqlalchemy import func, select
    from ...core.config import get_settings
    from ...models import MandiPrice
    configured = bool(get_settings().mandi_api_key)
    refreshing = configured and mandi.is_stale(db) and mandi.refresh_in_background()
    return MarketOverview(configured=configured, refreshing=bool(refreshing), last_fetched=db.scalar(select(func.max(MandiPrice.fetched_at))),
                          commodities=[CommoditySummary(**r) for r in mandi.summary(db)])


@router.get("/prices", response_model=List[MarketRow])
def prices(commodity: str = Query("Wheat", max_length=80), state: Optional[str] = Query(None, max_length=80),
           on: Optional[date] = None, limit: int = Query(200, ge=1, le=1000),
           _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [MarketRow.model_validate(r, from_attributes=True)
            for r in mandi.markets(db, _commodity(commodity), state, on, limit)]


@router.get("/states", response_model=List[StateRow])
def states(commodity: str = Query("Wheat", max_length=80), _: User = Depends(get_current_user),
           db: Session = Depends(get_db)):
    return [StateRow(**r) for r in mandi.states(db, _commodity(commodity))]


@router.get("/trend", response_model=List[TrendPoint])
def trend(commodity: str = Query("Wheat", max_length=80), state: Optional[str] = Query(None, max_length=80),
          days: int = Query(90, ge=1, le=730), _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [TrendPoint(**r) for r in mandi.trend(db, _commodity(commodity), state, days)]


@router.post("/refresh")
def refresh(request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    try:
        r = mandi.refresh(db, force=True)
    except mandi.MandiUnavailable as e:
        raise HTTPException(503, str(e))
    repo.audit(db, "market.refresh", admin.id, details={k: str(v) for k, v in r.items()}, ip=client_ip(request))
    db.commit()
    return r
