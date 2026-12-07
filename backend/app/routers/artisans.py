from datetime import date, datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.permissions import require_permission
from app.models.artisan import Artisan, ArtisanAttendance, ArtisanWorkLog, ArtisanPayout
from app.models.manufacturing import ManufacturingOrder, MoWorkOrder
from app.schemas import (
    ArtisanIn, ArtisanUpdate, AttendanceBulkIn, WorkLogIn, PayoutCalculateIn, PayoutPayIn,
)
from app.services import sequence, audit

router = APIRouter(prefix="/api/artisans", tags=["artisans"])

VALID_WAGE_MODELS = {"Daily", "Piece-Rate", "Hybrid"}
VALID_ATTENDANCE_STATUSES = {"Present", "Half-Day", "Absent"}
VALID_PAY_METHODS = {"UPI", "Bank Transfer", "Cash"}


def _artisan_dict(a: Artisan) -> dict:
    return {
        "id": a.id,
        "code": a.code,
        "name": a.name,
        "phone": a.phone or "",
        "village_cluster": a.village_cluster or "",
        "work_center_id": a.work_center_id,
        "work_center": a.work_center.name if a.work_center else None,
        "primary_skill": a.primary_skill,
        "wage_model": a.wage_model,
        "daily_rate": round(a.daily_rate or 0, 2),
        "piece_rate_default": round(a.piece_rate_default or 0, 2),
        "upi_id": a.upi_id or "",
        "status": a.status,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    }


def _work_log_dict(w: ArtisanWorkLog) -> dict:
    return {
        "id": w.id,
        "artisan_id": w.artisan_id,
        "artisan": w.artisan.name if w.artisan else None,
        "artisan_code": w.artisan.code if w.artisan else None,
        "village_cluster": w.artisan.village_cluster if w.artisan else "",
        "mo_id": w.mo_id,
        "mo_reference": w.mo.reference if w.mo else None,
        "product": w.mo.finished_product.name if (w.mo and w.mo.finished_product) else None,
        "work_order_id": w.work_order_id,
        "operation": w.work_order.operation if w.work_order else None,
        "work_date": w.work_date.isoformat() if w.work_date else None,
        "units_completed": round(w.units_completed or 0, 2),
        "defective_units": round(w.defective_units or 0, 2),
        "piece_rate_applied": round(w.piece_rate_applied or 0, 2),
        "gross_piece_earnings": round((w.units_completed or 0) * (w.piece_rate_applied or 0), 2),
        "notes": w.notes or "",
        "created_at": w.created_at.isoformat() if w.created_at else None,
    }


def _payout_dict(p: ArtisanPayout) -> dict:
    return {
        "id": p.id,
        "reference": p.reference,
        "artisan_id": p.artisan_id,
        "artisan": p.artisan.name if p.artisan else None,
        "artisan_code": p.artisan.code if p.artisan else None,
        "village_cluster": p.artisan.village_cluster if p.artisan else "",
        "upi_id": p.artisan.upi_id if p.artisan else "",
        "phone": p.artisan.phone if p.artisan else "",
        "period_start": p.period_start.isoformat() if p.period_start else None,
        "period_end": p.period_end.isoformat() if p.period_end else None,
        "days_worked": round(p.days_worked or 0, 2),
        "units_produced": round(p.units_produced or 0, 2),
        "defective_units": round(p.defective_units or 0, 2),
        "base_wage": round(p.base_wage or 0, 2),
        "piece_earnings": round(p.piece_earnings or 0, 2),
        "defect_deduction": round(p.defect_deduction or 0, 2),
        "net_payable": round(p.net_payable or 0, 2),
        "status": p.status,
        "payment_method": p.payment_method,
        "paid_at": p.paid_at.isoformat() if p.paid_at else None,
        "created_at": p.created_at.isoformat() if p.created_at else None,
    }


