from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.permissions import require_permission
from app.core.security import get_current_user
from app.models.invoice import Invoice, Payment
from app.models.partners import Customer
from app.models.sales import SalesOrder
from app.models.purchase import PurchaseOrder
from app.models.enums import SOStatus, POStatus
from app.schemas import InvoiceFromOrderIn, InvoiceUpdateIn, PaymentIn
from app.services import sequence, audit

router = APIRouter(prefix="/api/invoices", tags=["invoices"])


def _sync_overdue(inv: Invoice) -> str:
    if inv.status in ("Issued", "Partially Paid") and inv.due_date:
        due = inv.due_date
        if due.tzinfo is None:
            due = due.replace(tzinfo=timezone.utc)
        if due < datetime.now(timezone.utc) and (inv.paid_amount or 0) < (inv.total_amount or 0):
            inv.status = "Overdue"
    return inv.status


def _invoice_dict(db: Session, inv: Invoice) -> dict:
    _sync_overdue(inv)
    lines = []
    source_ref = ""
    partner = ""
    partner_address = ""
    if inv.invoice_type == "Receivable" and inv.sales_order:
        so = inv.sales_order
        source_ref = so.reference
        partner = so.customer.name if so.customer else ""
        partner_address = so.customer_address or (so.customer.address if so.customer else "")
        lines = [{
            "product": l.product.name if l.product else "",
            "qty": l.delivered_qty or l.ordered_qty,
            "price": l.sales_price,
            "total": l.total,
        } for l in so.lines]
    elif inv.invoice_type == "Payable" and inv.purchase_order:
        po = inv.purchase_order
        source_ref = po.reference
        partner = po.vendor.name if po.vendor else ""
        partner_address = po.vendor_address or (po.vendor.address if po.vendor else "")
        lines = [{
            "product": l.product.name if l.product else "",
            "qty": l.received_qty or l.ordered_qty,
            "price": l.cost_price,
            "total": l.total,
        } for l in po.lines]

    balance = round(max(0.0, (inv.total_amount or 0) - (inv.paid_amount or 0)), 2)
    return {
        "id": inv.id,
        "reference": inv.reference,
        "invoice_type": inv.invoice_type,
        "sales_order_id": inv.sales_order_id,
        "purchase_order_id": inv.purchase_order_id,
        "source_ref": source_ref,
        "partner": partner,
        "partner_address": partner_address,
        "subtotal": round(inv.subtotal or 0, 2),
        "tax_rate": round(inv.tax_rate or 0, 2),
        "tax_amount": round(inv.tax_amount or 0, 2),
        "total_amount": round(inv.total_amount or 0, 2),
        "paid_amount": round(inv.paid_amount or 0, 2),
        "balance_due": balance,
        "due_date": inv.due_date.isoformat() if inv.due_date else None,
        "status": inv.status,
        "notes": inv.notes or "",
        "created_at": inv.created_at.isoformat() if inv.created_at else None,
        "lines": lines,
        "payments": [{
            "id": p.id,
            "amount": round(p.amount, 2),
            "method": p.method,
            "reference": p.reference,
            "paid_at": p.paid_at.isoformat() if p.paid_at else None,
            "recorded_by": p.recorded_by.name if p.recorded_by else None,
        } for p in sorted(inv.payments, key=lambda x: x.id, reverse=True)],
    }


@router.get("")
def list_invoices(invoice_type: str | None = None, db: Session = Depends(get_db),
                  user=Depends(get_current_user)):
    q = db.query(Invoice).order_by(Invoice.id.desc())
    if user.role == "Customer":
        cust = db.query(Customer).filter(Customer.user_id == user.id).first()
        if not cust:
            return []
        q = q.filter(Invoice.invoice_type == "Receivable", Invoice.customer_id == cust.id)
    else:
        if invoice_type in ("Receivable", "Payable"):
            q = q.filter(Invoice.invoice_type == invoice_type)
    rows = q.all()
    out = [_invoice_dict(db, inv) for inv in rows]
    db.commit()
    return out


