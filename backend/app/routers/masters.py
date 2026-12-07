from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.permissions import require_permission
from app.core.security import get_current_user
from app.models.partners import Customer, Vendor
from app.models.sales import SalesOrder
from app.models.user import User
from app.models.bom import WorkCenter
from app.schemas import (
    CustomerCreate, CustomerUpdate, VendorCreate, VendorUpdate, WorkCenterIn,
)

router = APIRouter(prefix="/api", tags=["masters"])


def _customer_dict(c: Customer) -> dict:
    return {
        "id": c.id,
        "name": c.name,
        "email": getattr(c, "email", "") or "",
        "phone": getattr(c, "phone", "") or "",
        "address": c.address or "",
        "user_id": getattr(c, "user_id", None),
    }


def _vendor_dict(v: Vendor) -> dict:
    return {
        "id": v.id,
        "name": v.name,
        "email": getattr(v, "email", "") or "",
        "phone": getattr(v, "phone", "") or "",
        "address": v.address or "",
        "lead_time_days": v.lead_time_days,
    }


@router.get("/customers")
def customers(db: Session = Depends(get_db),
              user=Depends(require_permission("Sales", "view"))):
    q = db.query(Customer)
    if user.role == "Customer":
        q = q.filter(Customer.user_id == user.id)
    return [_customer_dict(c) for c in q.order_by(Customer.id).all()]


@router.post("/customers", status_code=201)
def add_customer(body: CustomerCreate, db: Session = Depends(get_db),
                 _=Depends(require_permission("Sales", "create"))):
    c = Customer(**body.model_dump())
    db.add(c); db.commit(); db.refresh(c)
    return _customer_dict(c)


@router.put("/customers/{cid}")
def update_customer(cid: int, body: CustomerUpdate, db: Session = Depends(get_db),
                    _=Depends(require_permission("Sales", "edit"))):
    c = db.get(Customer, cid)
    if not c:
        raise HTTPException(404, "Customer not found")
    for field, val in body.model_dump(exclude_unset=True).items():
        if val is not None:
            setattr(c, field, val)
    db.commit(); db.refresh(c)
    return _customer_dict(c)


@router.delete("/customers/{cid}", status_code=204)
def delete_customer(cid: int, db: Session = Depends(get_db),
                    _=Depends(require_permission("Sales", "delete"))):
    c = db.get(Customer, cid)
    if not c:
        raise HTTPException(404, "Customer not found")
    has_orders = db.query(SalesOrder).filter(SalesOrder.customer_id == cid).first()
    if has_orders:
        raise HTTPException(400, "Cannot delete customer with existing sales orders")
    db.delete(c); db.commit()


@router.get("/vendors")
def vendors(db: Session = Depends(get_db),
            _=Depends(require_permission("Purchase", "view"))):
    return [_vendor_dict(v) for v in db.query(Vendor).order_by(Vendor.id).all()]


@router.post("/vendors", status_code=201)
def add_vendor(body: VendorCreate, db: Session = Depends(get_db),
               _=Depends(require_permission("Purchase", "create"))):
    v = Vendor(**body.model_dump())
    db.add(v); db.commit(); db.refresh(v)
    return _vendor_dict(v)


@router.put("/vendors/{vid}")
def update_vendor(vid: int, body: VendorUpdate, db: Session = Depends(get_db),
                  _=Depends(require_permission("Purchase", "edit"))):
    v = db.get(Vendor, vid)
    if not v:
        raise HTTPException(404, "Vendor not found")
    for field, val in body.model_dump(exclude_unset=True).items():
        if val is not None:
            setattr(v, field, val)
    db.commit(); db.refresh(v)
    return _vendor_dict(v)


@router.get("/users")
def users(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if user.role == "Customer":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
    return [{"id": u.id, "name": u.name, "role": u.role, "position": u.position}
            for u in db.query(User).filter(User.status == "Active").all()]


@router.get("/work-centers")
def work_centers(db: Session = Depends(get_db),
                 _=Depends(require_permission("Manufacturing", "view"))):
    return [{
        "id": w.id,
        "name": w.name,
        "village_cluster": getattr(w, "village_cluster", "") or "",
        "active_artisans": getattr(w, "active_artisans", 1) or 1,
        "capacity_per_hour": w.capacity_per_hour,
    } for w in db.query(WorkCenter).all()]


@router.post("/work-centers", status_code=201)
def add_work_center(body: WorkCenterIn, db: Session = Depends(get_db),
                    _=Depends(require_permission("Manufacturing", "create"))):
    w = WorkCenter(**body.model_dump()); db.add(w); db.commit(); db.refresh(w)
    return {
        "id": w.id,
        "name": w.name,
        "village_cluster": w.village_cluster,
        "active_artisans": w.active_artisans,
        "capacity_per_hour": w.capacity_per_hour,
    }
