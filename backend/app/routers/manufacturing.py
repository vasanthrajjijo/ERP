from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.permissions import require_permission
from app.models.manufacturing import ManufacturingOrder, MoComponent, MoWorkOrder
from app.models.artisan import Artisan
from app.models.enums import MOStatus
from app.models.product import Product
from app.schemas import ManufacturingOrderIn, WorkOrderStatusIn
from app.serializers import mo_dict
from app.services import audit
from app.services import manufacturing as mo_svc

router = APIRouter(prefix="/api/manufacturing-orders", tags=["manufacturing"])


@router.get("")
def list_mos(db: Session = Depends(get_db), _=Depends(require_permission("Manufacturing", "view"))):
    return [mo_dict(db, m) for m in db.query(ManufacturingOrder).order_by(ManufacturingOrder.id.desc()).all()]


@router.get("/{mid}")
def get_mo(mid: int, db: Session = Depends(get_db), _=Depends(require_permission("Manufacturing", "view"))):
    m = db.get(ManufacturingOrder, mid)
    if not m: raise HTTPException(404, "Manufacturing Order not found")
    return mo_dict(db, m)


@router.post("")
def create_mo(body: ManufacturingOrderIn, db: Session = Depends(get_db),
              user=Depends(require_permission("Manufacturing", "create"))):
    product = db.get(Product, body.finished_product_id)
    if not product: raise HTTPException(400, "Finished product not found")
    mo = mo_svc.build_mo_from_bom(db, finished_product=product, bom_id=body.bom_id,
                                  quantity=body.quantity, assignee_id=body.assignee_id)
    # allow manual override of components / work orders when no BoM (spec)
    if body.components is not None:
        mo.components.clear()
        for c in body.components:
            mo.components.append(MoComponent(component_id=c.component_id,
                                             to_consume_qty=c.to_consume_qty,
                                             consumed_qty=c.consumed_qty))
    if body.work_orders is not None:
        mo.work_orders.clear()
        for w in body.work_orders:
            mo.work_orders.append(MoWorkOrder(operation=w.operation, work_center_id=w.work_center_id,
                                              expected_duration=w.expected_duration,
                                              real_duration=w.real_duration))
    db.add(mo); db.flush()
    audit.log(db, module="Manufacturing", record_type="Manufacturing Order",
              record_ref=mo.reference, action="Created", new=product.name, user=user)
    db.commit(); db.refresh(mo)
    return mo_dict(db, mo)


@router.put("/{mid}")
def update_mo(mid: int, body: ManufacturingOrderIn, db: Session = Depends(get_db),
              user=Depends(require_permission("Manufacturing", "edit"))):
    mo = db.get(ManufacturingOrder, mid)
    if not mo: raise HTTPException(404, "Manufacturing Order not found")
    if mo.status in ("Done", "Cancelled"):
        raise HTTPException(400, "Cannot edit a Done/Cancelled MO")
    mo.quantity = body.quantity
    mo.assignee_id = body.assignee_id
    if body.components is not None:
        mo.components.clear()
        for c in body.components:
            mo.components.append(MoComponent(component_id=c.component_id,
                                             to_consume_qty=c.to_consume_qty,
                                             consumed_qty=c.consumed_qty))
    if body.work_orders is not None:
        mo.work_orders.clear()
        for w in body.work_orders:
            mo.work_orders.append(MoWorkOrder(operation=w.operation, work_center_id=w.work_center_id,
                                              expected_duration=w.expected_duration,
                                              real_duration=w.real_duration))
    db.commit(); db.refresh(mo)
    return mo_dict(db, mo)


@router.post("/{mid}/confirm")
def confirm_mo(mid: int, db: Session = Depends(get_db),
               user=Depends(require_permission("Manufacturing", "approve"))):
    mo = db.get(ManufacturingOrder, mid)
    if not mo: raise HTTPException(404, "MO not found")
    mo_svc.confirm(db, mo, user=user); db.commit(); db.refresh(mo)
    return mo_dict(db, mo)


@router.post("/{mid}/start")
def start_mo(mid: int, db: Session = Depends(get_db),
             user=Depends(require_permission("Manufacturing", "approve"))):
    mo = db.get(ManufacturingOrder, mid)
    if not mo: raise HTTPException(404, "MO not found")
    mo_svc.start(db, mo, user=user); db.commit(); db.refresh(mo)
    return mo_dict(db, mo)


@router.post("/{mid}/produce")
def produce_mo(mid: int, db: Session = Depends(get_db),
               user=Depends(require_permission("Manufacturing", "approve"))):
    mo = db.get(ManufacturingOrder, mid)
    if not mo: raise HTTPException(404, "MO not found")
    mo_svc.produce(db, mo, user=user); db.commit(); db.refresh(mo)
    return mo_dict(db, mo)


@router.post("/{mid}/work-orders/{wo_id}/status")
def update_work_order_status(mid: int, wo_id: int, body: WorkOrderStatusIn,
                             db: Session = Depends(get_db),
                             user=Depends(require_permission("Manufacturing", "edit"))):
    if body.status not in ("Pending", "In-Progress", "Done"):
        raise HTTPException(400, "Invalid work order status. Choose Pending, In-Progress, or Done")
    mo = db.get(ManufacturingOrder, mid)
    if not mo:
        raise HTTPException(404, "MO not found")
    if mo.status in (MOStatus.done.value, MOStatus.cancelled.value):
        raise HTTPException(400, f"Cannot update stages of MO in status {mo.status}")
    wo = db.get(MoWorkOrder, wo_id)
    if not wo or wo.mo_id != mo.id:
        raise HTTPException(404, "Work order stage not found")

    if body.assigned_artisan_id is not None:
        if body.assigned_artisan_id and not db.get(Artisan, body.assigned_artisan_id):
            raise HTTPException(404, "Assigned artisan not found")
        wo.assigned_artisan_id = body.assigned_artisan_id or None
    if body.real_duration is not None:
        wo.real_duration = max(0, body.real_duration)

    old_wo = wo.status
    wo.status = body.status
    if body.status == "Done" and not wo.real_duration:
        wo.real_duration = wo.expected_duration
    if body.status in ("In-Progress", "Done") and mo.status in (MOStatus.draft.value, MOStatus.confirmed.value):
        mo.status = MOStatus.in_progress.value

    audit.log(db, module="Manufacturing", record_type="Work Order Stage",
              record_ref=mo.reference, action="Updated", field=wo.operation,
              old=old_wo, new=wo.status, user=user)
    db.commit(); db.refresh(mo)
    return mo_dict(db, mo)


@router.post("/{mid}/cancel")
def cancel_mo(mid: int, db: Session = Depends(get_db),
              user=Depends(require_permission("Manufacturing", "approve"))):
    mo = db.get(ManufacturingOrder, mid)
    if not mo: raise HTTPException(404, "MO not found")
    mo_svc.cancel(db, mo, user=user); db.commit(); db.refresh(mo)
    return mo_dict(db, mo)
