"""Mandi (APMC market) prices from the free Government of India Open Government Data platform.

Source: data.gov.in resource 9ef84268-d588-465a-a308-a864a43d0070, "Current Daily Price of Various
Commodities from Various Markets (Mandi)", published by the Ministry of Agriculture and Farmers Welfare
(Agmarknet). Prices are Rs per quintal. The API is free but needs a key (register at data.gov.in) and is
rate-limited, so records are cached in the mandi_prices table and refreshed at most every
MANDI_REFRESH_MINUTES. Every value shown in the app comes from a stored record; nothing is estimated.
"""
import logging
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..models import MandiPrice

log = logging.getLogger("wheat.mandi")

RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"
SOURCE_URL = "https://www.data.gov.in/resource/current-daily-price-various-commodities-various-markets-mandi"
PAGE = 1000  # data.gov.in max records per request (the public sample key returns only 10)
UNIQUE_KEY = ("arrival_date", "state", "district", "market", "commodity", "variety", "grade")  # uq_mandi_prices_record
# data.gov.in stalls requests carrying the default python-httpx User-Agent, so send an explicit one.
HEADERS = {"User-Agent": "WheatVisionQC/1.0 (+mandi price cache)", "Accept": "application/json"}

# Commodity names exactly as Agmarknet spells them. Wheat first: it is the commodity this app inspects.
COMMODITIES = ["Wheat", "Paddy(Dhan)(Common)", "Rice", "Maize", "Bajra(Pearl Millet/Cumbu)", "Jowar(Sorghum)",
               "Barley (Jau)", "Bengal Gram(Gram)(Whole)", "Arhar (Tur/Red Gram)(Whole)", "Mustard", "Soyabean"]

# Official platforms for actual selling and bidding. This app links to them; it does not trade.
OFFICIAL_LINKS = [
    {"name": "e-NAM (National Agriculture Market)", "url": "https://enam.gov.in/web/",
     "what": "Online trading across linked APMC mandis. Registration for farmers, traders and FPOs."},
    {"name": "FCI Open Market Sale Scheme (OMSS) wheat e-auction", "url": "https://fci.gov.in/",
     "what": "Weekly e-auctions of FCI wheat stock to bulk buyers and processors (see the OMSS tenders)."},
    {"name": "Agmarknet", "url": "https://agmarknet.gov.in/",
     "what": "Daily arrivals and prices reported by APMC markets. Source of the prices shown here."},
    {"name": "Open Government Data (data.gov.in)", "url": SOURCE_URL,
     "what": "Free API used by this app. Requires a personal API key."},
]

_lock = threading.Lock()


class MandiUnavailable(Exception):
    pass


def _parse_date(s: str) -> Optional[date]:
    try:
        return datetime.strptime(s.strip(), "%d/%m/%Y").date()
    except (ValueError, AttributeError):
        return None


def _num(v) -> Optional[float]:
    try:
        f = float(v)
        return f if f >= 0 else None
    except (TypeError, ValueError):
        return None


def _fetch(client: httpx.Client, commodity: str, key: str) -> List[dict]:
    rows, offset = [], 0
    while True:
        r = client.get(f"https://api.data.gov.in/resource/{RESOURCE_ID}",
                       params={"api-key": key, "format": "json", "limit": PAGE, "offset": offset,
                               "filters[commodity]": commodity})
        if r.status_code == 429:
            if rows:  # keep what this commodity already returned
                return rows
            raise MandiUnavailable("data.gov.in rate limit reached; try again later or use your own API key.")
        r.raise_for_status()
        body = r.json()
        recs = body.get("records") or []
        rows.extend(recs)
        total = int(body.get("total") or 0)
        offset += len(recs)
        # A short page means the key caps page size (the public sample key returns 10): stop instead of
        # issuing dozens of calls that would hit the rate limit.
        if len(recs) < PAGE or offset >= total or offset >= 10 * PAGE:
            return rows


def refresh(db: Session, force: bool = False) -> dict:
    """Pull today's records for the tracked commodities and upsert them. Returns a short status dict."""
    s = get_settings()
    if not s.mandi_api_key:
        raise MandiUnavailable("MANDI_API_KEY is not set. Get a free key at https://www.data.gov.in/ (My Account > API key).")
    if not _lock.acquire(blocking=False):
        return {"refreshed": False, "reason": "a refresh is already running"}
    try:
        last = db.scalar(select(func.max(MandiPrice.fetched_at)))
        if not force and last and datetime.now(timezone.utc) - last < timedelta(minutes=s.mandi_refresh_minutes):
            return {"refreshed": False, "reason": "cache is fresh", "fetched_at": last}
        now = datetime.now(timezone.utc)
        n = 0
        with httpx.Client(timeout=30, headers=HEADERS) as client:
            for i, c in enumerate(COMMODITIES):
                if i:
                    time.sleep(1.5)  # stay under the per-key rate limit
                try:
                    recs = _fetch(client, c, s.mandi_api_key)
                except MandiUnavailable:
                    raise
                except Exception as e:  # one commodity failing must not drop the others
                    log.warning("mandi fetch failed for %s: %s", c, e)
                    continue
                values = {}
                for r in recs:
                    d = _parse_date(r.get("arrival_date", ""))
                    modal = _num(r.get("modal_price"))
                    if d is None or modal is None:
                        continue
                    row = dict(arrival_date=d, state=str(r.get("state", ""))[:80],
                               district=str(r.get("district", ""))[:80], market=str(r.get("market", ""))[:150],
                               commodity=c[:80],  # the filter name; the API may echo another spelling
                               variety=str(r.get("variety", ""))[:80],
                               grade=str(r.get("grade", ""))[:40], min_price=_num(r.get("min_price")),
                               max_price=_num(r.get("max_price")), modal_price=modal, fetched_at=now)
                    # The API can repeat a record; one upsert may not touch the same unique key twice.
                    values[tuple(row[k] for k in UNIQUE_KEY)] = row
                values = list(values.values())
                for i in range(0, len(values), 500):
                    stmt = insert(MandiPrice).values(values[i:i + 500])
                    stmt = stmt.on_conflict_do_update(
                        constraint="uq_mandi_prices_record",
                        set_={k: stmt.excluded[k] for k in ("min_price", "max_price", "modal_price", "fetched_at")})
                    db.execute(stmt)
                n += len(values)
        db.commit()
        log.info("mandi refresh stored %d records", n)
        return {"refreshed": True, "records": n, "fetched_at": now}
    finally:
        _lock.release()