# ── Attendance ─────────────────────────────────────────────────────────────
@router.get("/attendance")
def get_attendance(
    att_date: date | None = None,
    date_param: date | None = None,
    db: Session = Depends(get_db),
    _=Depends(require_permission("Manufacturing", "view")),
):
    target_date = att_date or date_param or datetime.now(timezone.utc).date()
    artisans = db.query(Artisan).filter(Artisan.status == "Active").order_by(Artisan.id).all()
    existing = {
        a.artisan_id: a
        for a in db.query(ArtisanAttendance).filter(ArtisanAttendance.date == target_date).all()
    }
    rows = []
    for art in artisans:
        rec = existing.get(art.id)
        rows.append({
            "artisan_id": art.id,
            "code": art.code,
            "name": art.name,
            "village_cluster": art.village_cluster,
            "primary_skill": art.primary_skill,
            "date": target_date.isoformat(),
            "status": rec.status if rec else "Present",
            "shift": rec.shift if rec else "Full Day",
            "notes": rec.notes if rec else "",
            "recorded": rec is not None,
            "check_in_at": rec.check_in_at.isoformat() if (rec and rec.check_in_at) else None,
        })
    return {"date": target_date.isoformat(), "records": rows}


@router.post("/attendance/bulk")
def save_attendance_bulk(
    body: AttendanceBulkIn,
    db: Session = Depends(get_db),
    user=Depends(require_permission("Manufacturing", "create")),
):
    now = datetime.now(timezone.utc)
    saved = 0
    for item in body.records:
        if item.status not in VALID_ATTENDANCE_STATUSES:
            raise HTTPException(400, f"Invalid attendance status: {item.status}")
        art = db.get(Artisan, item.artisan_id)
        if not art:
            raise HTTPException(404, f"Artisan {item.artisan_id} not found")
        rec = (
            db.query(ArtisanAttendance)
            .filter(ArtisanAttendance.artisan_id == item.artisan_id, ArtisanAttendance.date == body.date)
            .first()
        )
        if rec:
            rec.status = item.status
            rec.shift = item.shift
            rec.notes = item.notes
            if item.status != "Absent" and not rec.check_in_at:
                rec.check_in_at = now
        else:
            rec = ArtisanAttendance(
                artisan_id=item.artisan_id,
                date=body.date,
                shift=item.shift,
                status=item.status,
                check_in_at=now if item.status != "Absent" else None,
                notes=item.notes,
            )
            db.add(rec)
        saved += 1

    audit.log(db, module="Manufacturing", record_type="Artisan Attendance",
              record_ref=body.date.isoformat(), action="Updated",
              new=f"Saved attendance for {saved} artisans", user=user)
    db.commit()
    return {"date": body.date.isoformat(), "saved": saved}


# ── Work Logs ──────────────────────────────────────────────────────────────
@router.get("/work-logs")
def list_work_logs(
    artisan_id: int | None = None,
    mo_id: int | None = None,
    db: Session = Depends(get_db),
    _=Depends(require_permission("Manufacturing", "view")),
):
    q = db.query(ArtisanWorkLog).order_by(ArtisanWorkLog.work_date.desc(), ArtisanWorkLog.id.desc())
    if artisan_id:
        q = q.filter(ArtisanWorkLog.artisan_id == artisan_id)
    if mo_id:
        q = q.filter(ArtisanWorkLog.mo_id == mo_id)
    return [_work_log_dict(w) for w in q.all()]


@router.post("/work-logs", status_code=201)
def create_work_log(
    body: WorkLogIn,
    db: Session = Depends(get_db),
    user=Depends(require_permission("Manufacturing", "create")),
):
    art = db.get(Artisan, body.artisan_id)
    if not art:
        raise HTTPException(404, "Artisan not found")
    mo = db.get(ManufacturingOrder, body.mo_id)
    if not mo:
        raise HTTPException(404, "Manufacturing Order not found")
    if body.work_order_id:
        wo = db.get(MoWorkOrder, body.work_order_id)
        if not wo or wo.mo_id != mo.id:
            raise HTTPException(400, "Work Order does not belong to the selected MO")
    if body.units_completed <= 0:
        raise HTTPException(400, "units_completed must be greater than zero")

    rate = body.piece_rate_applied if body.piece_rate_applied is not None else art.piece_rate_default
    w = ArtisanWorkLog(
        artisan_id=art.id,
        mo_id=mo.id,
        work_order_id=body.work_order_id,
        work_date=body.work_date or datetime.now(timezone.utc).date(),
        units_completed=round(body.units_completed, 2),
        defective_units=round(max(0.0, body.defective_units), 2),
        piece_rate_applied=round(max(0.0, rate), 2),
        notes=body.notes,
    )
    db.add(w); db.flush()
    audit.log(db, module="Manufacturing", record_type="Artisan Work Log",
              record_ref=mo.reference, action="Created",
              new=f"{art.name}: {w.units_completed} units", user=user)
    db.commit(); db.refresh(w)
    return _work_log_dict(w)


