import os
import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

TEST_DB_PATH = BACKEND_DIR / "test_shiv_erp.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["ENV"] = "development"

from app.main import app  # noqa: E402
from app.core.database import Base, engine, SessionLocal  # noqa: E402
from app.core.permissions import build_permission_cache  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models.rbac import Role, Permission, RolePermission  # noqa: E402
from app.models.user import User  # noqa: E402
from app.models.partners import Customer, Vendor  # noqa: E402


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    with SessionLocal() as db:
        modules = ["Sales", "Purchase", "Manufacturing", "Product", "Inventory", "Reports", "Analytics", "AuditLogs"]
        actions = ["view", "create", "edit", "delete", "approve"]
        perms = {}
        for m in modules:
            for a in actions:
                p = Permission(module=m, action=a)
                db.add(p)
                db.flush()
                perms[f"{m}:{a}"] = p

        r_admin = Role(name="System Administrator")
        r_normal = Role(name="Normal User")
        r_customer = Role(name="Customer")
        r_sales = Role(name="Sales Administrator")
        db.add_all([r_admin, r_normal, r_customer, r_sales])
        db.flush()

        for p in perms.values():
            db.add(RolePermission(role_id=r_admin.id, permission_id=p.id))
        for k in ("Sales:view", "Purchase:view", "Manufacturing:view", "Product:view", "Inventory:view"):
            db.add(RolePermission(role_id=r_normal.id, permission_id=perms[k].id))
        for k in ("Sales:view", "Sales:create", "Product:view"):
            db.add(RolePermission(role_id=r_customer.id, permission_id=perms[k].id))
        for k in ("Sales:view", "Sales:create", "Sales:edit", "Sales:delete", "Sales:approve",
                  "Product:view", "Purchase:view", "Manufacturing:view", "Inventory:view",
                  "Reports:view", "Analytics:view"):
            db.add(RolePermission(role_id=r_sales.id, permission_id=perms[k].id))

        admin = User(name="Admin User", login_id="adminuser", email="admin@test.local",
                     password_hash=hash_password("Admin@123"), role="System Administrator", status="Active")
        staff = User(name="Staff User", login_id="normaluser", email="staff@test.local",
                     password_hash=hash_password("User@1234"), role="Normal User", status="Active")
        cust1_u = User(name="Alice One", login_id="custuser1", email="alice@test.local",
                       password_hash=hash_password("Cust@1234"), role="Customer", status="Active")
        cust2_u = User(name="Bob Two", login_id="custuser2", email="bob@test.local",
                       password_hash=hash_password("Cust@1234"), role="Customer", status="Active")
        db.add_all([admin, staff, cust1_u, cust2_u])
        db.flush()

        db.add(Customer(name="Alice One", email="alice@test.local", user_id=cust1_u.id))
        db.add(Customer(name="Bob Two", email="bob@test.local", user_id=cust2_u.id))
        db.add(Vendor(name="Timber Vendor", email="timber@vendor.local", lead_time_days=5))
        db.commit()
        build_permission_cache(db)

    with TestClient(app) as tc:
        yield tc

    engine.dispose()
    if TEST_DB_PATH.exists():
        TEST_DB_PATH.unlink()
