"""Artisan & Rural Cluster Intelligence — capacity utilization, MO ETA, defect mentoring."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from app.models.artisan import Artisan, ArtisanAttendance, ArtisanWorkLog, ArtisanPayout
from app.models.bom import WorkCenter
from app.models.enums import MOStatus
from app.models.manufacturing import ManufacturingOrder
from app.models.quality import QualityInspection

_CRAFT_TOKENS = {
    "handloom", "weaving", "loom", "silk", "cotton", "terracotta", "pottery",
    "clay", "kiln", "bamboo", "cane", "basket", "dye", "dyeing", "indigo",
    "finishing", "qc", "block", "print",
}


def _tokens(text: str) -> set[str]:
    words = {w.strip(".,/&()-").lower() for w in (text or "").split()}
    return words & _CRAFT_TOKENS


def compute_rebalance_recommendations(db: Session, open_mos=None, artisans=None, today_att=None) -> list[dict]:
    today = datetime.now(timezone.utc).date()
    wcs = db.query(WorkCenter).all()
    if len(wcs) < 2:
        return []

    if artisans is None:
        artisans = db.query(Artisan).filter(Artisan.status == "Active").all()
    if today_att is None:
        today_att = {
            a.artisan_id: a
            for a in db.query(ArtisanAttendance).filter(ArtisanAttendance.date == today).all()
        }
    if open_mos is None:
        open_mos = (
            db.query(ManufacturingOrder)
            .filter(ManufacturingOrder.status.in_([MOStatus.draft.value, MOStatus.confirmed.value, MOStatus.in_progress.value]))
            .all()
        )

    wc_stats: dict[int, dict] = {}
    for wc in wcs:
        linked = [
            a for a in artisans
            if a.work_center_id == wc.id or (wc.village_cluster and a.village_cluster == wc.village_cluster)
        ]
        present = sum(
            1 for a in linked
            if a.id in today_att and today_att[a.id].status in ("Present", "Half-Day")
        )
        # If no attendance sheet saved yet today for linked artisans, assume baseline 100% until sheet marks absence
        recorded = sum(1 for a in linked if a.id in today_att)
        att_pct = (
            round((present / len(linked)) * 100, 1)
            if (linked and recorded > 0)
            else (100.0 if (linked or (wc.active_artisans or 0) > 0) else 0.0)
        )
        skill_text = " ".join(
            [wc.name or "", wc.village_cluster or ""] + [a.primary_skill or "" for a in linked]
        )
        wc_stats[wc.id] = {
            "wc": wc,
            "linked_count": len(linked) or (wc.active_artisans or 0),
            "present_today": present if recorded > 0 else (len(linked) or (wc.active_artisans or 0)),
            "attendance_pct": att_pct,
            "queued_minutes": 0,
            "open_wo_count": 0,
            "skills": _tokens(skill_text),
        }

    for mo in open_mos:
        for wo in mo.work_orders:
            if wo.status != "Done" and wo.work_center_id in wc_stats:
                wc_stats[wo.work_center_id]["queued_minutes"] += wo.expected_duration or 60
                wc_stats[wo.work_center_id]["open_wo_count"] += 1

    recs: list[dict] = []
    for mo in open_mos:
        pending_wos = [w for w in mo.work_orders if w.status != "Done" and w.work_center_id in wc_stats]
        if not pending_wos:
            continue
        # Primary source work center with most remaining duration on this MO
        src_wo = max(pending_wos, key=lambda w: w.expected_duration or 0)
        src = wc_stats[src_wo.work_center_id]
        src_wc = src["wc"]
        src_hours = round(src["queued_minutes"] / 60.0, 1)

        needs_rebalance = (
            src["attendance_pct"] < 75.0
            or src["open_wo_count"] >= 2
            or src_hours >= 4.0
        )
        if not needs_rebalance:
            continue

        mo_skill_tokens = _tokens(
            f"{src_wo.operation} {mo.finished_product.name if mo.finished_product else ''} {src_wc.name} {src_wc.village_cluster}"
        ) or src["skills"]

        best_target = None
        best_score = -1.0
        best_overlap: set[str] = set()
        for tid, cand in wc_stats.items():
            if tid == src_wc.id or cand["linked_count"] <= 0:
                continue
            if cand["attendance_pct"] <= 0:
                continue
            # Must either have higher attendance or lighter queue
            lighter_queue = cand["queued_minutes"] < src["queued_minutes"]
            better_att = cand["attendance_pct"] > src["attendance_pct"] + 5.0
            if not (lighter_queue or better_att):
                continue

            overlap = mo_skill_tokens & cand["skills"]
            # Require craft compatibility when skills exist, or allow Finishing/General support
            is_compatible = bool(overlap) or ("finishing" in cand["skills"]) or not mo_skill_tokens
            if not is_compatible:
                continue

            score = (
                (len(overlap) * 40.0)
                + (cand["attendance_pct"] - src["attendance_pct"]) * 0.8
                + max(0.0, (src["queued_minutes"] - cand["queued_minutes"]) / 60.0) * 5.0
            )
            if score > best_score:
                best_score = score
                best_target = cand
                best_overlap = overlap

        if not best_target:
            continue

        tgt_wc = best_target["wc"]
        tgt_hours = round(best_target["queued_minutes"] / 60.0, 1)
        reasons = []
        if src["attendance_pct"] < 75.0:
            reasons.append(f"{src_wc.village_cluster or src_wc.name} attendance is {src['attendance_pct']}% today")
        if src["open_wo_count"] >= 2 or src_hours >= 4.0:
            reasons.append(f"{src_hours}h queued across {src['open_wo_count']} open stage(s)")
        reasons.append(
            f"{tgt_wc.village_cluster or tgt_wc.name} is at {best_target['attendance_pct']}% attendance with only {tgt_hours}h queued"
        )
        skill_label = ", ".join(sorted(s.title() for s in best_overlap)) if best_overlap else "Compatible Craft Capacity"

        recs.append({
            "mo_id": mo.id,
            "mo_reference": mo.reference,
            "product": mo.finished_product.name if mo.finished_product else "",
            "source_work_center_id": src_wc.id,
            "source_work_center": src_wc.name,
            "source_cluster": src_wc.village_cluster or src_wc.name,
            "source_attendance_pct": src["attendance_pct"],
            "source_queued_hours": src_hours,
            "target_work_center_id": tgt_wc.id,
            "target_work_center": tgt_wc.name,
            "target_cluster": tgt_wc.village_cluster or tgt_wc.name,
            "target_attendance_pct": best_target["attendance_pct"],
            "target_queued_hours": tgt_hours,
            "skill_match": skill_label,
            "reason": "; ".join(reasons) + ".",
        })

    return recs[:5]


def analyze_clusters(db: Session) -> dict:
    today = datetime.now(timezone.utc).date()
    since_14d = today - timedelta(days=14)

    artisans = db.query(Artisan).filter(Artisan.status == "Active").all()
    today_att = {
        a.artisan_id: a
        for a in db.query(ArtisanAttendance).filter(ArtisanAttendance.date == today).all()
    }
    recent_logs = db.query(ArtisanWorkLog).filter(ArtisanWorkLog.work_date >= since_14d).all()
    pending_payouts = db.query(ArtisanPayout).filter(ArtisanPayout.status != "Paid").all()
    qc_rows = db.query(QualityInspection).all()

    present_today = sum(
        1 for a in artisans
        if a.id in today_att and today_att[a.id].status in ("Present", "Half-Day")
    )
    attendance_pct = round((present_today / len(artisans)) * 100, 1) if artisans else 0.0
    pending_payout_total = round(sum(p.net_payable or 0 for p in pending_payouts), 2)

    qc_done = [q for q in qc_rows if q.status in ("Passed", "Failed")]
    qc_passed = sum(1 for q in qc_done if q.status == "Passed")
    qc_pass_rate = round((qc_passed / len(qc_done)) * 100, 1) if qc_done else 100.0

    # Per-cluster rollup
    cluster_map: dict[str, dict] = {}
    for a in artisans:
        cl = a.village_cluster or "General Cluster"
        c = cluster_map.setdefault(cl, {
            "cluster": cl,
            "active_artisans": 0,
            "present_today": 0,
            "units_14d": 0.0,
            "defects_14d": 0.0,
            "pending_wages": 0.0,
        })
        c["active_artisans"] += 1
        if a.id in today_att and today_att[a.id].status in ("Present", "Half-Day"):
            c["present_today"] += 1

    artisan_by_id = {a.id: a for a in artisans}
    units_by_mo: dict[int, float] = defaultdict(float)
    for w in recent_logs:
        units_by_mo[w.mo_id] += w.units_completed or 0.0
        art = artisan_by_id.get(w.artisan_id)
        cl = art.village_cluster if art and art.village_cluster else "General Cluster"
        if cl in cluster_map:
            cluster_map[cl]["units_14d"] += w.units_completed or 0.0
            cluster_map[cl]["defects_14d"] += w.defective_units or 0.0

    for p in pending_payouts:
        art = artisan_by_id.get(p.artisan_id)
        cl = art.village_cluster if art and art.village_cluster else "General Cluster"
        if cl in cluster_map:
            cluster_map[cl]["pending_wages"] += p.net_payable or 0.0

    cluster_utilization = []
    for c in cluster_map.values():
        util = round((c["present_today"] / c["active_artisans"]) * 100, 1) if c["active_artisans"] else 0.0
        c["utilization_pct"] = util
        c["units_14d"] = round(c["units_14d"], 1)
        c["defects_14d"] = round(c["defects_14d"], 1)
        c["pending_wages"] = round(c["pending_wages"], 2)
        cluster_utilization.append(c)

    # MO ETA predictions
    open_mos = (
        db.query(ManufacturingOrder)
        .filter(ManufacturingOrder.status.in_([MOStatus.draft.value, MOStatus.confirmed.value, MOStatus.in_progress.value]))
        .all()
    )
    avg_daily_units = sum(w.units_completed or 0 for w in recent_logs) / 14.0
    mo_etas = []
    for mo in open_mos:
        done_units = units_by_mo.get(mo.id, 0.0)
        rem_units = max(0.0, (mo.quantity or 1.0) - done_units)
        rem_mins = sum(w.expected_duration for w in mo.work_orders if w.status != "Done")
        est_days = round(max(rem_mins / 360.0, rem_units / max(avg_daily_units, 1.0), 0.5), 1)
        mo_etas.append({
            "mo": mo.reference,
            "product": mo.finished_product.name if mo.finished_product else "",
            "status": mo.status,
            "remaining_units": round(rem_units, 1),
            "estimated_days": est_days,
            "estimated_date": (today + timedelta(days=max(1, int(round(est_days))))).isoformat(),
        })

    # Skill-mentoring alerts from work logs & QC defects
    art_stats: dict[int, dict] = {}
    for w in recent_logs:
        s = art_stats.setdefault(w.artisan_id, {"units": 0.0, "defects": 0.0})
        s["units"] += w.units_completed or 0.0
        s["defects"] += w.defective_units or 0.0

    mentoring_alerts = []
    for aid, st in art_stats.items():
        art = artisan_by_id.get(aid)
        if not art or st["units"] <= 0:
            continue
        defect_rate = round((st["defects"] / st["units"]) * 100, 1)
        if defect_rate >= 5.0:
            mentoring_alerts.append({
                "artisan_id": art.id,
                "artisan": art.name,
                "cluster": art.village_cluster,
                "skill": art.primary_skill,
                "defect_rate_pct": defect_rate,
                "recommendation": f"Schedule {art.primary_skill} peer-mentoring session in {art.village_cluster} ({defect_rate}% defect rate).",
            })
    for q in qc_rows:
        if q.status == "Failed" and q.artisan:
            mentoring_alerts.append({
                "artisan_id": q.artisan.id,
                "artisan": q.artisan.name,
                "cluster": q.artisan.village_cluster,
                "skill": q.artisan.primary_skill,
                "defect_rate_pct": round(((q.defects_found or 1) / max(q.inspected_qty or 1, 1)) * 100, 1),
                "recommendation": f"Review {q.defect_category} technique for {q.product.name if q.product else 'batch'} ({q.reference}).",
            })

    # Deduplicate by artisan_id keeping highest defect rate
    dedup: dict[int, dict] = {}
    for m in mentoring_alerts:
        prev = dedup.get(m["artisan_id"])
        if not prev or m["defect_rate_pct"] > prev["defect_rate_pct"]:
            dedup[m["artisan_id"]] = m

    rebalance_recs = compute_rebalance_recommendations(
        db, open_mos=open_mos, artisans=artisans, today_att=today_att
    )

    return {
        "summary": {
            "active_artisans": len(artisans),
            "present_today": present_today,
            "attendance_pct": attendance_pct,
            "pending_payout_total": pending_payout_total,
            "qc_pass_rate_pct": qc_pass_rate,
        },
        "cluster_utilization": sorted(cluster_utilization, key=lambda x: -x["units_14d"]),
        "mo_eta_predictions": mo_etas[:6],
        "mentoring_alerts": list(dedup.values()),
        "rebalance_recommendations": rebalance_recs,
    }