# ── Wage Payouts ───────────────────────────────────────────────────────────
@router.get("/payouts")
def list_payouts(
    status: str | None = None,
    db: Session = Depends(get_db),
    _=Depends(require_permission("Manufacturing", "view")),
):
    q = db.query(ArtisanPayout).order_by(ArtisanPayout.id.desc())
    if status:
        q = q.filter(ArtisanPayout.status == status)
    return [_payout_dict(p) for p in q.all()]


@router.post("/payouts/calculate", status_code=201)
def calculate_payouts(
    body: PayoutCalculateIn,
    db: Session = Depends(get_db),
    user=Depends(require_permission("Manufacturing", "approve")),
):
    if body.period_end < body.period_start:
        raise HTTPException(400, "period_end must be on or after period_start")

    q = db.query(Artisan).filter(Artisan.status == "Active")
    if body.artisan_id:
        q = q.filter(Artisan.id == body.artisan_id)
    artisans = q.order_by(Artisan.id).all()

    created_payouts = []
    for art in artisans:
        atts = (
            db.query(ArtisanAttendance)
            .filter(
                ArtisanAttendance.artisan_id == art.id,
                ArtisanAttendance.date >= body.period_start,
                ArtisanAttendance.date <= body.period_end,
            )
            .all()
        )
        days_worked = sum(
            1.0 if a.status == "Present" else (0.5 if a.status == "Half-Day" else 0.0)
            for a in atts
        )

        logs = (
            db.query(ArtisanWorkLog)
            .filter(
                ArtisanWorkLog.artisan_id == art.id,
                ArtisanWorkLog.work_date >= body.period_start,
                ArtisanWorkLog.work_date <= body.period_end,
            )
            .all()
        )
        units_produced = round(sum(l.units_completed or 0 for l in logs), 2)
        defective_units = round(sum(l.defective_units or 0 for l in logs), 2)

        base_wage = round(days_worked * (art.daily_rate or 0), 2) if art.wage_model in ("Daily", "Hybrid") else 0.0
        piece_earnings = (
            round(sum((l.units_completed or 0) * (l.piece_rate_applied or 0) for l in logs), 2)
            if art.wage_model in ("Piece-Rate", "Hybrid")
            else 0.0
        )
        # Deduct 50% of the piece rate per defective unit (fallback 50% of default piece rate)
        defect_deduction = round(
            sum((l.defective_units or 0) * ((l.piece_rate_applied or art.piece_rate_default or 0) * 0.5) for l in logs),
            2,
        )
        gross = base_wage + piece_earnings
        if gross <= 0 and days_worked == 0 and units_produced == 0:
            continue
        defect_deduction = min(defect_deduction, gross)
        net_payable = round(max(0.0, gross - defect_deduction), 2)

        # Update existing Draft/Approved payout for same artisan+period or create new
        existing = (
            db.query(ArtisanPayout)
            .filter(
                ArtisanPayout.artisan_id == art.id,
                ArtisanPayout.period_start == body.period_start,
                ArtisanPayout.period_end == body.period_end,
                ArtisanPayout.status != "Paid",
            )
            .first()
        )
        if existing:
            existing.days_worked = days_worked
            existing.units_produced = units_produced
            existing.defective_units = defective_units
            existing.base_wage = base_wage
            existing.piece_earnings = piece_earnings
            existing.defect_deduction = defect_deduction
            existing.net_payable = net_payable
            payout = existing
        else:
            payout = ArtisanPayout(
                reference=sequence.next_ref(db, ArtisanPayout, "PAY"),
                artisan_id=art.id,
                period_start=body.period_start,
                period_end=body.period_end,
                days_worked=days_worked,
                units_produced=units_produced,
                defective_units=defective_units,
                base_wage=base_wage,
                piece_earnings=piece_earnings,
                defect_deduction=defect_deduction,
                net_payable=net_payable,
                status="Approved",
                payment_method="UPI",
            )
            db.add(payout)
            db.flush()
        created_payouts.append(payout)

    audit.log(db, module="Manufacturing", record_type="Artisan Payroll",
              record_ref=f"{body.period_start}..{body.period_end}", action="Created",
              new=f"Calculated {len(created_payouts)} artisan payouts", user=user)
    db.commit()
    return [_payout_dict(p) for p in created_payouts]


