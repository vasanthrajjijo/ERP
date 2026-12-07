r"""Seed a rich, demo-ready dataset for Kottravai Rural Artisan Cluster ERP.

Run:  python seed.py   (or  .\.venv\Scripts\python.exe seed.py  on Windows)
Creates RBAC roles/permissions, users, village artisan clusters, raw materials,
craft products, BoMs, suppliers, wholesale/retail buyers, orders, 14 days of
artisan attendance/work-logs/payouts, and persisted quality inspections.
"""
from datetime import datetime, timezone, timedelta
from app.core.database import Base, engine, SessionLocal
import app.models  # noqa
from app.models.user import User
from app.models.partners import Customer, Vendor
from app.models.product import Product
from app.models.bom import WorkCenter, BillOfMaterial, BomComponent, BomOperation
from app.models.enums import ProcurementType, SOStatus
from app.models.rbac import Role, Permission, RolePermission
from app.core.security import hash_password
from app.services import sequence
from app.services import sales as sales_svc, purchase as po_svc, manufacturing as mo_svc
from app.models.sales import SalesOrder, SaleOrderLine
from app.models.purchase import PurchaseOrder, PurchaseOrderLine
from app.models.manufacturing import ManufacturingOrder
from app.models.stock import StockLedger
from app.models.quality import QualityInspection
from app.models.invoice import Invoice, Payment
from app.models.artisan import Artisan, ArtisanAttendance, ArtisanWorkLog, ArtisanPayout


