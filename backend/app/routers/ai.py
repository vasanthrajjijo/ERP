import json
import math
import os
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.permissions import require_permission
from app.core.security import require_roles
from app.models.artisan import Artisan, ArtisanAttendance
from app.models.bom import BillOfMaterial, WorkCenter
from app.models.enums import MOStatus, POStatus
from app.models.intelligence import AiInsight, VendorScore
from app.models.manufacturing import ManufacturingOrder
from app.models.partners import Vendor
from app.models.product import Product
from app.models.purchase import PurchaseOrder, PurchaseOrderLine
from app.models.quality import QualityInspection
from app.models.sales import SalesOrder
from app.schemas import AiChatIn, RebalanceMoIn, AutoDraftPoIn, ParseFieldNoteIn
from app.serializers import mo_dict, po_dict
from app.services import audit, sequence
from app.ai import forecasting, vendor, manufacturing_risk, health, engine, artisan_insights

router = APIRouter(prefix="/api/ai", tags=["ai"])


@router.get("/forecast")
def forecast(db: Session = Depends(get_db), _=Depends(require_permission("Analytics", "view"))):
    return forecasting.forecast_all(db)


@router.get("/vendors")
def vendors(db: Session = Depends(get_db), _=Depends(require_permission("Analytics", "view"))):
    return vendor.score_vendors(db)


@router.get("/manufacturing")
def mfg(db: Session = Depends(get_db), _=Depends(require_permission("Analytics", "view"))):
    return manufacturing_risk.detect(db)


@router.get("/health")
def health_score(db: Session = Depends(get_db), _=Depends(require_permission("Analytics", "view"))):
    return health.compute(db)


@router.get("/artisans")
def artisan_analytics(db: Session = Depends(get_db), _=Depends(require_permission("Analytics", "view"))):
    return artisan_insights.analyze_clusters(db)


@router.post("/regenerate")
def regenerate(db: Session = Depends(get_db), _=Depends(require_roles("Admin", "System Administrator"))):
    return engine.regenerate(db)


@router.get("/insights")
def insights(db: Session = Depends(get_db), _=Depends(require_permission("Analytics", "view"))):
    rows = db.query(AiInsight).order_by(AiInsight.id.desc()).all()
    scores = db.query(VendorScore).order_by(VendorScore.overall.desc()).all()
    return {
        "insights": [{
            "id": r.id, "category": r.category, "severity": r.severity,
            "title": r.title, "detail": r.detail, "metric": r.metric,
            "ref_type": r.ref_type, "ref_id": r.ref_id,
        } for r in rows],
        "vendor_scores": [{
            "vendor_id": s.vendor_id, "vendor_name": s.vendor_name,
            "on_time_pct": s.on_time_pct, "price_index": s.price_index,
            "fulfillment_pct": s.fulfillment_pct, "overall": s.overall,
        } for s in scores],
        "artisan_insights": artisan_insights.analyze_clusters(db),
    }


