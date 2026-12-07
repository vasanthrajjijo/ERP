from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.permissions import require_permission
from app.models.manufacturing import ManufacturingOrder
from app.models.quality import QualityInspection
from app.schemas import QualityInspectionIn, QualityInspectionUpdate
from app.services import sequence, audit

router = APIRouter(prefix="/api/quality", tags=["quality"])

VALID_QC_STATUSES = {"Pending", "Passed", "Failed"}


def _qc_dict(q: QualityInspection) -> dict:
    return {
        "id": q.id,
        "reference": q.reference,
        "mo_id": q.mo_id,
        "mo_reference": q.mo.reference if q.mo else None,
        "product_id": q.product_id,
        "product": q.product.name if q.product else None,
        "inspector_id": q.inspector_id,
        "inspector": q.inspector.name if q.inspector else None,
        "status": q.status,
        "inspected_qty": q.inspected_qty,
        "defects_found": q.defects_found,
        "notes": q.notes or "",
        "created_at": q.created_at.isoformat() if q.created_at else None,
    }


@router.get("")
def list_inspections(db: Session = Depends(get_db),
                     _=Depends(require_permission("Manufacturing", "view"))):
    rows = db.query(QualityInspection).order_by(QualityInspection.id.desc()).all()
    return [_qc_dict(r) for r in rows]


@router.post("", status_code=201)
def create_inspection(body: QualityInspectionIn, db: Session = Depends(get_db),
                      user=Depends(require_permission("Manufacturing", "create"))):
    if body.status not in VALID_QC_STATUSES:
        raise HTTPException(400, f"Invalid status. Choose from: {', '.join(sorted(VALID_QC_STATUSES))}")
    mo = db.get(ManufacturingOrder, body.mo_id)
    if not mo:
        raise HTTPException(404, "Manufacturing Order not found")
    qty = body.inspected_qty if body.inspected_qty > 0 else mo.quantity
    qc = QualityInspection(
        reference=sequence.next_ref(db, QualityInspection, "QC"),
        mo_id=mo.id,
        product_id=mo.finished_product_id,
        inspector_id=user.id,
        status=body.status,
        inspected_qty=qty,
        defects_found=max(0, body.defects_found),
        notes=body.notes,
    )
    db.add(qc); db.flush()
    audit.log(db, module="Manufacturing", record_type="Quality Inspection",
              record_ref=qc.reference, action="Created",
              new=f"{mo.reference}: {qc.status}", user=user)
    db.commit(); db.refresh(qc)
    return _qc_dict(qc)


@router.put("/{qid}")
def update_inspection(qid: int, body: QualityInspectionUpdate, db: Session = Depends(get_db),
                      user=Depends(require_permission("Manufacturing", "edit"))):
    qc = db.get(QualityInspection, qid)
    if not qc:
        raise HTTPException(404, "Quality Inspection not found")
    if body.status is not None:
        if body.status not in VALID_QC_STATUSES:
            raise HTTPException(400, f"Invalid status. Choose from: {', '.join(sorted(VALID_QC_STATUSES))}")
        old_s = qc.status
        qc.status = body.status
        if old_s != body.status:
            audit.log(db, module="Manufacturing", record_type="Quality Inspection",
                      record_ref=qc.reference, action="Updated", field="status",
                      old=old_s, new=body.status, user=user)
    if body.inspected_qty is not None:
        qc.inspected_qty = max(0.0, body.inspected_qty)
    if body.defects_found is not None:
        qc.defects_found = max(0, body.defects_found)
    if body.notes is not None:
        qc.notes = body.notes
    db.commit(); db.refresh(qc)
    return _qc_dict(qc)


@router.delete("/{qid}", status_code=204)
def delete_inspection(qid: int, db: Session = Depends(get_db),
                      user=Depends(require_permission("Manufacturing", "delete"))):
    qc = db.get(QualityInspection, qid)
    if not qc:
        raise HTTPException(404, "Quality Inspection not found")
    audit.log(db, module="Manufacturing", record_type="Quality Inspection",
              record_ref=qc.reference, action="Deleted", old=qc.status, user=user)
    db.delete(qc); db.commit()
