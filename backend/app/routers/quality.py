from collections import defaultdict
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.permissions import require_permission
from app.models.artisan import Artisan
from app.models.manufacturing import ManufacturingOrder
from app.models.quality import QualityInspection
from app.schemas import QualityInspectionIn, QualityInspectionUpdate
from app.serializers import mo_dict
from app.services import sequence, audit, manufacturing as mo_svc

router = APIRouter(prefix="/api/quality", tags=["quality"])

VALID_QC_STATUSES = {"Pending", "Passed", "Failed"}
VALID_DEFECT_CATEGORIES = {
    "None",
    "Dye / Color Bleed",
    "Weave / Surface Flaw",
    "Structural Crack",
    "Dimension Variance",
    "Packaging Defect",
}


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
        "artisan_id": q.artisan_id,
        "artisan": q.artisan.name if q.artisan else None,
        "village_cluster": q.artisan.village_cluster if q.artisan else "",
        "batch_code": q.batch_code or "",
        "status": q.status,
        "defect_category": q.defect_category or "None",
        "rework_required": bool(q.rework_required),
        "rework_mo_id": q.rework_mo_id,
        "rework_mo_ref": q.rework_mo.reference if q.rework_mo else None,
        "inspected_qty": q.inspected_qty,
        "defects_found": q.defects_found,
        "notes": q.notes or "",
        "created_at": q.created_at.isoformat() if q.created_at else None,
    }