def _answer_from_erp_data(question: str, db: Session) -> tuple[str, dict]:
    q = question.lower().strip()
    fc = forecasting.forecast_all(db)
    at_risk = [f for f in fc if f["severity"] in ("critical", "warning")]
    v_scores = vendor.score_vendors(db)
    mfg_risk = manufacturing_risk.detect(db)
    art = artisan_insights.analyze_clusters(db)
    hlth = health.compute(db)
    qc_rows = db.query(QualityInspection).all()
    open_sos = db.query(SalesOrder).filter(SalesOrder.status.notin_(["DELIVERED", "CANCELLED"])).count()

    context = {
        "at_risk_materials": at_risk[:5],
        "top_vendor": v_scores[0] if v_scores else None,
        "mfg_risks": mfg_risk,
        "artisan_summary": art["summary"],
        "clusters": art["cluster_utilization"],
        "mentoring_alerts": art["mentoring_alerts"],
        "health": hlth,
        "open_sales_orders": open_sos,
    }

    if any(k in q for k in ("stock", "material", "runout", "run out", "inventory", "reorder", "shortage")):
        if not at_risk:
            reply = (
                f"All {len(fc)} raw materials and finished crafts currently have safe inventory buffers "
                f"(Inventory Health: {hlth['inventory_score']}%)."
            )
        else:
            lines = [
                f"• {f['product']}: ~{f['runout_days']}d left (Free: {f['free_to_use_qty']}, Reorder: {f['recommended_reorder_qty']})"
                for f in at_risk[:5]
            ]
            reply = f"{len(at_risk)} item(s) need attention based on EWMA velocity + vendor lead times:\n" + "\n".join(lines)
        return reply, context

    if any(k in q for k in ("attendance", "artisan", "wage", "payout", "salary", "payroll", "cluster")):
        s = art["summary"]
        cl_lines = [
            f"• {c['cluster']}: {c['present_today']}/{c['active_artisans']} present ({c['utilization_pct']}%), {c['units_14d']} units (14d), Pending: ₹{c['pending_wages']:,.0f}"
            for c in art["cluster_utilization"]
        ]
        reply = (
            f"Today's Cluster Attendance: {s['present_today']}/{s['active_artisans']} artisans ({s['attendance_pct']}%). "
            f"Pending Cluster Wages: ₹{s['pending_payout_total']:,.2f}.\n" + "\n".join(cl_lines)
        )
        return reply, context

    if any(k in q for k in ("quality", "defect", "qc", "fail", "rework", "pass")):
        s = art["summary"]
        failed = [x for x in qc_rows if x.status == "Failed"]
        cats = {}
        for x in failed:
            c = x.defect_category or "Unspecified"
            cats[c] = cats.get(c, 0) + (x.defects_found or 1)
        top_cat = max(cats.items(), key=lambda kv: kv[1])[0] if cats else "None"
        alerts = "\n".join(f"• {m['recommendation']}" for m in art["mentoring_alerts"][:3])
        reply = (
            f"Quality Pass Rate: {s['qc_pass_rate_pct']}% across {len(qc_rows)} inspections "
            f"({len(failed)} failed; top defect category: {top_cat})."
            + (f"\nCoaching Recommendations:\n{alerts}" if alerts else "")
        )
        return reply, context

    if any(k in q for k in ("vendor", "supplier", "price", "procurement", "lead")):
        if not v_scores:
            return "No suppliers are registered yet.", context
        top3 = "\n".join(
            f"• {v['vendor_name']}: Score {v['overall']} (On-time {v['on_time_pct']}%, Fulfillment {v['fulfillment_pct']}%, Lead {v['lead_time_days']}d)"
            for v in v_scores[:3]
        )
        return f"Top Recommended Suppliers:\n{top3}", context

    if any(k in q for k in ("production", "mo", "delay", "bottleneck", "eta", "schedule", "craft")):
        b_lines = "\n".join(f"• {b['work_center']}: {b['queued_hours']}h queued" for b in mfg_risk["bottlenecks"])
        e_lines = "\n".join(f"• {e['mo']} ({e['product']}): ETA {e['estimated_days']}d ({e['estimated_date']})" for e in art["mo_eta_predictions"][:4])
        reply = (
            f"Open MOs: {mfg_risk['open_mos']} | Active Risks: {mfg_risk['risk_count']}.\n"
            + (f"Workshop Bottlenecks:\n{b_lines}\n" if b_lines else "")
            + (f"Predicted Completion ETAs:\n{e_lines}" if e_lines else "")
        )
        return reply.strip(), context

    # General executive summary
    s = art["summary"]
    reply = (
        f"SVANA ERP Cluster Health: {hlth['overall_score']}/100 (Grade {hlth['grade']}).\n"
        f"• Open Orders: {open_sos} | Open Production Batches: {mfg_risk['open_mos']}\n"
        f"• Materials at Risk: {len(at_risk)} | QC Pass Rate: {s['qc_pass_rate_pct']}%\n"
        f"• Artisan Attendance Today: {s['present_today']}/{s['active_artisans']} ({s['attendance_pct']}%) | Pending Wages: ₹{s['pending_payout_total']:,.0f}"
    )
    return reply, context