@router.post("/from-order", status_code=201)
def create_from_order(body: InvoiceFromOrderIn, db: Session = Depends(get_db),
                      user=Depends(get_current_user)):
    if user.role == "Customer":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
    if bool(body.sales_order_id) == bool(body.purchase_order_id):
        raise HTTPException(400, "Specify exactly one of sales_order_id or purchase_order_id")

    due_dt = datetime.now(timezone.utc) + timedelta(days=max(0, body.due_days))
    tax_rate = max(0.0, body.tax_rate)

    if body.sales_order_id:
        require_permission("Sales", "create")(user=user, db=db)
        so = db.get(SalesOrder, body.sales_order_id)
        if not so:
            raise HTTPException(404, "Sales Order not found")
        if so.status in (SOStatus.pending.value, SOStatus.cancelled.value):
            raise HTTPException(400, f"Cannot invoice Sales Order in status {so.status}")
        existing = db.query(Invoice).filter(Invoice.sales_order_id == so.id).first()
        if existing:
            raise HTTPException(400, f"Invoice {existing.reference} already exists for {so.reference}")
        subtotal = round(so.total, 2)
        tax_amount = round(subtotal * tax_rate / 100.0, 2)
        total_amount = round(subtotal + tax_amount, 2)
        inv = Invoice(
            reference=sequence.next_ref(db, Invoice, "INV"),
            invoice_type="Receivable",
            sales_order_id=so.id,
            customer_id=so.customer_id,
            subtotal=subtotal,
            tax_rate=tax_rate,
            tax_amount=tax_amount,
            total_amount=total_amount,
            paid_amount=0.0,
            due_date=due_dt,
            status="Issued" if body.issue_immediately else "Draft",
            notes=body.notes,
        )
        mod = "Sales"
    else:
        require_permission("Purchase", "create")(user=user, db=db)
        po = db.get(PurchaseOrder, body.purchase_order_id)
        if not po:
            raise HTTPException(404, "Purchase Order not found")
        if po.status in (POStatus.draft.value, POStatus.cancelled.value):
            raise HTTPException(400, f"Cannot create vendor bill for Purchase Order in status {po.status}")
        existing = db.query(Invoice).filter(Invoice.purchase_order_id == po.id).first()
        if existing:
            raise HTTPException(400, f"Bill {existing.reference} already exists for {po.reference}")
        subtotal = round(po.total, 2)
        tax_amount = round(subtotal * tax_rate / 100.0, 2)
        total_amount = round(subtotal + tax_amount, 2)
        inv = Invoice(
            reference=sequence.next_ref(db, Invoice, "BILL"),
            invoice_type="Payable",
            purchase_order_id=po.id,
            vendor_id=po.vendor_id,
            subtotal=subtotal,
            tax_rate=tax_rate,
            tax_amount=tax_amount,
            total_amount=total_amount,
            paid_amount=0.0,
            due_date=due_dt,
            status="Issued" if body.issue_immediately else "Draft",
            notes=body.notes,
        )
        mod = "Purchase"

    db.add(inv); db.flush()
    audit.log(db, module=mod, record_type="Invoice", record_ref=inv.reference,
              action="Created", new=f"{inv.invoice_type} ₹{inv.total_amount}", user=user)
    db.commit(); db.refresh(inv)
    return _invoice_dict(db, inv)


@router.put("/{iid}")
def update_invoice(iid: int, body: InvoiceUpdateIn, db: Session = Depends(get_db),
                   user=Depends(get_current_user)):
    if user.role == "Customer":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
    inv = db.get(Invoice, iid)
    if not inv:
        raise HTTPException(404, "Invoice not found")
    mod = "Sales" if inv.invoice_type == "Receivable" else "Purchase"
    require_permission(mod, "edit")(user=user, db=db)

    if body.status is not None:
        if body.status not in ("Draft", "Issued"):
            raise HTTPException(400, "Status can only be transitioned to Draft or Issued here")
        if inv.paid_amount > 0:
            raise HTTPException(400, "Cannot change status after payments have been recorded")
        inv.status = body.status
    if body.tax_rate is not None:
        if inv.paid_amount > 0:
            raise HTTPException(400, "Cannot change tax rate after payments have been recorded")
        inv.tax_rate = max(0.0, body.tax_rate)
        inv.tax_amount = round(inv.subtotal * inv.tax_rate / 100.0, 2)
        inv.total_amount = round(inv.subtotal + inv.tax_amount, 2)
    if body.due_days is not None:
        inv.due_date = datetime.now(timezone.utc) + timedelta(days=max(0, body.due_days))
    if body.notes is not None:
        inv.notes = body.notes
    db.commit(); db.refresh(inv)
    return _invoice_dict(db, inv)


@router.post("/{iid}/payments", status_code=201)
def record_payment(iid: int, body: PaymentIn, db: Session = Depends(get_db),
                   user=Depends(get_current_user)):
    if user.role == "Customer":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
    inv = db.get(Invoice, iid)
    if not inv:
        raise HTTPException(404, "Invoice not found")
    mod = "Sales" if inv.invoice_type == "Receivable" else "Purchase"
    require_permission(mod, "approve")(user=user, db=db)

    if inv.status == "Draft":
        inv.status = "Issued"
    if inv.status == "Paid":
        raise HTTPException(400, "Invoice is already fully paid")

    new_paid = round((inv.paid_amount or 0) + body.amount, 2)
    if new_paid > round(inv.total_amount, 2) + 0.01:
        remaining = round(max(0.0, inv.total_amount - (inv.paid_amount or 0)), 2)
        raise HTTPException(400, f"Payment exceeds remaining balance ({remaining})")

    pay = Payment(
        invoice_id=inv.id,
        amount=round(body.amount, 2),
        method=body.method,
        reference=body.reference,
        recorded_by_id=user.id,
    )
    db.add(pay)
    inv.paid_amount = min(new_paid, round(inv.total_amount, 2))
    old_status = inv.status
    inv.status = "Paid" if inv.paid_amount >= round(inv.total_amount, 2) - 0.01 else "Partially Paid"
    audit.log(db, module=mod, record_type="Invoice", record_ref=inv.reference,
              action="Updated", field="status", old=old_status,
              new=f"{inv.status} (paid ₹{inv.paid_amount})", user=user)
    db.commit(); db.refresh(inv)
    return _invoice_dict(db, inv)


@router.delete("/{iid}", status_code=204)
def delete_invoice(iid: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    if user.role == "Customer":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
    inv = db.get(Invoice, iid)
    if not inv:
        raise HTTPException(404, "Invoice not found")
    mod = "Sales" if inv.invoice_type == "Receivable" else "Purchase"
    require_permission(mod, "delete")(user=user, db=db)
    if inv.status != "Draft" or inv.payments:
        raise HTTPException(400, "Only unpaid Draft invoices can be deleted")
    db.delete(inv); db.commit()