@router.get("/metrics")
def quality_metrics(db: Session = Depends(get_db),
                    _=Depends(require_permission("Manufacturing", "view"))):
    rows = db.query(QualityInspection).all()
    total = len(rows)
    passed = sum(1 for r in rows if r.status == "Passed")
    failed = sum(1 for r in rows if r.status == "Failed")
    pending = sum(1 for r in rows if r.status == "Pending")
    completed = passed + failed
    pass_rate = round((passed / completed) * 100, 1) if completed else 100.0
    total_defects = sum(r.defects_found or 0 for r in rows)

    by_cat: dict[str, dict] = {}
    by_cluster: dict[str, dict] = {}
    by_artisan: dict[int, dict] = {}

    for r in rows:
        cat = r.defect_category or "None"
        if cat != "None" or r.status == "Failed":
            c_entry = by_cat.setdefault(cat, {"category": cat, "count": 0, "defects": 0})
            c_entry["count"] += 1
            c_entry["defects"] += r.defects_found or 0

        cluster = (r.artisan.village_cluster if r.artisan and r.artisan.village_cluster else "Unassigned Cluster")
        cl = by_cluster.setdefault(cluster, {
            "cluster": cluster, "inspections": 0, "passed": 0, "failed": 0, "defects": 0,
        })
        cl["inspections"] += 1
        if r.status == "Passed":
            cl["passed"] += 1
        elif r.status == "Failed":
            cl["failed"] += 1
        cl["defects"] += r.defects_found or 0

        if r.artisan:
            ae = by_artisan.setdefault(r.artisan.id, {
                "artisan_id": r.artisan.id,
                "artisan": r.artisan.name,
                "cluster": r.artisan.village_cluster or "",
                "inspections": 0,
                "failed": 0,
                "defects": 0,
            })
            ae["inspections"] += 1
            if r.status == "Failed":
                ae["failed"] += 1
            ae["defects"] += r.defects_found or 0

    cluster_list = []
    for cl in by_cluster.values():
        done = cl["passed"] + cl["failed"]
        cl["pass_rate_pct"] = round((cl["passed"] / done) * 100, 1) if done else 100.0
        cluster_list.append(cl)

    return {
        "total_inspections": total,
        "passed": passed,
        "failed": failed,
        "pending": pending,
        "pass_rate_pct": pass_rate,
        "total_defects": total_defects,
        "by_defect_category": sorted(by_cat.values(), key=lambda x: -x["defects"]),
        "by_cluster": sorted(cluster_list, key=lambda x: x["pass_rate_pct"]),
        "by_artisan": sorted(by_artisan.values(), key=lambda x: -x["defects"]),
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
    if body.defect_category not in VALID_DEFECT_CATEGORIES:
        raise HTTPException(400, f"Invalid defect_category. Choose from: {', '.join(sorted(VALID_DEFECT_CATEGORIES))}")
    mo = db.get(ManufacturingOrder, body.mo_id)
    if not mo:
        raise HTTPException(404, "Manufacturing Order not found")
    if body.artisan_id and not db.get(Artisan, body.artisan_id):
        raise HTTPException(404, "Artisan not found")

    qty = body.inspected_qty if body.inspected_qty > 0 else mo.quantity
    batch = body.batch_code or f"BATCH-{mo.reference}"
    qc = QualityInspection(
        reference=sequence.next_ref(db, QualityInspection, "QC"),
        mo_id=mo.id,
        product_id=mo.finished_product_id,
        inspector_id=user.id,
        artisan_id=body.artisan_id,
        batch_code=batch,
        status=body.status,
        defect_category=body.defect_category,
        rework_required=bool(body.rework_required or body.status == "Failed"),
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
    if body.defect_category is not None:
        if body.defect_category not in VALID_DEFECT_CATEGORIES:
            raise HTTPException(400, f"Invalid defect_category")
        qc.defect_category = body.defect_category
    if body.artisan_id is not None:
        qc.artisan_id = body.artisan_id or None
    if body.batch_code is not None:
        qc.batch_code = body.batch_code
    if body.rework_required is not None:
        qc.rework_required = body.rework_required
    if body.inspected_qty is not None:
        qc.inspected_qty = max(0.0, body.inspected_qty)
    if body.defects_found is not None:
        qc.defects_found = max(0, body.defects_found)
    if body.notes is not None:
        qc.notes = body.notes
    db.commit(); db.refresh(qc)
    return _qc_dict(qc)


@router.post("/{qid}/create-rework-mo", status_code=201)
def create_rework_mo(qid: int, db: Session = Depends(get_db),
                     user=Depends(require_permission("Manufacturing", "create"))):
    qc = db.get(QualityInspection, qid)
    if not qc:
        raise HTTPException(404, "Quality Inspection not found")
    if qc.rework_mo_id:
        existing = db.get(ManufacturingOrder, qc.rework_mo_id)
        if existing:
            return mo_dict(db, existing)
    orig_mo = qc.mo
    if not orig_mo or not orig_mo.finished_product:
        raise HTTPException(400, "Original Manufacturing Order or product missing")

    rework_qty = float(max(1, qc.defects_found or int(round(qc.inspected_qty or 1))))
    rework_mo = mo_svc.build_mo_from_bom(
        db,
        finished_product=orig_mo.finished_product,
        bom_id=orig_mo.bom_id,
        quantity=rework_qty,
        source=f"QC:{qc.reference}",
        assignee_id=orig_mo.assignee_id or user.id,
    )
    db.add(rework_mo)
    db.flush()
    qc.rework_required = True
    qc.rework_mo_id = rework_mo.id
    audit.log(db, module="Manufacturing", record_type="Manufacturing Order",
              record_ref=rework_mo.reference, action="Created", field="rework",
              new=f"Rework {rework_qty} x {orig_mo.finished_product.name} from {qc.reference}", user=user)
    db.commit(); db.refresh(rework_mo)
    return mo_dict(db, rework_mo)


@router.delete("/{qid}", status_code=204)
def delete_inspection(qid: int, db: Session = Depends(get_db),
                      user=Depends(require_permission("Manufacturing", "delete"))):
    qc = db.get(QualityInspection, qid)
    if not qc:
        raise HTTPException(404, "Quality Inspection not found")
    audit.log(db, module="Manufacturing", record_type="Quality Inspection",
              record_ref=qc.reference, action="Deleted", old=qc.status, user=user)
    db.delete(qc); db.commit()