def _try_llm_enhance(question: str, baseline: str, context: dict) -> str:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return baseline
    try:
        payload = json.dumps({
            "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            "messages": [
                {"role": "system", "content": "You are SVANA AI Co-Pilot, an ERP operations assistant for rural artisan clusters. Answer concisely using ONLY the provided live ERP JSON data."},
                {"role": "user", "content": f"Question: {question}\nLive ERP Snapshot: {json.dumps(context, default=str)}"},
            ],
            "temperature": 0.2,
            "max_tokens": 250,
        }).encode()
        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=payload,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read())
            return data["choices"][0]["message"]["content"].strip() or baseline
    except Exception:
        return baseline


@router.post("/chat")
def ai_chat(body: AiChatIn, db: Session = Depends(get_db),
            _=Depends(require_permission("Analytics", "view"))):
    if not body.message.strip():
        raise HTTPException(400, "Message cannot be empty")
    baseline, ctx = _answer_from_erp_data(body.message, db)
    reply = _try_llm_enhance(body.message, baseline, ctx)
    return {"reply": reply}


# ── Executable AI Co-Pilot Actions ──────────────────────────────────────────

@router.post("/rebalance-mo")
def rebalance_mo(
    body: RebalanceMoIn,
    db: Session = Depends(get_db),
    user=Depends(require_permission("Manufacturing", "edit")),
):
    mo = db.get(ManufacturingOrder, body.mo_id)
    if not mo:
        raise HTTPException(404, "Manufacturing Order not found")
    if mo.status in (MOStatus.done.value, MOStatus.cancelled.value):
        raise HTTPException(400, f"Cannot rebalance MO in status {mo.status}")

    target_wc = db.get(WorkCenter, body.target_work_center_id)
    if not target_wc:
        raise HTTPException(404, "Target Work Center not found")

    # Find an active present artisan in the target cluster if available
    today = datetime.now(timezone.utc).date()
    target_artisans = (
        db.query(Artisan)
        .filter(
            Artisan.status == "Active",
            (Artisan.work_center_id == target_wc.id) | (Artisan.village_cluster == target_wc.village_cluster),
        )
        .all()
    )
    present_ids = {
        a.artisan_id
        for a in db.query(ArtisanAttendance)
        .filter(ArtisanAttendance.date == today, ArtisanAttendance.status.in_(["Present", "Half-Day"]))
        .all()
    }
    preferred_artisan = next((a for a in target_artisans if a.id in present_ids), None) or (
        target_artisans[0] if target_artisans else None
    )

    old_wcs = []
    updated = 0
    for wo in mo.work_orders:
        if wo.status != "Done":
            if wo.work_center and wo.work_center.name not in old_wcs:
                old_wcs.append(wo.work_center.name)
            wo.work_center_id = target_wc.id
            if preferred_artisan:
                wo.assigned_artisan_id = preferred_artisan.id
            else:
                wo.assigned_artisan_id = None
            updated += 1

    if updated == 0:
        raise HTTPException(400, "No pending/in-progress work order stages left to rebalance on this MO")

    audit.log(
        db,
        module="Manufacturing",
        record_type="Manufacturing Order",
        record_ref=mo.reference,
        action="Updated",
        field="work_center_id",
        old=", ".join(old_wcs) or "Unassigned",
        new=f"{target_wc.name} ({target_wc.village_cluster})" + (f" — {body.reason}" if body.reason else ""),
        user=user,
    )
    db.commit()
    db.refresh(mo)
    return {
        "mo_id": mo.id,
        "mo_reference": mo.reference,
        "target_work_center_id": target_wc.id,
        "target_work_center": target_wc.name,
        "target_cluster": target_wc.village_cluster,
        "updated_work_orders": updated,
        "mo": mo_dict(db, mo),
    }