def reset():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def run():
    reset()
    db = SessionLocal()

    # ── RBAC ────────────────────────────────────────────────────────────────
    MODULES = ["Sales", "Purchase", "Manufacturing", "Product", "Inventory", "Reports", "Analytics", "AuditLogs", "Artisans"]
    ACTIONS = ["view", "create", "edit", "delete", "approve"]

    role_sysadmin  = Role(name="System Administrator",        description="Full system access")
    role_sales_adm = Role(name="Sales Administrator",         description="Buyer & order operations")
    role_purch_adm = Role(name="Purchase Administrator",      description="Raw material procurement")
    role_mfg_adm   = Role(name="Manufacturing Administrator", description="Cluster production, QC & artisans")
    role_inv_mgr   = Role(name="Inventory Manager",           description="Cluster store & stock management")
    role_owner     = Role(name="Business Owner",              description="Executive overview + analytics")
    role_normal    = Role(name="Normal User",                 description="Internal staff read-only access")
    role_customer  = Role(name="Customer",                    description="External buyer portal")
    db.add_all([role_sysadmin, role_sales_adm, role_purch_adm, role_mfg_adm,
                role_inv_mgr, role_owner, role_normal, role_customer])
    db.flush()

    all_perms = []
    for mod in MODULES:
        for act in ACTIONS:
            p = Permission(module=mod, action=act)
            db.add(p); all_perms.append(p)
    db.flush()
    perm_map = {f"{p.module}:{p.action}": p for p in all_perms}

    def grant(role, *keys):
        for key in keys:
            if key in perm_map:
                db.add(RolePermission(role_id=role.id, permission_id=perm_map[key].id))

    for p in all_perms:
        db.add(RolePermission(role_id=role_sysadmin.id, permission_id=p.id))
    grant(role_sales_adm, "Sales:view","Sales:create","Sales:edit","Sales:delete","Sales:approve",
          "Product:view","Purchase:view","Manufacturing:view","Inventory:view",
          "Reports:view","Analytics:view","AuditLogs:view")
    grant(role_purch_adm, "Purchase:view","Purchase:create","Purchase:edit","Purchase:delete","Purchase:approve",
          "Product:view","Sales:view","Manufacturing:view","Inventory:view","Reports:view","Analytics:view")
    grant(role_mfg_adm, "Manufacturing:view","Manufacturing:create","Manufacturing:edit","Manufacturing:delete","Manufacturing:approve",
          "Artisans:view","Artisans:create","Artisans:edit","Artisans:delete","Artisans:approve",
          "Product:view","Product:create","Product:edit","Inventory:view","Inventory:create","Inventory:edit",
          "Sales:view","Purchase:view","Reports:view","Analytics:view")
    grant(role_inv_mgr, "Inventory:view","Inventory:create","Inventory:edit","Inventory:delete","Inventory:approve",
          "Product:view","Product:create","Product:edit","Artisans:view",
          "Purchase:view","Purchase:create","Manufacturing:view","Reports:view","Analytics:view")
    grant(role_owner, "Sales:view","Purchase:view","Manufacturing:view","Product:view","Artisans:view",
          "Inventory:view","Reports:view","Analytics:view","AuditLogs:view")
    grant(role_normal, "Sales:view","Purchase:view","Manufacturing:view","Product:view","Inventory:view","Artisans:view")
    grant(role_customer, "Sales:view","Sales:create","Product:view")
    db.flush()

    # ── Users ────────────────────────────────────────────────────────────────
    users = [
        User(name="Ananya Sundaram", login_id="adminuser",    email="admin@kottravai.in",
             password_hash=hash_password("Admin@123"),    role="System Administrator",
             position="Cluster Director",     department="Administration",
             address="Tirunelveli, Tamil Nadu 627001", mobile="+91 9800000000", status="Active"),
        User(name="Ravi Jadeja",     login_id="salesuser",    email="sales@kottravai.in",
             password_hash=hash_password("Sales@123"),    role="Sales Administrator",
             position="B2B Buyer Lead",       department="Sales",          status="Active"),
        User(name="Vijay Sharma",    login_id="purchaseuser", email="purchase@kottravai.in",
             password_hash=hash_password("Buyer@123"),    role="Purchase Administrator",
             position="Material Sourcing",    department="Procurement",    status="Active"),
        User(name="Nisarg Verma",    login_id="mfguser01",   email="mfg@kottravai.in",
             password_hash=hash_password("Mfg@1234"),     role="Manufacturing Administrator",
             position="Cluster Coordinator",  department="Production",     status="Active"),
        User(name="Priya Sinha",     login_id="invmgr01",    email="inventory@kottravai.in",
             password_hash=hash_password("Inv@12345"),    role="Inventory Manager",
             position="Store Keeper",         department="Cluster Store",  status="Active"),
        User(name="Kavitha Natarajan", login_id="owner01",   email="owner@kottravai.in",
             password_hash=hash_password("Owner@123"),    role="Business Owner",
             position="SHG Federation Head",  department="Executive",      status="Active"),
        User(name="Aryan Kapoor",    login_id="normaluser",  email="user@kottravai.in",
             password_hash=hash_password("User@1234"),    role="Normal User",
             position="Field Coordinator",    department="Operations",     status="Active"),
        User(name="Meera Patel",     login_id="customer01",  email="buyer@kottravai.in",
             password_hash=hash_password("Cust@1234"),    role="Customer",
             position="Buyer",                department="External",       status="Active"),
    ]
    db.add_all(users); db.flush()
    admin = users[0]
    customer_user = users[-1]

    # ── Village Craft Work Centers ───────────────────────────────────────────
    wc_loom   = WorkCenter(name="Kanchipuram Handloom Shed",  village_cluster="Kanchipuram Handloom Cluster", active_artisans=6, capacity_per_hour=3)
    wc_bamboo = WorkCenter(name="Erode Bamboo & Cane Guild",  village_cluster="Erode Bamboo & Cane SHG",      active_artisans=4, capacity_per_hour=2)
    wc_clay   = WorkCenter(name="Karigiri Terracotta Kiln",   village_cluster="Karigiri Terracotta Guild",    active_artisans=4, capacity_per_hour=3)
    wc_dye    = WorkCenter(name="Madurai Natural Dye Vat",    village_cluster="Madurai Natural Dye Unit",     active_artisans=3, capacity_per_hour=4)
    wc_pack   = WorkCenter(name="Cluster Finishing & Packing",village_cluster="Kanchipuram Handloom Cluster", active_artisans=3, capacity_per_hour=6)
    db.add_all([wc_loom, wc_bamboo, wc_clay, wc_dye, wc_pack]); db.flush()

    # ── Artisans (Rural Workforce) ───────────────────────────────────────────
    artisan_specs = [
        ("Kavitha Devi",       "+91 9443011001", "Kanchipuram Handloom Cluster", wc_loom.id,   "Handloom Weaving",    "Hybrid",     450,  95, "kavitha@okaxis"),
        ("Murugan S.",         "+91 9443011002", "Kanchipuram Handloom Cluster", wc_loom.id,   "Handloom Weaving",    "Piece-Rate", 0,   140, "murugan@okicici"),
        ("Lakshmi Narayanan",  "+91 9443011003", "Erode Bamboo & Cane SHG",      wc_bamboo.id, "Bamboo & Cane Craft", "Hybrid",     420,  85, "lakshmi@oksbi"),
        ("Selvamani K.",       "+91 9443011004", "Erode Bamboo & Cane SHG",      wc_bamboo.id, "Bamboo & Cane Craft", "Daily",      500,   0, "selvamani@okaxis"),
        ("Radha Krishnan",     "+91 9443011005", "Karigiri Terracotta Guild",    wc_clay.id,   "Terracotta Pottery",  "Hybrid",     430,  70, "radha@okhdfc"),
        ("Anbuchelvan R.",     "+91 9443011006", "Karigiri Terracotta Guild",    wc_clay.id,   "Terracotta Pottery",  "Piece-Rate", 0,   110, "anbu@okicici"),
        ("Muthulakshmi P.",    "+91 9443011007", "Madurai Natural Dye Unit",     wc_dye.id,    "Natural Dyeing",      "Hybrid",     440,  75, "muthu@oksbi"),
        ("Karthikeyan V.",     "+91 9443011008", "Kanchipuram Handloom Cluster", wc_pack.id,   "Finishing & QC",      "Daily",      480,   0, "karthik@okaxis"),
    ]
    artisans = []
    for name, phone, cl, wcid, skill, wm, dr, pr, upi in artisan_specs:
        a = Artisan(
            code=sequence.next_ref(db, Artisan, "ART"),
            name=name, phone=phone, village_cluster=cl, work_center_id=wcid,
            primary_skill=skill, wage_model=wm, daily_rate=dr, piece_rate_default=pr,
            upi_id=upi, status="Active",
        )
        db.add(a)
        artisans.append(a)
    db.flush()

    # ── Raw Material Suppliers (Vendors) ─────────────────────────────────────
    v_yarn   = Vendor(name="Coimbatore Organic Spinners",  email="supply@cbeorganics.in",  phone="+91 9842211001", address="Pollachi, Tamil Nadu",      lead_time_days=4)
    v_dye    = Vendor(name="Tindivanam Indigo Farms",      email="sales@indigofarms.in",   phone="+91 9842211002", address="Villupuram, Tamil Nadu",    lead_time_days=5)
    v_bamboo = Vendor(name="Nilgiris Bamboo Cooperative",  email="orders@nilgiribamboo.in",phone="+91 9842211003", address="Gudalur, Tamil Nadu",       lead_time_days=7)
    v_clay   = Vendor(name="Vellore Natural Clay Depot",   email="clay@vellorepottery.in", phone="+91 9842211004", address="Katpadi, Tamil Nadu",       lead_time_days=3)
    v_finish = Vendor(name="Kodaikanal Beeswax Guild",     email="wax@kodaiherbals.in",    phone="+91 9842211005", address="Dindigul, Tamil Nadu",      lead_time_days=6)
    db.add_all([v_yarn, v_dye, v_bamboo, v_clay, v_finish]); db.flush()

    # ── Buyers (Customers) ───────────────────────────────────────────────────
    c1 = Customer(name="Fabindia Craft Sourcing",    email="buying@fabindia.in",   phone="+91 9810011001", address="Vasant Kunj, New Delhi 110070")
    c2 = Customer(name="Good Earth Home",            email="orders@goodearth.in",  phone="+91 9820022002", address="Lower Parel, Mumbai 400013")
    c3 = Customer(name="Jaypore Artisanal Retail",   email="supply@jaypore.com",   phone="+91 9811033003", address="Okhla Phase III, New Delhi 110020")
    c4 = Customer(name="GoCoop Weaver Collective",   email="orders@gocoop.com",    phone="+91 9845044004", address="Indiranagar, Bengaluru 560038")
    c5 = Customer(name="Amrapali Heritage Boutique", email="sourcing@amrapali.in", phone="+91 9829055005", address="MI Road, Jaipur 302001")
    c6 = Customer(name="Taj Khazana",                email="khazana@tajhotels.com",phone="+91 9820066006", address="Apollo Bunder, Mumbai 400001")
    c7 = Customer(name=customer_user.name,           email=customer_user.email,    phone="+91 9890077007", address="Adyar, Chennai 600020", user_id=customer_user.id)
    db.add_all([c1, c2, c3, c4, c5, c6, c7]); db.flush()

    def product(name, sp, cp, qty, unit="Units", **kw):
        p = Product(reference=sequence.next_ref(db, Product, "PROD"),
                    name=name, sales_price=sp, cost_price=cp, on_hand_qty=qty,
                    unit=unit, photo=None, **kw)
        db.add(p); db.flush()
        if qty:
            db.add(StockLedger(product_id=p.id, qty_delta=qty, balance_after=qty,
                               source_type="opening", note="Opening cluster stock"))
        return p

    # ── Raw Materials ────────────────────────────────────────────────────────
    cotton_yarn = product("Organic Cotton Yarn (Hank)",      180, 120, 260, unit="Hanks", vendor_id=v_yarn.id)
    indigo_cake = product("Natural Indigo Cake (1kg)",       420, 290,  75, unit="Kg",    vendor_id=v_dye.id)
    bamboo_pole = product("Seasoned Bamboo Poles",           140,  85, 220, unit="Poles", vendor_id=v_bamboo.id)
    terra_clay  = product("Refined Terracotta Clay (10kg)",  160,  95, 190, unit="Packs", vendor_id=v_clay.id)
    beeswax     = product("Beeswax & Herbal Polish",         260, 175,  90, unit="Tins",  vendor_id=v_finish.id)
    jute_twine  = product("Natural Jute Twine (Roll)",        90,  55, 320, unit="Rolls", vendor_id=v_yarn.id)

    # ── Finished Craft Products ──────────────────────────────────────────────
    korai_mat   = product("Handwoven Korai Silk Mat",         2800, 1650, 12, procure_on_demand=True, procurement_type=ProcurementType.manufacturing.value)
    cane_lamp   = product("Erode Cane Pendant Lamp",          2200, 1280, 16, procure_on_demand=True, procurement_type=ProcurementType.manufacturing.value)
    terra_jug   = product("Karigiri Terracotta Water Jug",    1350,  760, 20, procure_on_demand=True, procurement_type=ProcurementType.manufacturing.value)
    cotton_stole= product("Natural-Dyed Cotton Stole",        1650,  920, 25, procure_on_demand=True, procurement_type=ProcurementType.manufacturing.value)
    bamboo_wall = product("Handloom Bamboo Wall Hanging",     1950, 1100,  9, procure_on_demand=True, procurement_type=ProcurementType.manufacturing.value)
    spice_jars  = product("Artisan Clay Spice Jar Set",       1450,  820, 14, procure_on_demand=True, procurement_type=ProcurementType.manufacturing.value)
    indigo_cush = product("Indigo Block-Print Cushion Cover",  950,  520, 30, procure_on_demand=True, procurement_type=ProcurementType.purchase.value, vendor_id=v_yarn.id)
    cane_basket = product("Woven Cane Picnic Basket",         2600, 1520,  6, procure_on_demand=True, procurement_type=ProcurementType.manufacturing.value)
    db.commit()

    # ── Craft Bills of Materials ─────────────────────────────────────────────
    def make_bom(product_obj, qty, components, operations):
        b = BillOfMaterial(reference=sequence.next_ref(db, BillOfMaterial, "BOM"),
                           finished_product_id=product_obj.id, quantity=qty)
        b.components = [BomComponent(component_id=c, quantity=q) for c, q in components]
        b.operations = [BomOperation(name=n, work_center_id=w, duration_minutes=d)
                        for n, w, d in operations]
        db.add(b); db.flush()
        product_obj.bom_id = b.id
        return b

    make_bom(korai_mat, 1,
             [(cotton_yarn.id, 4), (indigo_cake.id, 1), (jute_twine.id, 2)],
             [("Natural Dyeing", wc_dye.id, 60), ("Korai Handloom Weaving", wc_loom.id, 150), ("Edge Binding & QC", wc_pack.id, 30)])

    make_bom(cane_lamp, 1,
             [(bamboo_pole.id, 3), (jute_twine.id, 2), (beeswax.id, 1)],
             [("Bamboo Splitting & Curing", wc_bamboo.id, 60), ("Cane Frame Weaving", wc_bamboo.id, 120), ("Beeswax Finish", wc_pack.id, 30)])

    make_bom(terra_jug, 1,
             [(terra_clay.id, 2), (beeswax.id, 1)],
             [("Wheel Throwing & Shaping", wc_clay.id, 45), ("Kiln Firing", wc_clay.id, 120), ("Burnishing & Pack", wc_pack.id, 20)])

    make_bom(cotton_stole, 1,
             [(cotton_yarn.id, 3), (indigo_cake.id, 1)],
             [("Indigo Vat Dyeing", wc_dye.id, 50), ("Pit-Loom Weaving", wc_loom.id, 110), ("Tassel Finishing", wc_pack.id, 25)])

    make_bom(bamboo_wall, 1,
             [(bamboo_pole.id, 2), (cotton_yarn.id, 2), (jute_twine.id, 1)],
             [("Bamboo Strip Prep", wc_bamboo.id, 45), ("Weft Interlacing", wc_loom.id, 90), ("Quality & Pack", wc_pack.id, 20)])

    make_bom(spice_jars, 1,
             [(terra_clay.id, 3), (beeswax.id, 1)],
             [("Clay Moulding", wc_clay.id, 60), ("Kiln Firing", wc_clay.id, 100), ("Cushion Packing", wc_pack.id, 25)])

    make_bom(cane_basket, 1,
             [(bamboo_pole.id, 4), (jute_twine.id, 3), (beeswax.id, 1)],
             [("Rib Framing", wc_bamboo.id, 75), ("Basket Weaving", wc_bamboo.id, 140), ("Herbal Polish", wc_pack.id, 30)])
    db.commit()

    # ── Purchase Orders ──────────────────────────────────────────────────────
    def make_po(vendor, lines, receive=True, responsible=None):
        po = PurchaseOrder(reference=sequence.next_ref(db, PurchaseOrder, "PO"),
                           vendor_id=vendor.id, vendor_address=vendor.address,
                           responsible_id=(responsible or users[2]).id, status="Draft")
        for prod, qty, cost in lines:
            po.lines.append(PurchaseOrderLine(product_id=prod.id, ordered_qty=qty, cost_price=cost))
        db.add(po); db.flush()
        po_svc.confirm(db, po, user=admin); db.commit()
        if receive:
            po_svc.receive(db, po, user=admin); db.commit()
        return po

    make_po(v_yarn,   [(cotton_yarn, 120, 118), (jute_twine, 150, 52)])
    make_po(v_dye,    [(indigo_cake, 40, 285)])
    make_po(v_bamboo, [(bamboo_pole, 100, 82)])
    make_po(v_clay,   [(terra_clay, 90, 92)])
    make_po(v_finish, [(beeswax, 40, 170)])
    make_po(v_yarn,   [(indigo_cush, 20, 510)])
    # Open POs
    make_po(v_bamboo, [(bamboo_pole, 80, 84)], receive=False)
    make_po(v_dye,    [(indigo_cake, 30, 290)], receive=False)

    # ── Sales Orders ─────────────────────────────────────────────────────────
    def make_so(customer, lines, deliver=True, salesperson=None):
        so = SalesOrder(reference=sequence.next_ref(db, SalesOrder, "SO"),
                        customer_id=customer.id, customer_address=customer.address,
                        salesperson_id=(salesperson or users[1]).id, status=SOStatus.pending.value)
        for prod, qty, price in lines:
            so.lines.append(SaleOrderLine(product_id=prod.id, ordered_qty=qty, sales_price=price))
        db.add(so); db.flush()
        sales_svc.process_customer_order(db, so, user=admin); db.commit()
        if deliver:
            sales_svc.deliver(db, so, user=admin); db.commit()
        return so

    make_so(c1, [(korai_mat, 4, 2800), (cotton_stole, 10, 1650)])
    make_so(c2, [(cane_lamp, 6, 2200), (terra_jug, 8, 1350)])
    make_so(c3, [(indigo_cush, 15, 950), (spice_jars, 5, 1450)])
    make_so(c4, [(cotton_stole, 8, 1650), (bamboo_wall, 4, 1950)])
    make_so(c5, [(cane_basket, 3, 2600), (korai_mat, 3, 2800)])
    make_so(c6, [(terra_jug, 6, 1350), (cane_lamp, 4, 2200)])
    # Pending / MTO-triggered SOs
    make_so(c1, [(cane_basket, 4, 2600), (bamboo_wall, 3, 1950)], deliver=False)
    make_so(c3, [(korai_mat, 6, 2800), (spice_jars, 5, 1450)], deliver=False)
    make_so(c7, [(cotton_stole, 2, 1650), (terra_jug, 2, 1350)], deliver=False)

    # ── Manufacturing Orders ─────────────────────────────────────────────────
    def make_mo(prod, qty, done=True, assignee=None):
        mo = mo_svc.build_mo_from_bom(db, finished_product=prod,
                                      bom_id=prod.bom_id, quantity=qty,
                                      assignee_id=(assignee or users[3]).id)
        db.add(mo); db.flush()
        from app.services import audit as audit_svc
        audit_svc.log(db, module="Manufacturing", record_type="Manufacturing Order",
                      record_ref=mo.reference, action="Created", new=prod.name, user=admin)
        db.commit()
        mo_svc.confirm(db, mo, user=admin); db.commit()
        if done:
            mo_svc.start(db, mo, user=admin); db.commit()
            mo_svc.produce(db, mo, user=admin); db.commit()
        return mo

    mo1 = make_mo(korai_mat, 6)
    mo2 = make_mo(cane_lamp, 8)
    mo3 = make_mo(terra_jug, 10)
    mo4 = make_mo(cotton_stole, 12)
    mo5 = make_mo(spice_jars, 6)
    make_mo(cane_basket, 4, done=False)
    make_mo(bamboo_wall, 5, done=False)

    # ── Artisan Attendance (14 days), Work Logs & Wage Payouts ───────────────
    today = datetime.now(timezone.utc).date()
    for d_off in range(13, -1, -1):
        day = today - timedelta(days=d_off)
        for idx, art in enumerate(artisans):
            # Realistic attendance: mostly Present, occasional Half-Day / Absent
            if (d_off + idx) % 11 == 0:
                st, sh = "Absent", "Full Day"
            elif (d_off + idx) % 7 == 0:
                st, sh = "Half-Day", "Half Day"
            else:
                st, sh = "Present", "Full Day"
            db.add(ArtisanAttendance(
                artisan_id=art.id, date=day, shift=sh, status=st,
                check_in_at=datetime.now(timezone.utc) if st != "Absent" else None,
            ))
    db.flush()

    done_mos = [mo1, mo2, mo3, mo4, mo5]
    for idx, art in enumerate(artisans):
        mo_ref = done_mos[idx % len(done_mos)]
        units = 8.0 + (idx % 4) * 3.0
        defects = 1.0 if idx in (1, 5) else 0.0
        db.add(ArtisanWorkLog(
            artisan_id=art.id,
            mo_id=mo_ref.id,
            work_order_id=mo_ref.work_orders[0].id if mo_ref.work_orders else None,
            work_date=today - timedelta(days=(idx % 5) + 1),
            units_completed=units,
            defective_units=defects,
            piece_rate_applied=art.piece_rate_default or 60.0,
            notes="Cluster batch craft output",
        ))
    db.flush()

    p_start = today - timedelta(days=13)
    for idx, art in enumerate(artisans):
        atts = db.query(ArtisanAttendance).filter(
            ArtisanAttendance.artisan_id == art.id,
            ArtisanAttendance.date >= p_start,
            ArtisanAttendance.date <= today,
        ).all()
        days_w = sum(1.0 if a.status == "Present" else (0.5 if a.status == "Half-Day" else 0.0) for a in atts)
        logs = db.query(ArtisanWorkLog).filter(ArtisanWorkLog.artisan_id == art.id).all()
        u_prod = sum(l.units_completed for l in logs)
        d_cnt = sum(l.defective_units for l in logs)
        base_w = round(days_w * art.daily_rate, 2) if art.wage_model in ("Daily", "Hybrid") else 0.0
        piece_w = round(sum(l.units_completed * l.piece_rate_applied for l in logs), 2) if art.wage_model in ("Piece-Rate", "Hybrid") else 0.0
        ded = round(sum(l.defective_units * (l.piece_rate_applied * 0.5) for l in logs), 2)
        net = round(max(0.0, base_w + piece_w - ded), 2)
        is_paid = idx < 4
        db.add(ArtisanPayout(
            reference=sequence.next_ref(db, ArtisanPayout, "PAY"),
            artisan_id=art.id, period_start=p_start, period_end=today,
            days_worked=days_w, units_produced=u_prod, defective_units=d_cnt,
            base_wage=base_w, piece_earnings=piece_w, defect_deduction=ded, net_payable=net,
            status="Paid" if is_paid else "Approved",
            payment_method="UPI" if idx % 2 == 0 else "Bank Transfer",
            paid_at=datetime.now(timezone.utc) if is_paid else None,
        ))
    db.commit()

    # ── Persisted Quality Inspections ────────────────────────────────────────
    qc_specs = [
        (mo1, artisans[0], "Passed", "None",                 False, 6, 0, "Uniform indigo border & tight korai weave"),
        (mo2, artisans[2], "Passed", "None",                 False, 8, 0, "Cane joints smooth; beeswax coat even"),
        (mo3, artisans[4], "Failed", "Structural Crack",     True, 10, 2, "2 jugs developed hairline rim crack in kiln"),
        (mo4, artisans[6], "Failed", "Dye / Color Bleed",    True, 12, 1, "1 stole batch showed indigo bleed on edge"),
        (mo5, artisans[5], "Pending","None",                 False, 6, 0, "Awaiting glaze & lid fit inspection"),
    ]
    for m, art, st, cat, rw, iq, df, note in qc_specs:
        db.add(QualityInspection(
            reference=sequence.next_ref(db, QualityInspection, "QC"),
            mo_id=m.id, product_id=m.finished_product_id,
            inspector_id=users[3].id, artisan_id=art.id,
            batch_code=f"BATCH-{m.reference}",
            status=st, defect_category=cat, rework_required=rw,
            inspected_qty=iq, defects_found=df, notes=note,
        ))
    db.commit()

    # ── Persisted Invoices & Payments ────────────────────────────────────────
    delivered_sos = db.query(SalesOrder).filter(SalesOrder.status == SOStatus.delivered.value).all()
    for idx, dso in enumerate(delivered_sos[:4]):
        sub = round(dso.total, 2)
        tax = round(sub * 0.12, 2)  # 12% craft GST
        tot = round(sub + tax, 2)
        paid = tot if idx < 2 else (round(tot * 0.5, 2) if idx == 2 else 0.0)
        st = "Paid" if idx < 2 else ("Partially Paid" if idx == 2 else "Issued")
        inv = Invoice(
            reference=sequence.next_ref(db, Invoice, "INV"),
            invoice_type="Receivable", sales_order_id=dso.id, customer_id=dso.customer_id,
            subtotal=sub, tax_rate=12.0, tax_amount=tax, total_amount=tot, paid_amount=paid,
            due_date=datetime.now(timezone.utc) + timedelta(days=15 if idx >= 2 else -5),
            status=st,
        )
        db.add(inv); db.flush()
        if paid > 0:
            db.add(Payment(invoice_id=inv.id, amount=paid, method="Bank Transfer",
                           reference=f"UTR-{1000 + idx}", recorded_by_id=admin.id))
    received_pos = db.query(PurchaseOrder).filter(PurchaseOrder.status == "Fully Received").all()
    for idx, rpo in enumerate(received_pos[:2]):
        sub = round(rpo.total, 2)
        tax = round(sub * 0.12, 2)
        tot = round(sub + tax, 2)
        paid = tot if idx == 0 else 0.0
        bill = Invoice(
            reference=sequence.next_ref(db, Invoice, "BILL"),
            invoice_type="Payable", purchase_order_id=rpo.id, vendor_id=rpo.vendor_id,
            subtotal=sub, tax_rate=12.0, tax_amount=tax, total_amount=tot, paid_amount=paid,
            due_date=datetime.now(timezone.utc) + timedelta(days=20),
            status="Paid" if idx == 0 else "Issued",
        )
        db.add(bill); db.flush()
        if paid > 0:
            db.add(Payment(invoice_id=bill.id, amount=paid, method="NEFT",
                           reference=f"PAY-{2000 + idx}", recorded_by_id=admin.id))
    db.commit()

    # ── Backdate ledger for AI velocity signal ───────────────────────────────
    all_products = [cotton_yarn, indigo_cake, bamboo_pole, terra_clay,
                    korai_mat, cane_lamp, terra_jug, cotton_stole]
    for prod in all_products:
        bal = prod.on_hand_qty
        for d in range(3, 28, 4):
            delta = -3
            bal += delta
            db.add(StockLedger(product_id=prod.id, qty_delta=delta, balance_after=bal,
                               source_type="SO", note="historical cluster outflow",
                               created_at=datetime.now(timezone.utc) - timedelta(days=d)))
    db.commit()

    # ── Build AI insights & Permission Cache ─────────────────────────────────
    from app.ai import engine as ai_engine
    ai_engine.regenerate(db)

    from app.core.permissions import build_permission_cache
    build_permission_cache(db)

    print("Seed complete - Kottravai Rural Artisan Cluster ERP")
    print("  Artisans: 8 across 4 clusters  |  Products/Materials: 14")
    print("  QC Inspections: 5  |  Invoices/Bills: 6")
    db.close()


if __name__ == "__main__":
    run()