def is_stale(db: Session) -> bool:
    last = db.scalar(select(func.max(MandiPrice.fetched_at)))
    return last is None or datetime.now(timezone.utc) - last >= timedelta(minutes=get_settings().mandi_refresh_minutes)


def refresh_in_background() -> bool:
    """Start a refresh in a daemon thread so page loads never wait on data.gov.in. Returns True if started."""
    if not get_settings().mandi_api_key or _lock.locked():
        return False

    def job():
        from ..database.session import SessionLocal
        try:
            with SessionLocal() as db:
                refresh(db)
        except Exception as e:
            log.warning("background mandi refresh failed: %s", e)

    threading.Thread(target=job, name="mandi-refresh", daemon=True).start()
    return True


def _latest_date(db: Session, commodity: str) -> Optional[date]:
    return db.scalar(select(func.max(MandiPrice.arrival_date)).where(MandiPrice.commodity == commodity))


def summary(db: Session) -> List[dict]:
    """One row per tracked commodity: latest arrival date, market count, and modal price spread on that date."""
    out = []
    for c in COMMODITIES:
        d = _latest_date(db, c)
        if d is None:
            out.append({"commodity": c, "date": None, "markets": 0})
            continue
        row = db.execute(select(func.count(), func.min(MandiPrice.modal_price), func.max(MandiPrice.modal_price),
                                func.percentile_cont(0.5).within_group(MandiPrice.modal_price))
                         .where(MandiPrice.commodity == c, MandiPrice.arrival_date == d)).one()
        prev = db.scalar(select(func.max(MandiPrice.arrival_date))
                         .where(MandiPrice.commodity == c, MandiPrice.arrival_date < d))
        prev_median = None
        if prev:
            prev_median = db.scalar(select(func.percentile_cont(0.5).within_group(MandiPrice.modal_price))
                                    .where(MandiPrice.commodity == c, MandiPrice.arrival_date == prev))
        out.append({"commodity": c, "date": d, "markets": row[0], "min_modal": row[1], "max_modal": row[2],
                    "median_modal": float(row[3]) if row[3] is not None else None, "previous_date": prev,
                    "previous_median_modal": float(prev_median) if prev_median is not None else None})
    return out


def markets(db: Session, commodity: str, state: Optional[str], on: Optional[date], limit: int) -> List[MandiPrice]:
    d = on or _latest_date(db, commodity)
    if d is None:
        return []
    q = select(MandiPrice).where(MandiPrice.commodity == commodity, MandiPrice.arrival_date == d)
    if state:
        q = q.where(MandiPrice.state == state)
    return list(db.scalars(q.order_by(MandiPrice.modal_price.desc()).limit(limit)))


def states(db: Session, commodity: str) -> List[Dict]:
    d = _latest_date(db, commodity)
    if d is None:
        return []
    rows = db.execute(select(MandiPrice.state, func.count(),
                             func.percentile_cont(0.5).within_group(MandiPrice.modal_price))
                      .where(MandiPrice.commodity == commodity, MandiPrice.arrival_date == d)
                      .group_by(MandiPrice.state).order_by(MandiPrice.state)).all()
    return [{"state": r[0], "markets": r[1], "median_modal": float(r[2])} for r in rows]


def trend(db: Session, commodity: str, state: Optional[str], days: int) -> List[Dict]:
    """Daily median / min / max modal price over stored records. History grows as the cache is refreshed daily."""
    since = date.today() - timedelta(days=days)
    q = (select(MandiPrice.arrival_date, func.count(), func.min(MandiPrice.modal_price),
                func.max(MandiPrice.modal_price), func.percentile_cont(0.5).within_group(MandiPrice.modal_price))
         .where(MandiPrice.commodity == commodity, MandiPrice.arrival_date >= since))
    if state:
        q = q.where(MandiPrice.state == state)
    rows = db.execute(q.group_by(MandiPrice.arrival_date).order_by(MandiPrice.arrival_date)).all()
    return [{"date": r[0], "markets": r[1], "min_modal": r[2], "max_modal": r[3], "median_modal": float(r[4])}
            for r in rows]
