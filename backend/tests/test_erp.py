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


def test_health_checks_database(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"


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

    # Customer cannot view vendors, BoMs, or AI
    assert client.get("/api/vendors", headers=c1_hdr).status_code == 403
    assert client.get("/api/boms", headers=c1_hdr).status_code == 403
    assert client.get("/api/ai/forecast", headers=c1_hdr).status_code == 403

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
