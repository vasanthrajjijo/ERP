from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.permissions import require_permission
from app.models.product import Product
from app.schemas import ProductIn, StockAdjustIn
from app.serializers import product_dict
from app.services import sequence, audit, inventory

router = APIRouter(prefix="/api/products", tags=["products"])


@router.get("")
def list_products(db: Session = Depends(get_db), _=Depends(require_permission("Product", "view"))):
    return [product_dict(db, p) for p in db.query(Product).order_by(Product.id).all()]


@router.get("/{pid}")
def get_product(pid: int, db: Session = Depends(get_db), _=Depends(require_permission("Product", "view"))):
    p = db.get(Product, pid)
    if not p: raise HTTPException(404, "Product not found")
    return product_dict(db, p)


@router.post("")
def create_product(body: ProductIn, db: Session = Depends(get_db),
                   user=Depends(require_permission("Product", "create"))):
    if body.procure_on_demand:
        if body.procurement_type not in ("Purchase", "Manufacturing"):
            raise HTTPException(400, "Procurement Type required when Procure on Demand is on")
        if body.procurement_type == "Purchase" and not body.vendor_id:
            raise HTTPException(400, "Vendor required for Purchase procurement")
        if body.procurement_type == "Manufacturing" and not body.bom_id:
            raise HTTPException(400, "BoM required for Manufacturing procurement")
    data = body.model_dump()
    opening_qty = round(data.pop("on_hand_qty", 0) or 0, 4)
    p = Product(reference=sequence.next_ref(db, Product, "PROD"), on_hand_qty=0.0, **data)
    db.add(p); db.flush()
    if opening_qty > 0:
        inventory.record_move(db, p, opening_qty, "opening", p.reference, "Opening stock")
    audit.log(db, module="Product", record_type="Product", record_ref=p.reference,
              action="Created", new=p.name, user=user)
    db.commit(); db.refresh(p)
    return product_dict(db, p)


@router.put("/{pid}")
def update_product(pid: int, body: ProductIn, db: Session = Depends(get_db),
                   user=Depends(require_permission("Product", "edit"))):
    p = db.get(Product, pid)
    if not p: raise HTTPException(404, "Product not found")
    tracked = ["name", "sales_price", "cost_price", "procure_on_demand",
               "procurement_type", "vendor_id", "bom_id"]
    data = body.model_dump()
    for f in tracked:
        old = getattr(p, f)
        new = data[f]
        if old != new:
            audit.log(db, module="Product", record_type="Product", record_ref=p.reference,
                      action="Updated", field=f, old=old, new=new, user=user)
            setattr(p, f, new)
    p.unit = data["unit"]
    if data.get("photo") is not None:
        p.photo = data["photo"]
    db.commit(); db.refresh(p)
    return product_dict(db, p)


@router.post("/{pid}/adjust")
def adjust_stock(pid: int, body: StockAdjustIn, db: Session = Depends(get_db),
                 user=Depends(require_permission("Inventory", "edit"))):
    p = db.get(Product, pid)
    if not p:
        raise HTTPException(404, "Product not found")
    old_qty = round(p.on_hand_qty or 0, 4)
    delta = round(body.new_qty - old_qty, 4)
    if delta != 0:
        inventory.record_move(
            db, p, delta, "Adjustment", p.reference,
            body.reason or "Manual stock adjustment",
        )
        audit.log(
            db, module="Inventory", record_type="Product", record_ref=p.reference,
            action="Updated", field="on_hand_qty", old=old_qty, new=body.new_qty, user=user,
        )
        db.commit(); db.refresh(p)
    return product_dict(db, p)


@router.get("/{pid}/ledger")
def product_ledger(pid: int, db: Session = Depends(get_db),
                   _=Depends(require_permission("Product", "view"))):
    from app.models.stock import StockLedger
    rows = (db.query(StockLedger).filter(StockLedger.product_id == pid)
            .order_by(StockLedger.id.desc()).all())
    return [{"id": r.id, "qty_delta": r.qty_delta, "balance_after": r.balance_after,
             "source_type": r.source_type, "source_ref": r.source_ref, "note": r.note,
             "created_at": r.created_at.isoformat()} for r in rows]
