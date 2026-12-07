from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.partners import Customer
from app.models.sales import SalesOrder
from app.models.purchase import PurchaseOrder
from app.models.manufacturing import ManufacturingOrder
from app.models.enums import SOStatus, POStatus, MOStatus

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


def _counts(db, model, statuses, extra_filter=None):
    out = {}
    for s in statuses:
        q = db.query(func.count(model.id)).filter(model.status == s.value)
        if extra_filter is not None:
            q = q.filter(extra_filter)
        out[s.value] = q.scalar()
    return out


@router.get("")
def dashboard(db: Session = Depends(get_db), user=Depends(get_current_user)):
    if user.role == "Customer":
        cust = db.query(Customer).filter(Customer.user_id == user.id).first()
        if cust:
            so = _counts(db, SalesOrder, list(SOStatus), SalesOrder.customer_id == cust.id)
        else:
            so = {s.value: 0 for s in SOStatus}
        pending_deliveries = (
            so.get("PENDING", 0) + so.get("CONFIRMED", 0) +
            so.get("BACKORDER", 0) + so.get("PENDING_PROCUREMENT", 0)
        )
        return {
            "sales": so,
            "purchase": {},
            "manufacturing": {},
            "kpis": {
                "total_sales_orders": sum(so.values()),
                "pending_deliveries": pending_deliveries,
                "manufacturing_orders": 0,
                "total_purchase_orders": 0,
                "partial_receipts": 0,
                "in_production": 0,
            },
        }

    so = _counts(db, SalesOrder, list(SOStatus))
    po = _counts(db, PurchaseOrder, list(POStatus))
    mo = _counts(db, ManufacturingOrder, list(MOStatus))
    pending_deliveries = (
        so.get("PENDING", 0) + so.get("CONFIRMED", 0) +
        so.get("BACKORDER", 0) + so.get("PENDING_PROCUREMENT", 0)
    )
    partial_receipts = po.get("Partially Received", 0)
    return {
        "sales": so, "purchase": po, "manufacturing": mo,
        "kpis": {
            "total_sales_orders": sum(so.values()),
            "pending_deliveries": pending_deliveries,
            "manufacturing_orders": sum(mo.values()),
            "total_purchase_orders": sum(po.values()),
            "partial_receipts": partial_receipts,
            "in_production": mo.get("In-Progress", 0) + mo.get("Confirmed", 0),
        },
    }