@router.post("/auto-draft-po", status_code=201)
def auto_draft_po(
    body: AutoDraftPoIn | None = None,
    db: Session = Depends(get_db),
    user=Depends(require_permission("Purchase", "create")),
):
    fc = forecasting.forecast_all(db)
    v_scores = vendor.score_vendors(db)
    if not v_scores:
        raise HTTPException(400, "No vendors available to draft Purchase Orders")
    top_vendor_id = v_scores[0]["vendor_id"]

    req_ids = set(body.product_ids) if (body and body.product_ids) else None
    flagged = [
        f for f in fc
        if (req_ids is None or f["product_id"] in req_ids)
        and f["recommended_reorder_qty"] > 0
        and f["runout_days"] is not None
        and f["runout_days"] < f["lead_time_days"]
    ]
    # Fallback to warning items if none strictly < lead_time_days
    if not flagged:
        flagged = [
            f for f in fc
            if (req_ids is None or f["product_id"] in req_ids)
            and f["recommended_reorder_qty"] > 0
            and f["severity"] in ("critical", "warning")
        ]
    if not flagged:
        raise HTTPException(400, "No raw materials or items currently fall below safety stock")

    # Resolve raw material quantities by vendor (exploding BoMs for manufactured craft items)
    by_vendor_prod: dict[int, dict[int, float]] = {}
    for item in flagged:
        prod = db.get(Product, item["product_id"])
        if not prod:
            continue
        if req_ids is None and prod.procurement_type == "Manufacturing" and prod.bom_id:
            bom = db.get(BillOfMaterial, prod.bom_id)
            if bom and bom.components:
                batches = item["recommended_reorder_qty"] / max(bom.quantity or 1.0, 1.0)
                for comp in bom.components:
                    if not comp.component:
                        continue
                    vid = comp.component.vendor_id or top_vendor_id
                    need = math.ceil(comp.quantity * batches)
                    if need > 0:
                        by_vendor_prod.setdefault(vid, {})
                        by_vendor_prod[vid][comp.component_id] = by_vendor_prod[vid].get(comp.component_id, 0.0) + float(need)
                continue
        vid = prod.vendor_id or top_vendor_id
        qty = float(max(1, math.ceil(item["recommended_reorder_qty"])))
        by_vendor_prod.setdefault(vid, {})
        by_vendor_prod[vid][prod.id] = by_vendor_prod[vid].get(prod.id, 0.0) + qty

    if not by_vendor_prod:
        raise HTTPException(400, "No purchasable items identified for restock PO")

    created_pos = []
    for vid, lines_map in by_vendor_prod.items():
        v = db.get(Vendor, vid)
        if not v:
            continue
        po = PurchaseOrder(
            reference=sequence.next_ref(db, PurchaseOrder, "PO"),
            vendor_id=v.id,
            vendor_address=v.address or "",
            responsible_id=user.id,
            status=POStatus.draft.value,
            source="AI:AutoDraft",
        )
        for pid, qty in lines_map.items():
            p = db.get(Product, pid)
            if not p:
                continue
            po.lines.append(
                PurchaseOrderLine(
                    product_id=p.id,
                    ordered_qty=round(qty, 2),
                    cost_price=round(p.cost_price or 0.0, 2),
                )
            )
        if not po.lines:
            continue
        db.add(po)
        db.flush()
        audit.log(
            db,
            module="Purchase",
            record_type="Purchase Order",
            record_ref=po.reference,
            action="Created",
            new=f"AI Consolidated Restock Draft ({len(po.lines)} items) for {v.name}",
            user=user,
        )
        created_pos.append(po)

    db.commit()
    for po in created_pos:
        db.refresh(po)
    return {
        "count": len(created_pos),
        "created_pos": [po_dict(db, p) for p in created_pos],
    }