@router.post("/payouts/{pid}/pay")
def pay_payout(
    pid: int,
    body: PayoutPayIn,
    db: Session = Depends(get_db),
    user=Depends(require_permission("Manufacturing", "approve")),
):
    if body.payment_method not in VALID_PAY_METHODS:
        raise HTTPException(400, f"Invalid payment method. Choose from: {', '.join(sorted(VALID_PAY_METHODS))}")
    p = db.get(ArtisanPayout, pid)
    if not p:
        raise HTTPException(404, "Payout not found")
    if p.status == "Paid":
        raise HTTPException(400, "Payout is already paid")
    old = p.status
    p.status = "Paid"
    p.payment_method = body.payment_method
    p.paid_at = datetime.now(timezone.utc)
    audit.log(db, module="Manufacturing", record_type="Artisan Payout",
              record_ref=p.reference, action="Updated", field="status",
              old=old, new=f"Paid via {p.payment_method} (₹{p.net_payable})", user=user)
    db.commit(); db.refresh(p)
    return _payout_dict(p)


# ── Artisan CRUD ───────────────────────────────────────────────────────────
@router.get("")
def list_artisans(
    village_cluster: str | None = None,
    status: str | None = None,
    db: Session = Depends(get_db),
    _=Depends(require_permission("Manufacturing", "view")),
):
    q = db.query(Artisan).order_by(Artisan.id)
    if village_cluster:
        q = q.filter(Artisan.village_cluster == village_cluster)
    if status:
        q = q.filter(Artisan.status == status)
    return [_artisan_dict(a) for a in q.all()]


@router.post("", status_code=201)
def create_artisan(
    body: ArtisanIn,
    db: Session = Depends(get_db),
    user=Depends(require_permission("Manufacturing", "create")),
):
    if body.wage_model not in VALID_WAGE_MODELS:
        raise HTTPException(400, f"Invalid wage_model. Choose from: {', '.join(sorted(VALID_WAGE_MODELS))}")
    a = Artisan(code=sequence.next_ref(db, Artisan, "ART"), **body.model_dump())
    db.add(a); db.flush()
    audit.log(db, module="Manufacturing", record_type="Artisan", record_ref=a.code,
              action="Created", new=f"{a.name} ({a.village_cluster})", user=user)
    db.commit(); db.refresh(a)
    return _artisan_dict(a)


@router.put("/{aid}")
def update_artisan(
    aid: int,
    body: ArtisanUpdate,
    db: Session = Depends(get_db),
    user=Depends(require_permission("Manufacturing", "edit")),
):
    a = db.get(Artisan, aid)
    if not a:
        raise HTTPException(404, "Artisan not found")
    data = body.model_dump(exclude_unset=True)
    if "wage_model" in data and data["wage_model"] not in VALID_WAGE_MODELS:
        raise HTTPException(400, f"Invalid wage_model. Choose from: {', '.join(sorted(VALID_WAGE_MODELS))}")
    for field, val in data.items():
        if val is not None:
            setattr(a, field, val)
    audit.log(db, module="Manufacturing", record_type="Artisan", record_ref=a.code,
              action="Updated", new=a.name, user=user)
    db.commit(); db.refresh(a)
    return _artisan_dict(a)


@router.delete("/{aid}")
def delete_artisan(
    aid: int,
    db: Session = Depends(get_db),
    user=Depends(require_permission("Manufacturing", "delete")),
):
    a = db.get(Artisan, aid)
    if not a:
        raise HTTPException(404, "Artisan not found")
    has_refs = (
        db.query(ArtisanAttendance).filter(ArtisanAttendance.artisan_id == aid).first()
        or db.query(ArtisanWorkLog).filter(ArtisanWorkLog.artisan_id == aid).first()
        or db.query(ArtisanPayout).filter(ArtisanPayout.artisan_id == aid).first()
    )
    if has_refs:
        a.status = "Inactive"
        db.commit()
        return {"detail": "Artisan marked Inactive due to existing attendance/work/payout history", "soft_deleted": True}
    db.delete(a); db.commit()
    return {"detail": "Artisan deleted", "soft_deleted": False}
