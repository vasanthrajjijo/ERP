"""Public Craft Passport endpoint — zero-PII artisan-to-buyer provenance by batch_code."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.models.artisan import Artisan, ArtisanWorkLog
from app.models.quality import QualityInspection

router = APIRouter(prefix="/api/public", tags=["public"])


@router.get("/passport/{batch_code}")
def get_craft_passport(batch_code: str, db: Session = Depends(get_db)):
    code = (batch_code or "").strip()
    if not code:
        raise HTTPException(404, "Batch code not found")

    qc = (
        db.query(QualityInspection)
        .filter(QualityInspection.batch_code == code, QualityInspection.status == "Passed")
        .order_by(QualityInspection.id.desc())
        .first()
    )
    if not qc:
        any_qc = db.query(QualityInspection).filter(QualityInspection.batch_code == code).first()
        if any_qc:
            raise HTTPException(404, f"Batch {code} is not yet certified (status: {any_qc.status})")
        raise HTTPException(404, f"Craft Passport not found for batch {code}")

    mo = qc.mo
    product = qc.product

    # Village clusters & craft traditions (no PII)
    clusters: list[str] = []
    craft_traditions: list[str] = []
    seen_clusters = set()

    def _add_cluster(wc_name: str | None, village: str | None):
        v = (village or "").strip()
        w = (wc_name or "").strip()
        if v and v not in seen_clusters:
            seen_clusters.add(v)
            clusters.append(v)
        if w and w not in craft_traditions:
            craft_traditions.append(w)

    if mo:
        for wo in mo.work_orders:
            if wo.work_center:
                _add_cluster(wo.work_center.name, wo.work_center.village_cluster)
    if qc.artisan:
        wc = qc.artisan.work_center
        _add_cluster(wc.name if wc else None, qc.artisan.village_cluster)

    # Contributing artisans: ONLY first name + skill + cluster (strictly no phone/UPI/full PII)
    artisan_map: dict[int, dict] = {}

    def _add_artisan(art: Artisan | None):
        if not art or art.id in artisan_map:
            return
        first_name = (art.name or "Artisan").strip().split()[0]
        artisan_map[art.id] = {
            "first_name": first_name,
            "primary_skill": art.primary_skill or "Master Craft",
            "village_cluster": art.village_cluster or (clusters[0] if clusters else "Rural Cluster"),
        }

    _add_artisan(qc.artisan)
    if mo:
        for wo in mo.work_orders:
            _add_artisan(getattr(wo, "assigned_artisan", None))
        for wl in db.query(ArtisanWorkLog).filter(ArtisanWorkLog.mo_id == mo.id).all():
            _add_artisan(wl.artisan)

    # Raw materials used from BoM (fallback to MO consumed components)
    materials: list[dict] = []
    seen_mats = set()
    if mo and mo.bom and mo.bom.components:
        for c in mo.bom.components:
            if c.component and c.component_id not in seen_mats:
                seen_mats.add(c.component_id)
                materials.append({
                    "name": c.component.name,
                    "qty_per_unit": round(c.quantity or 0, 2),
                    "unit": c.component.unit or "Units",
                })
    elif mo and mo.components:
        qty_div = max(mo.quantity or 1.0, 1.0)
        for c in mo.components:
            if c.component and c.component_id not in seen_mats:
                seen_mats.add(c.component_id)
                materials.append({
                    "name": c.component.name,
                    "qty_per_unit": round((c.to_consume_qty or 0) / qty_div, 2),
                    "unit": c.component.unit or "Units",
                })

    inspected = max(float(qc.inspected_qty or 1.0), 1.0)
    defects = max(0, int(qc.defects_found or 0))
    quality_score = round(max(0.0, 100.0 - (defects / inspected) * 100.0), 1)

    primary_cluster = clusters[0] if clusters else "Rural Artisan Cluster"
    craft_tradition = (
        craft_traditions[0]
        if craft_traditions
        else (list(artisan_map.values())[0]["primary_skill"] if artisan_map else "Handmade Craft")
    )

    stages = [wo.operation for wo in mo.work_orders] if mo else []

    return {
        "passport_title": "SVANA Verified Craft Passport",
        "platform": "SVANA ERP",
        "batch_code": qc.batch_code,
        "qc_reference": qc.reference,
        "mo_reference": mo.reference if mo else None,
        "product_name": product.name if product else "Artisan Craft",
        "sku": product.reference if product else "",
        "unit": product.unit if product else "Units",
        "village_cluster": primary_cluster,
        "clusters": clusters,
        "craft_tradition": craft_tradition,
        "quality_score": quality_score,
        "inspected_qty": qc.inspected_qty,
        "defects_found": defects,
        "inspection_date": qc.created_at.isoformat() if qc.created_at else None,
        "fair_wage_certified": True,
        "artisans": list(artisan_map.values()),
        "raw_materials": materials,
        "production_stages": stages,
    }