@router.post("/parse-field-note")
def parse_field_note(
    body: ParseFieldNoteIn,
    db: Session = Depends(get_db),
    _=Depends(require_permission("Manufacturing", "view")),
):
    raw_note = (body.note or "").strip()
    if not raw_note:
        raise HTTPException(400, "Field note cannot be empty")
    lower = raw_note.lower()
    today = body.default_date or datetime.now(timezone.utc).date()

    work_date = today
    if "yesterday" in lower or "நேற்று" in lower:
        work_date = today - timedelta(days=1)
    else:
        dm = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", raw_note)
        if dm:
            try:
                work_date = datetime.strptime(dm.group(1), "%Y-%m-%d").date()
            except ValueError:
                pass

    artisans = db.query(Artisan).filter(Artisan.status == "Active").order_by(Artisan.id).all()
    mos = db.query(ManufacturingOrder).order_by(ManufacturingOrder.id.desc()).all()
    warnings: list[str] = []

    # Check attendance intent
    att_keywords = ("present", "absent", "half-day", "half day", "attendance", "mark all", "varugai", "hazir")
    if any(k in lower for k in att_keywords) and not re.search(r"\b(completed|finished|made|logged|defects?)\b", lower):
        if "absent" in lower:
            status = "Absent"
        elif "half-day" in lower or "half day" in lower:
            status = "Half-Day"
        else:
            status = "Present"
        shift = "Half Day" if status == "Half-Day" else "Full Day"

        # Match cluster or skill keywords against active artisans
        note_words = {w.strip(".,!?;:") for w in lower.split() if len(w.strip(".,!?;:")) >= 3}
        matched = []
        matched_cluster = ""
        for a in artisans:
            hay = f"{a.village_cluster} {a.primary_skill}".lower()
            hay_words = {w.strip(".,&()-") for w in hay.split()}
            # Match direct words or stems like weaver/weaving, potter/pottery
            hit = False
            for nw in note_words:
                if nw in ("mark", "all", "present", "absent", "today", "yesterday", "half", "day", "artisan", "artisans"):
                    continue
                if any(hw.startswith(nw[:4]) or nw.startswith(hw[:4]) for hw in hay_words if len(hw) >= 4):
                    hit = True
                    break
            if hit:
                matched.append(a)
                if not matched_cluster and a.village_cluster:
                    matched_cluster = a.village_cluster

        if not matched:
            matched = artisans
            matched_cluster = "All Active Clusters"
            warnings.append("No specific cluster/skill keyword matched; targeting all active artisans.")

        return {
            "intent": "attendance_bulk",
            "confidence": 0.92 if not warnings else 0.72,
            "summary": f"Mark {len(matched)} artisan(s) in {matched_cluster} as {status} on {work_date.isoformat()}",
            "warnings": warnings,
            "payload": {
                "date": work_date.isoformat(),
                "status": status,
                "shift": shift,
                "cluster": matched_cluster,
                "records": [
                    {
                        "artisan_id": a.id,
                        "artisan_name": a.name,
                        "village_cluster": a.village_cluster,
                        "shift": shift,
                        "status": status,
                        "notes": f"Parsed from field note: {raw_note[:120]}",
                    }
                    for a in matched
                ],
            },
        }

    # Otherwise parse work_log intent
    matched_art = None
    best_art_score = 0
    for a in artisans:
        name_l = a.name.lower()
        if name_l in lower:
            matched_art = a
            best_art_score = 100
            break
        parts = [p.strip(".") for p in name_l.split() if len(p.strip(".")) >= 2]
        score = sum(10 for p in parts if re.search(rf"\b{re.escape(p)}\b", lower))
        if score > best_art_score:
            best_art_score = score
            matched_art = a

    if not matched_art:
        matched_art = artisans[0] if artisans else None
        warnings.append("Could not match an exact artisan name; defaulted to first active artisan — verify before saving.")

    # Extract defects count
    defects = 0.0
    def_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:defects?|defective|damaged|rejects?)\b", lower)
    if def_m:
        defects = float(def_m.group(1))

    # Extract units completed (exclude defect number)
    cleaned_for_units = lower
    if def_m:
        cleaned_for_units = lower[:def_m.start()] + " " + lower[def_m.end():]
    cleaned_for_units = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", cleaned_for_units)
    cleaned_for_units = re.sub(r"\bmo-\d+\b", " ", cleaned_for_units)

    unit_m = re.search(
        r"(?:completed|finished|made|did|logged|wove|crafted|produced)\s+(\d+(?:\.\d+)?)"
        r"|(\d+(?:\.\d+)?)\s*(?:units?|pcs?|pieces?|nos?|baskets?|stoles?|mats?|pots?|jars?|lamps?|cushions?|covers?)?",
        cleaned_for_units,
    )
    units = 0.0
    if unit_m:
        num_str = unit_m.group(1) or unit_m.group(2)
        if num_str:
            units = float(num_str)
    if units <= 0:
        units = 1.0
        warnings.append("No completed quantity detected; defaulted to 1 unit.")

    # Match Manufacturing Order by reference, product tokens, or artisan cluster/skill
    matched_mo = None
    mo_ref_m = re.search(r"\b(MO-\d+)\b", raw_note, re.IGNORECASE)
    if mo_ref_m:
        ref_up = mo_ref_m.group(1).upper()
        matched_mo = next((m for m in mos if m.reference.upper() == ref_up), None)

    if not matched_mo and mos:
        note_words = {w.strip(".,!?;:") for w in lower.split() if len(w.strip(".,!?;:")) >= 3}
        best_mo_score = -1
        for m in mos:
            if m.status == MOStatus.cancelled.value:
                continue
            pname = (m.finished_product.name if m.finished_product else "").lower()
            pwords = {w for w in pname.split() if len(w) >= 3}
            overlap = sum(
                10 for pw in pwords
                for nw in note_words
                if nw.startswith(pw[:4]) or pw.startswith(nw[:4])
            )
            cluster_bonus = 0
            if matched_art and matched_art.village_cluster:
                if any(wo.work_center and wo.work_center.village_cluster == matched_art.village_cluster for wo in m.work_orders):
                    cluster_bonus += 5
            open_bonus = 3 if m.status in (MOStatus.confirmed.value, MOStatus.in_progress.value, MOStatus.draft.value) else 0
            sc = overlap + cluster_bonus + open_bonus
            if sc > best_mo_score:
                best_mo_score = sc
                matched_mo = m

    if not matched_art or not matched_mo:
        raise HTTPException(400, "No active artisans or manufacturing orders available to log against")

    return {
        "intent": "work_log",
        "confidence": 0.9 if not warnings else 0.7,
        "summary": (
            f"Log {units:g} unit(s)"
            + (f" ({defects:g} defect)" if defects else "")
            + f" by {matched_art.name} on {matched_mo.reference} ({matched_mo.finished_product.name if matched_mo.finished_product else ''})"
        ),
        "warnings": warnings,
        "payload": {
            "artisan_id": matched_art.id,
            "artisan_name": matched_art.name,
            "mo_id": matched_mo.id,
            "mo_reference": matched_mo.reference,
            "product": matched_mo.finished_product.name if matched_mo.finished_product else "",
            "work_order_id": matched_mo.work_orders[0].id if matched_mo.work_orders else None,
            "work_date": work_date.isoformat(),
            "units_completed": round(units, 2),
            "defective_units": round(defects, 2),
            "piece_rate_applied": matched_art.piece_rate_default,
            "notes": raw_note[:200],
        },
    }
