"""AI Inventory Forecasting (EWMA + Vendor Lead-Time Safety Buffer, pure-Python).

Computes exponentially weighted daily consumption velocity from StockLedger outflows
and factors in preferred vendor lead_time_days to forecast runout & reorder quantities.
"""
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from sqlalchemy.orm import Session
from app.models.partners import Vendor
from app.models.product import Product
from app.models.stock import StockLedger
from app.services import inventory

LOOKBACK_DAYS = 30
SERVICE_DAYS = 14
EWMA_ALPHA = 0.25


def _ewma_daily_outflow(db: Session, product_id: int) -> float:
    today = datetime.now(timezone.utc).date()
    since = datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)
    rows = (
        db.query(StockLedger)
        .filter(
            StockLedger.product_id == product_id,
            StockLedger.qty_delta < 0,
            StockLedger.created_at >= since,
        )
        .all()
    )
    if not rows:
        return 0.0

    daily = defaultdict(float)
    for r in rows:
        d = r.created_at.date() if r.created_at else today
        daily[d] += -r.qty_delta

    # Chronological EWMA over active lookback days
    ewma = 0.0
    total = 0.0
    for offset in range(LOOKBACK_DAYS, -1, -1):
        day = today - timedelta(days=offset)
        val = daily.get(day, 0.0)
        total += val
        ewma = EWMA_ALPHA * val + (1.0 - EWMA_ALPHA) * ewma

    simple_avg = total / LOOKBACK_DAYS
    # Blend simple average & EWMA so sporadic historical bursts and recent velocity both register
    blended = max(ewma, simple_avg * 0.85)
    return round(blended, 4)


def forecast_product(db: Session, product: Product) -> dict:
    velocity = _ewma_daily_outflow(db, product.id)
    snap = inventory.stock_snapshot(db, product)
    free = snap["free_to_use_qty"]
    v = db.get(Vendor, product.vendor_id) if product.vendor_id else None
    lead_days = v.lead_time_days if v else 5

    if velocity <= 0:
        runout_days = None
        runout_date = None
    else:
        runout_days = round(free / velocity, 1) if free > 0 else 0.0
        runout_date = (datetime.now(timezone.utc) + timedelta(days=runout_days)).date().isoformat()

    cover_days = SERVICE_DAYS + lead_days
    reorder_qty = round(max(velocity * cover_days - free, 0.0), 2)

    if runout_days is None:
        severity = "info"
    elif runout_days <= max(3, lead_days):
        severity = "critical"
    elif runout_days <= max(7, lead_days + 4):
        severity = "warning"
    else:
        severity = "info"

    return {
        "product_id": product.id,
        "product": product.name,
        "daily_velocity": velocity,
        "lead_time_days": lead_days,
        **snap,
        "runout_days": runout_days,
        "runout_date": runout_date,
        "recommended_reorder_qty": reorder_qty,
        "severity": severity,
    }


def forecast_all(db: Session) -> list[dict]:
    out = [forecast_product(db, p) for p in db.query(Product).all()]
    out.sort(key=lambda x: (x["runout_days"] is None, x["runout_days"] if x["runout_days"] is not None else 9e9))
    return out
