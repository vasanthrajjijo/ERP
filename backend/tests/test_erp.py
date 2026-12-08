import base64
from app.core.config import Settings
from app.core.database import SessionLocal
from app.models.product import Product
from app.models.purchase import PurchaseOrder, PurchaseOrderLine
from app.models.manufacturing import ManufacturingOrder
from app.models.sales import SalesOrder
from app.models.enums import POStatus, MOStatus
from app.services import sequence, purchase as po_svc, manufacturing as mo_svc


def _login(client, username: str, password: str) -> dict:
    r = client.post("/api/auth/login", data={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_production_rejects_weak_secret():
    try:
        s = Settings(ENV="production", SECRET_KEY="change-me-in-prod-shiv-furniture-erp-2026")
        s.validate_production_security()
        assert False, "Expected RuntimeError for weak SECRET_KEY in production"
    except RuntimeError:
        pass


def test_vercel_runtime_adapts_db_and_cors(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_URL", "svana-erp-preview.vercel.app")
    s_default = Settings()
    assert s_default.DATABASE_URL == "sqlite:////tmp/shiv_erp.db"
    assert "https://svana-erp-preview.vercel.app" in s_default.allowed_origins_list

    s_pg = Settings(DATABASE_URL="postgresql+psycopg://u:p@db.example.com:5432/svana")
    assert s_pg.DATABASE_URL.startswith("postgresql+psycopg://")

    s_neon = Settings(DATABASE_URL="postgresql://u:p@ep-test.aws.neon.tech/neondb?sslmode=require")
    assert s_neon.DATABASE_URL == "postgresql+psycopg://u:p@ep-test.aws.neon.tech/neondb?sslmode=require"

    s_heroku = Settings(DATABASE_URL="postgres://u:p@host/db")
    assert s_heroku.DATABASE_URL == "postgresql+psycopg://u:p@host/db"


def test_health_checks_database(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert "SVANA" in body["app"]


def test_auth_signup_pending_jwt_revocation_and_photo_validation(client):
    # Weak password rejected
    bad = client.post("/api/auth/signup", json={
        "name": "Weak Pw", "email": "weak@example.com", "password": "password"
    })
    assert bad.status_code == 422

    # Valid signup creates Pending Customer without issuing token
    res = client.post("/api/auth/signup", json={
        "name": "New Client", "email": "newclient@example.com", "password": "Client@123"
    })
    assert res.status_code == 201
    data = res.json()
    assert "access_token" not in data
    assert data["user"]["role"] == "Customer"
    assert data["user"]["status"] == "Pending"

    # Pending user cannot log in until admin activates
    login_pending = client.post("/api/auth/login", data={
        "username": data["user"]["login_id"], "password": "Client@123"
    })
    assert login_pending.status_code == 403

    # Admin login + logout revokes JWT via token_version
    hdr = _login(client, "adminuser", "Admin@123")
    assert client.get("/api/auth/me", headers=hdr).status_code == 200
    assert client.post("/api/auth/logout", headers=hdr).status_code == 200
    assert client.get("/api/auth/me", headers=hdr).status_code == 401

    # Change password revokes previous token
    hdr2 = _login(client, "adminuser", "Admin@123")
    cp = client.post("/api/auth/change-password", headers=hdr2, json={
        "current_password": "Admin@123", "new_password": "Admin@456"
    })
    assert cp.status_code == 200
    assert client.get("/api/auth/me", headers=hdr2).status_code == 401
    hdr3 = {"Authorization": f"Bearer {cp.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=hdr3).status_code == 200

    # Invalid photo rejected; valid PNG data URL accepted
    bad_photo = client.put("/api/auth/me", headers=hdr3, json={"photo": "https://evil.example/a.png"})
    assert bad_photo.status_code == 422
    tiny_png = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n").decode()
    ok_photo = client.put("/api/auth/me", headers=hdr3, json={"photo": tiny_png})
    assert ok_photo.status_code == 200


def test_rbac_and_customer_idor_isolation(client):
    # Unauthenticated requests blocked
    for ep in ("/api/customers", "/api/vendors", "/api/boms", "/api/work-centers", "/api/dashboard", "/api/ai/insights"):
        assert client.get(ep).status_code == 401

    # Normal User cannot mutate BoMs or access AI insights
    staff_hdr = _login(client, "normaluser", "User@1234")
    assert client.get("/api/boms", headers=staff_hdr).status_code == 200
    assert client.post("/api/boms", headers=staff_hdr, json={
        "finished_product_id": 1, "quantity": 1, "components": [], "operations": []
    }).status_code == 403
    assert client.get("/api/ai/insights", headers=staff_hdr).status_code == 403

    # Admin creates product; Customers place orders and are strictly isolated by user_id
    admin_hdr = _login(client, "adminuser", "Admin@123")
    prod = client.post("/api/products", headers=admin_hdr, json={
        "name": "Teak Chair", "sales_price": 5000, "cost_price": 3000, "on_hand_qty": 20
    }).json()

    c1_hdr = _login(client, "custuser1", "Cust@1234")
    c2_hdr = _login(client, "custuser2", "Cust@1234")

    # Customer cannot view vendors, BoMs, AI, or internal PDF reports
    assert client.get("/api/vendors", headers=c1_hdr).status_code == 403
    assert client.get("/api/boms", headers=c1_hdr).status_code == 403
    assert client.get("/api/ai/forecast", headers=c1_hdr).status_code == 403
    assert client.get("/api/reports", headers=c1_hdr).status_code == 403
    assert client.get("/api/reports/executive.pdf", headers=c1_hdr).status_code == 403
    assert client.get("/api/reports", headers=admin_hdr).status_code == 200
    assert client.get("/api/reports/executive.pdf", headers=admin_hdr).status_code == 200

    o1 = client.post("/api/sales-orders/place-order", headers=c1_hdr, json={
        "lines": [{"product_id": prod["id"], "ordered_qty": 2}]
    })
    assert o1.status_code == 200
    o1_id = o1.json()["order"]["id"]

    # Even if Bob Two renames himself to Alice One, he still cannot see Alice's order (IDOR fixed)
    assert client.put("/api/auth/me", headers=c2_hdr, json={"name": "Alice One"}).status_code == 200
    assert client.get(f"/api/sales-orders/{o1_id}", headers=c2_hdr).status_code == 403
    assert client.get("/api/sales-orders", headers=c2_hdr).json() == []


def test_atomic_sequences_inventory_ledger_and_mfg_validation(client):
    admin_hdr = _login(client, "adminuser", "Admin@123")
    raw = client.post("/api/products", headers=admin_hdr, json={
        "name": "Wood Plank", "sales_price": 100, "cost_price": 60, "on_hand_qty": 5
    }).json()
    fg = client.post("/api/products", headers=admin_hdr, json={
        "name": "Stool", "sales_price": 1200, "cost_price": 700, "on_hand_qty": 0
    }).json()

    # PUT /products does not overwrite on_hand_qty; POST /adjust writes StockLedger
    client.put(f"/api/products/{raw['id']}", headers=admin_hdr, json={
        "name": "Wood Plank", "sales_price": 110, "cost_price": 60, "on_hand_qty": 999
    })
    assert client.get(f"/api/products/{raw['id']}", headers=admin_hdr).json()["on_hand_qty"] == 5

    adj = client.post(f"/api/products/{raw['id']}/adjust", headers=admin_hdr, json={
        "new_qty": 8, "reason": "Cycle count"
    })
    assert adj.status_code == 200
    assert adj.json()["on_hand_qty"] == 8
    ledger = client.get(f"/api/products/{raw['id']}/ledger", headers=admin_hdr).json()
    assert ledger[0]["source_type"] == "Adjustment"
    assert ledger[0]["qty_delta"] == 3

    # Create BoM needing 10 Wood Planks per Stool (we only have 8) -> produce must fail with 400
    bom = client.post("/api/boms", headers=admin_hdr, json={
        "finished_product_id": fg["id"], "quantity": 1,
        "components": [{"component_id": raw["id"], "quantity": 10}],
        "operations": []
    }).json()
    mo = client.post("/api/manufacturing-orders", headers=admin_hdr, json={
        "finished_product_id": fg["id"], "bom_id": bom["id"], "quantity": 1
    }).json()
    client.post(f"/api/manufacturing-orders/{mo['id']}/confirm", headers=admin_hdr)
    client.post(f"/api/manufacturing-orders/{mo['id']}/start", headers=admin_hdr)
    fail_prod = client.post(f"/api/manufacturing-orders/{mo['id']}/produce", headers=admin_hdr)
    assert fail_prod.status_code == 400
    assert "Insufficient component stock" in fail_prod.json()["detail"]
    # Stock must remain untouched after failure
    assert client.get(f"/api/products/{raw['id']}", headers=admin_hdr).json()["on_hand_qty"] == 8

    # Atomic sequences never collide even after deletion
    with SessionLocal() as db:
        r1 = sequence.next_ref(db, SalesOrder, "SO")
        r2 = sequence.next_ref(db, SalesOrder, "SO")
        assert r1 == "SO-000001"
        assert r2 == "SO-000002"
        db.commit()


def test_analytics_qc_and_invoicing_workflow(client):
    admin_hdr = _login(client, "adminuser", "Admin@123")
    raw = client.post("/api/products", headers=admin_hdr, json={
        "name": "Steel Leg", "sales_price": 200, "cost_price": 100, "on_hand_qty": 50
    }).json()
    fg = client.post("/api/products", headers=admin_hdr, json={
        "name": "Bench", "sales_price": 4000, "cost_price": 2000, "on_hand_qty": 5
    }).json()

    # Create + confirm + receive PO so analytics tracks purchase costs properly
    vendors = client.get("/api/vendors", headers=admin_hdr).json()
    po = client.post("/api/purchase-orders", headers=admin_hdr, json={
        "vendor_id": vendors[0]["id"],
        "lines": [{"product_id": raw["id"], "ordered_qty": 10, "cost_price": 100}],
    }).json()
    client.post(f"/api/purchase-orders/{po['id']}/confirm", headers=admin_hdr)
    client.post(f"/api/purchase-orders/{po['id']}/receive", headers=admin_hdr, json={"receipts": {}})

    # Create MO in Draft + In-Progress + Done
    bom = client.post("/api/boms", headers=admin_hdr, json={
        "finished_product_id": fg["id"], "quantity": 1,
        "components": [{"component_id": raw["id"], "quantity": 4}],
        "operations": []
    }).json()
    mo_done = client.post("/api/manufacturing-orders", headers=admin_hdr, json={
        "finished_product_id": fg["id"], "bom_id": bom["id"], "quantity": 1
    }).json()
    client.post(f"/api/manufacturing-orders/{mo_done['id']}/confirm", headers=admin_hdr)
    client.post(f"/api/manufacturing-orders/{mo_done['id']}/start", headers=admin_hdr)
    client.post(f"/api/manufacturing-orders/{mo_done['id']}/produce", headers=admin_hdr)

    mo_prog = client.post("/api/manufacturing-orders", headers=admin_hdr, json={
        "finished_product_id": fg["id"], "bom_id": bom["id"], "quantity": 1
    }).json()
    client.post(f"/api/manufacturing-orders/{mo_prog['id']}/confirm", headers=admin_hdr)
    client.post(f"/api/manufacturing-orders/{mo_prog['id']}/start", headers=admin_hdr)

    an = client.get("/api/analytics", headers=admin_hdr).json()
    assert an["purchase"]["received_orders"] == 1
    assert an["purchase"]["total_cost"] == 1000.0
    assert an["manufacturing"]["completed"] == 1
    assert an["manufacturing"]["in_progress"] == 1

    # Persisted Quality Control CRUD
    qc = client.post("/api/quality", headers=admin_hdr, json={
        "mo_id": mo_done["id"], "status": "Passed", "inspected_qty": 1, "defects_found": 0, "notes": "Clean"
    })
    assert qc.status_code == 201
    qc_id = qc.json()["id"]
    assert len(client.get("/api/quality", headers=admin_hdr).json()) == 1
    assert client.put(f"/api/quality/{qc_id}", headers=admin_hdr, json={"status": "Failed", "defects_found": 1}).status_code == 200
    assert client.delete(f"/api/quality/{qc_id}", headers=admin_hdr).status_code == 204

    # Persisted Invoicing + Partial Payments
    custs = client.get("/api/customers", headers=admin_hdr).json()
    so = client.post("/api/sales-orders", headers=admin_hdr, json={
        "customer_id": custs[0]["id"],
        "lines": [{"product_id": fg["id"], "ordered_qty": 1, "sales_price": 1000}],
    }).json()
    client.post(f"/api/sales-orders/{so['id']}/confirm", headers=admin_hdr)

    inv = client.post("/api/invoices/from-order", headers=admin_hdr, json={
        "sales_order_id": so["id"], "tax_rate": 18.0, "due_days": 30
    })
    assert inv.status_code == 201
    inv_data = inv.json()
    assert inv_data["total_amount"] == 1180.0

    # Overpayment rejected
    over = client.post(f"/api/invoices/{inv_data['id']}/payments", headers=admin_hdr, json={"amount": 2000})
    assert over.status_code == 400

    # Partial payment -> Partially Paid, final payment -> Paid
    p1 = client.post(f"/api/invoices/{inv_data['id']}/payments", headers=admin_hdr, json={"amount": 500, "method": "UPI"})
    assert p1.status_code == 201
    assert p1.json()["status"] == "Partially Paid"
    assert p1.json()["balance_due"] == 680.0

    p2 = client.post(f"/api/invoices/{inv_data['id']}/payments", headers=admin_hdr, json={"amount": 680, "method": "Bank Transfer"})
    assert p2.status_code == 201
    assert p2.json()["status"] == "Paid"
    assert p2.json()["balance_due"] == 0.0


def test_artisans_attendance_payroll_qc_rework_stages_and_ai_chat(client):
    admin_hdr = _login(client, "adminuser", "Admin@123")

    # Create cluster work center, raw material, craft product, BoM, and MO
    wc = client.post("/api/work-centers", headers=admin_hdr, json={
        "name": "Kanchipuram Loom Shed", "village_cluster": "Kanchipuram Handloom Cluster",
        "active_artisans": 4, "capacity_per_hour": 3.0,
    })
    assert wc.status_code == 201
    wc_id = wc.json()["id"]

    yarn = client.post("/api/products", headers=admin_hdr, json={
        "name": "Organic Cotton Yarn", "sales_price": 200, "cost_price": 100, "on_hand_qty": 100
    }).json()
    stole = client.post("/api/products", headers=admin_hdr, json={
        "name": "Natural-Dyed Cotton Stole", "sales_price": 1650, "cost_price": 900, "on_hand_qty": 0
    }).json()
    bom = client.post("/api/boms", headers=admin_hdr, json={
        "finished_product_id": stole["id"], "quantity": 1,
        "components": [{"component_id": yarn["id"], "quantity": 2}],
        "operations": [{"name": "Pit-Loom Weaving", "work_center_id": wc_id, "duration_minutes": 90}],
    }).json()
    mo = client.post("/api/manufacturing-orders", headers=admin_hdr, json={
        "finished_product_id": stole["id"], "bom_id": bom["id"], "quantity": 4
    }).json()
    client.post(f"/api/manufacturing-orders/{mo['id']}/confirm", headers=admin_hdr)

    # Create Artisan (Hybrid wage: daily=400, piece=100)
    art = client.post("/api/artisans", headers=admin_hdr, json={
        "name": "Kavitha Devi", "phone": "+91 9443011001",
        "village_cluster": "Kanchipuram Handloom Cluster", "work_center_id": wc_id,
        "primary_skill": "Handloom Weaving", "wage_model": "Hybrid",
        "daily_rate": 400.0, "piece_rate_default": 100.0, "upi_id": "kavitha@okaxis",
    })
    assert art.status_code == 201
    art_id = art.json()["id"]

    # Stage-by-stage Work Order update assigning artisan
    wo_id = mo["work_orders"][0]["id"]
    st_up = client.post(f"/api/manufacturing-orders/{mo['id']}/work-orders/{wo_id}/status", headers=admin_hdr, json={
        "status": "In-Progress", "assigned_artisan_id": art_id
    })
    assert st_up.status_code == 200
    assert st_up.json()["status"] == "In-Progress"
    assert st_up.json()["work_orders"][0]["assigned_artisan"] == "Kavitha Devi"
    st_done = client.post(f"/api/manufacturing-orders/{mo['id']}/work-orders/{wo_id}/status", headers=admin_hdr, json={
        "status": "Done"
    })
    assert st_done.status_code == 200
    assert st_done.json()["work_orders"][0]["status"] == "Done"

    # Produce MO
    assert client.post(f"/api/manufacturing-orders/{mo['id']}/produce", headers=admin_hdr).status_code == 200

    # Attendance: 1 Present (1.0) + 1 Half-Day (0.5) = 1.5 days => base_wage = 600.0
    assert client.post("/api/artisans/attendance/bulk", headers=admin_hdr, json={
        "date": "2026-12-06",
        "records": [{"artisan_id": art_id, "shift": "Full Day", "status": "Present"}],
    }).status_code == 200
    assert client.post("/api/artisans/attendance/bulk", headers=admin_hdr, json={
        "date": "2026-12-07",
        "records": [{"artisan_id": art_id, "shift": "Half Day", "status": "Half-Day"}],
    }).status_code == 200

    # Work log: 5 units @ 100 = 500 piece_earnings, 1 defective unit => 50% * 100 = 50 deduction
    wl = client.post("/api/artisans/work-logs", headers=admin_hdr, json={
        "artisan_id": art_id, "mo_id": mo["id"], "work_order_id": wo_id,
        "work_date": "2026-12-07", "units_completed": 5, "defective_units": 1,
    })
    assert wl.status_code == 201

    # Calculate Payroll: 600 + 500 - 50 = 1050.0
    calc = client.post("/api/artisans/payouts/calculate", headers=admin_hdr, json={
        "period_start": "2026-12-01", "period_end": "2026-12-07", "artisan_id": art_id
    })
    assert calc.status_code == 201
    payout = calc.json()[0]
    assert payout["days_worked"] == 1.5
    assert payout["base_wage"] == 600.0
    assert payout["piece_earnings"] == 500.0
    assert payout["defect_deduction"] == 50.0
    assert payout["net_payable"] == 1050.0

    # Disburse payout
    paid = client.post(f"/api/artisans/payouts/{payout['id']}/pay", headers=admin_hdr, json={"payment_method": "UPI"})
    assert paid.status_code == 200
    assert paid.json()["status"] == "Paid"

    # Failed QC inspection -> metrics + 1-click Rework MO
    qc = client.post("/api/quality", headers=admin_hdr, json={
        "mo_id": mo["id"], "artisan_id": art_id, "batch_code": "BATCH-KANCHI-01",
        "status": "Failed", "defect_category": "Dye / Color Bleed",
        "rework_required": True, "inspected_qty": 4, "defects_found": 1,
        "notes": "Uneven indigo vat dip",
    })
    assert qc.status_code == 201
    qc_id = qc.json()["id"]

    metrics = client.get("/api/quality/metrics", headers=admin_hdr)
    assert metrics.status_code == 200
    assert metrics.json()["failed"] == 1
    assert metrics.json()["by_defect_category"][0]["category"] == "Dye / Color Bleed"

    rw = client.post(f"/api/quality/{qc_id}/create-rework-mo", headers=admin_hdr)
    assert rw.status_code == 201
    assert rw.json()["quantity"] == 1.0
    assert rw.json()["source"].startswith("QC:")

    # Live AI Chat & Artisan Insights
    art_ai = client.get("/api/ai/artisans", headers=admin_hdr)
    assert art_ai.status_code == 200
    assert art_ai.json()["summary"]["active_artisans"] == 1

    chat_wages = client.post("/api/ai/chat", headers=admin_hdr, json={
        "message": "Summarize today's cluster attendance & pending wages"
    })
    assert chat_wages.status_code == 200
    assert "Kanchipuram Handloom Cluster" in chat_wages.json()["reply"]

    chat_qc = client.post("/api/ai/chat", headers=admin_hdr, json={
        "message": "Which craft line has the highest defect rate?"
    })
    assert chat_qc.status_code == 200
    assert "Dye / Color Bleed" in chat_qc.json()["reply"]


def test_craft_passport_public_no_pii_and_ai_copilot_actions(client):
    from datetime import datetime, timezone
    from app.models.stock import StockLedger
    from app.models.audit import AuditLog

    admin_hdr = _login(client, "adminuser", "Admin@123")
    c1_hdr = _login(client, "custuser1", "Cust@1234")

    # Clusters, Vendor, Raw Material, Craft Product, BoM
    wc_busy = client.post("/api/work-centers", headers=admin_hdr, json={
        "name": "Kanchipuram Loom Shed A", "village_cluster": "Kanchipuram Handloom Cluster",
        "active_artisans": 2, "capacity_per_hour": 2.0,
    }).json()
    wc_idle = client.post("/api/work-centers", headers=admin_hdr, json={
        "name": "Kanchipuram Loom Shed B", "village_cluster": "Kanchipuram Handloom Reserve",
        "active_artisans": 2, "capacity_per_hour": 2.0,
    }).json()
    vendor = client.post("/api/vendors", headers=admin_hdr, json={
        "name": "Coimbatore Organic Mills", "lead_time_days": 5, "address": "Coimbatore, TN",
    }).json()
    yarn = client.post("/api/products", headers=admin_hdr, json={
        "name": "Organic Silk Yarn", "sales_price": 300, "cost_price": 150,
        "on_hand_qty": 2, "vendor_id": vendor["id"], "procurement_type": "Purchase",
    }).json()
    basket = client.post("/api/products", headers=admin_hdr, json={
        "name": "Woven Bamboo Basket", "sales_price": 1200, "cost_price": 600, "on_hand_qty": 1,
    }).json()
    bom = client.post("/api/boms", headers=admin_hdr, json={
        "finished_product_id": basket["id"], "quantity": 1,
        "components": [{"component_id": yarn["id"], "quantity": 1}],
        "operations": [{"name": "Handloom Weaving", "work_center_id": wc_busy["id"], "duration_minutes": 180}],
    }).json()

    # Artisans with sensitive PII (phone & UPI ID)
    meena = client.post("/api/artisans", headers=admin_hdr, json={
        "name": "Meena Devi", "phone": "+91 9876500111",
        "village_cluster": "Kanchipuram Handloom Cluster", "work_center_id": wc_busy["id"],
        "primary_skill": "Handloom Weaving", "wage_model": "Hybrid",
        "daily_rate": 450.0, "piece_rate_default": 90.0, "upi_id": "meenasecret@okicici",
    }).json()
    selvi = client.post("/api/artisans", headers=admin_hdr, json={
        "name": "Selvi R", "phone": "+91 9876500222",
        "village_cluster": "Kanchipuram Handloom Reserve", "work_center_id": wc_idle["id"],
        "primary_skill": "Handloom Weaving", "wage_model": "Hybrid",
        "daily_rate": 450.0, "piece_rate_default": 90.0, "upi_id": "selvi@okicici",
    }).json()

    # Create MO assigned to wc_busy (2 stages so wc_busy is overloaded) and mark Selvi present while Meena absent
    mo = client.post("/api/manufacturing-orders", headers=admin_hdr, json={
        "finished_product_id": basket["id"], "bom_id": bom["id"], "quantity": 2,
        "work_orders": [
            {"operation": "Warp Prep", "work_center_id": wc_busy["id"], "expected_duration": 180, "real_duration": 0},
            {"operation": "Final Weaving", "work_center_id": wc_busy["id"], "expected_duration": 180, "real_duration": 0},
        ],
    }).json()
    client.post(f"/api/manufacturing-orders/{mo['id']}/confirm", headers=admin_hdr)

    today_str = datetime.now(timezone.utc).date().isoformat()
    client.post("/api/artisans/attendance/bulk", headers=admin_hdr, json={
        "date": today_str,
        "records": [
            {"artisan_id": meena["id"], "shift": "Full Day", "status": "Absent"},
            {"artisan_id": selvi["id"], "shift": "Full Day", "status": "Present"},
        ],
    })

    # Passed & Failed QC batches -> Public Craft Passport (zero auth, zero PII)
    client.post("/api/quality", headers=admin_hdr, json={
        "mo_id": mo["id"], "artisan_id": meena["id"], "batch_code": "BATCH-FAIL-01",
        "status": "Failed", "defect_category": "Weave / Surface Flaw",
        "rework_required": True, "inspected_qty": 2, "defects_found": 1,
    })
    assert client.get("/api/public/passport/BATCH-FAIL-01").status_code == 404

    client.post("/api/quality", headers=admin_hdr, json={
        "mo_id": mo["id"], "artisan_id": meena["id"], "batch_code": "BATCH-PASS-01",
        "status": "Passed", "defect_category": "None",
        "rework_required": False, "inspected_qty": 10, "defects_found": 0,
    })
    passport = client.get("/api/public/passport/BATCH-PASS-01")
    assert passport.status_code == 200
    pdata = passport.json()
    assert pdata["passport_title"] == "SVANA Verified Craft Passport"
    assert pdata["product_name"] == "Woven Bamboo Basket"
    assert pdata["quality_score"] == 100.0
    assert pdata["fair_wage_certified"] is True
    assert pdata["raw_materials"][0]["name"] == "Organic Silk Yarn"
    assert pdata["artisans"][0]["first_name"] == "Meena"
    assert "9876500111" not in passport.text
    assert "meenasecret@okicici" not in passport.text
    assert "Devi" not in passport.text

    # Rebalance recommendation + 1-click Rebalance MO
    art_ai = client.get("/api/ai/artisans", headers=admin_hdr).json()
    recs = art_ai["rebalance_recommendations"]
    assert len(recs) >= 1
    assert recs[0]["mo_id"] == mo["id"]
    assert recs[0]["target_work_center_id"] == wc_idle["id"]

    reb = client.post("/api/ai/rebalance-mo", headers=admin_hdr, json={
        "mo_id": mo["id"], "target_work_center_id": wc_idle["id"], "reason": "Test rebalance"
    })
    assert reb.status_code == 200
    assert reb.json()["updated_work_orders"] == 2
    assert all(w["work_center_id"] == wc_idle["id"] for w in reb.json()["mo"]["work_orders"])
    with SessionLocal() as db:
        assert db.query(AuditLog).filter(AuditLog.record_ref == mo["reference"], AuditLog.field_changed == "work_center_id").first()

    # Seed outflow on yarn so EWMA runout_days < lead_time_days, then 1-click Auto-Draft PO
    with SessionLocal() as db:
        db.add(StockLedger(
            product_id=yarn["id"], qty_delta=-10.0, balance_after=2.0,
            source_type="MO", source_ref="MO-CONSUMP", note="Historical weaving usage",
        ))
        db.commit()

    assert client.post("/api/ai/auto-draft-po", headers=c1_hdr, json={}).status_code == 403
    draft_po = client.post("/api/ai/auto-draft-po", headers=admin_hdr, json={})
    assert draft_po.status_code == 201
    assert draft_po.json()["count"] >= 1
    created = draft_po.json()["created_pos"][0]
    assert created["status"] == "Draft"
    assert created["source"] == "AI:AutoDraft"
    assert created["vendor_id"] == vendor["id"]

    # Smart Field Note parser: work_log + attendance_bulk
    p_wl = client.post("/api/ai/parse-field-note", headers=admin_hdr, json={
        "note": "Meena Devi completed 12 woven baskets today, 1 defect"
    })
    assert p_wl.status_code == 200
    assert p_wl.json()["intent"] == "work_log"
    assert p_wl.json()["payload"]["artisan_id"] == meena["id"]
    assert p_wl.json()["payload"]["units_completed"] == 12.0
    assert p_wl.json()["payload"]["defective_units"] == 1.0
    assert p_wl.json()["payload"]["mo_id"] == mo["id"]

    p_att = client.post("/api/ai/parse-field-note", headers=admin_hdr, json={
        "note": "Mark all Kanchipuram weavers present today"
    })
    assert p_att.status_code == 200
    assert p_att.json()["intent"] == "attendance_bulk"
    assert p_att.json()["payload"]["status"] == "Present"
    assert len(p_att.json()["payload"]["records"]) == 2


