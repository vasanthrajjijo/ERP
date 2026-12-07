<div align="center">

# Shiv Furniture Works — Enterprise Resource Planning (ERP)

**From Demand to Delivery — Unified Manufacturing, Supply Chain, Inventory, Invoicing & Deterministic AI Operations**

[![FastAPI](https://img.shields.io/badge/FastAPI-0.138-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-18.3-61DAFB?style=for-the-badge&logo=react&logoColor=111111)](https://react.dev/)
[![Vite](https://img.shields.io/badge/Vite-6.0-646CFF?style=for-the-badge&logo=vite&logoColor=white)](https://vite.dev/)
[![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-D71F00?style=for-the-badge&logo=sqlalchemy&logoColor=white)](https://www.sqlalchemy.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16_Ready-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Docker](https://img.shields.io/badge/Docker-Compose_Ready-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://www.docker.com/)

</div>

---

## Executive Overview

**Shiv Furniture Works ERP** is a full-stack, production-hardened manufacturing and operations platform built for furniture and discrete-assembly enterprises. It orchestrates **Demand → Procurement → Production → Quality Control → Dispatch → Invoicing** inside one transactional system backed by an append-only stock ledger, role-based access control, deterministic operational intelligence, and branded PDF reporting.

---

## Core Capabilities

| Domain | Capabilities |
|---|---|
| **Sales & Customer Portal** | Full Sales Order lifecycle (`PENDING` → `CONFIRMED` / `PENDING_PROCUREMENT` / `BACKORDER` / `OUT_OF_STOCK` → `DISPATCHED` → `DELIVERED`), customer self-service catalog & cart checkout, strict `Customer.user_id` data isolation. |
| **Automated Procurement Engine** | Make-to-Order (MTO) shortfall calculation on order confirmation, idempotent auto-generation of linked Purchase Orders (`PO`) or Manufacturing Orders (`MO`), and automatic dispatch eligibility checks upon receipt/production. |
| **Manufacturing & BoMs** | Multi-component Bills of Materials, work-center routing with scaled durations, strict pre-production component stock validation, and shop-floor execution (`Draft` → `Confirmed` → `In-Progress` → `Done`). |
| **Quality Control** | Persisted inspection workflow (`/api/quality`) tied to completed Manufacturing Orders with defect tracking, inspected quantities, inspector attribution, and `Pending` / `Passed` / `Failed` dispositions. |
| **Invoicing & Billing** | Persisted Accounts Receivable (`INV`) and Accounts Payable (`BILL`) workflows generated from orders, GST tax calculation, due-date & automatic `Overdue` tracking, partial/full payments, and print-ready invoice views. |
| **Inventory & Warehouse** | Append-only `StockLedger` as the single source of truth; live `Free-to-Use = On-Hand − Reserved` computation; audited cycle-count stock adjustments (`POST /api/products/{id}/adjust`). |
| **Deterministic AI & Analytics** | Zero-external-runtime Python intelligence (`app/ai`): demand runout forecasting, vendor reliability scoring, work-center bottleneck detection, Business Health scorecard, and executive KPIs. |
| **Reporting & Auditability** | Field-level `AuditLog` (`old → new`) across every module, Activity Center notifications, CSV/Print exports, `Ctrl+K` Command Palette, and 4 branded `fpdf2` PDF reports (`Executive`, `Inventory`, `Manufacturing`, `Procurement`). |

---

## System Architecture

```mermaid
flowchart LR
    UI["React 18 + Vite + Tailwind<br/>(Port 5188 / Nginx 8080)"] -->|"/api/* (Bearer JWT)"| API["FastAPI Application<br/>(Port 8079 · SlowAPI · JSON Logs)"]

    subgraph Services["Domain Services & Engine"]
        SM["Sales / Purchase / Mfg<br/>State Machines"]
        PROC["MTO Auto-Procurement<br/>& Auto-Dispatch"]
        INV["Append-Only StockLedger<br/>& Row Locking"]
        AI["Deterministic AI<br/>Forecast · Risk · Health"]
        PDF["fpdf2 Branded<br/>PDF Engine"]
    end

    API --> Services
    Services --> ORM["SQLAlchemy 2.0 + Alembic<br/>Atomic SequenceCounter"]
    ORM --> DB[("PostgreSQL 16 (Prod)<br/>SQLite (Local Dev)")]
```

### Engineering & Security Posture

- **RBAC & Customer Isolation:** 8 granular roles with a TTL-cached permission engine (`app/core/permissions.py`), strict ownership scoping (`Customer.user_id == user.id`), and pending-approval self-registration.
- **JWT Revocation & Auth Hardening:** Per-user `token_version` (`tv`) claim validated on every request and incremented on logout, password change, deactivation, and admin password reset; `slowapi` rate limiting on `/api/auth/login` and `/api/auth/signup`; password complexity & base64 avatar size/MIME validation.
- **Production Config Guards:** Startup validation rejects weak/default `SECRET_KEY` values when `ENV=production`, enforces explicit `ALLOWED_ORIGINS`, and emits structured JSON logs with `X-Request-ID` tracing.
- **Concurrency Safety:** Atomic `sequences` counter table (`SequenceCounter`) eliminates reference collisions under concurrent writes or deletions, and `SELECT ... FOR UPDATE` locks `Product` rows during stock checks/movements on PostgreSQL.

---

## Quick Start (Local Development)

### Prerequisites
- **Python 3.12+** (with [`uv`](https://docs.astral.sh/uv/) or `pip`)
- **Node.js 20+** & `npm`

### 1. Backend Setup (`http://127.0.0.1:8079`)

```powershell
cd backend
uv venv .venv
uv pip install -r requirements.txt

# Apply database migrations & populate demo data
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe seed.py

# Start FastAPI server
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8079
```

> API interactive documentation is available at **http://127.0.0.1:8079/docs** and database health check at **http://127.0.0.1:8079/api/health**.

### 2. Frontend Setup (`http://localhost:5188`)

```powershell
cd frontend
npm install
npm run dev
```

Open **http://localhost:5188** in your browser (Vite proxies `/api` requests automatically to `http://127.0.0.1:8079`).

---

## Production Deployment (Docker Compose + PostgreSQL)

The repository includes production container definitions ([backend/Dockerfile](backend/Dockerfile), [frontend/Dockerfile](frontend/Dockerfile), [frontend/nginx.conf](frontend/nginx.conf)) and a full multi-service stack ([docker-compose.yml](docker-compose.yml)).

```bash
cp .env.example .env
# Edit .env and set strong POSTGRES_PASSWORD and SECRET_KEY (>= 32 chars)

docker compose up -d --build
```

- **Web App (Nginx + React `dist/`):** `http://localhost:8080`
- **API (FastAPI + Uvicorn workers):** `http://localhost:8079`
- **Database:** PostgreSQL 16 (`pg_data` persistent volume; Alembic migrations run automatically on backend container start)

---

## Role Matrix & Demo Accounts

Seeded accounts available out of the box after running `seed.py`:

| Login ID | Password | Role | Access Scope |
|---|---|---|---|
| `adminuser` | `Admin@123` | **System Administrator** | Full access across all modules, user management & AI regeneration |
| `salesuser` | `Sales@123` | **Sales Administrator** | Full Sales, Invoicing (AR), Customers, Analytics, Reports & Audit |
| `purchaseuser` | `Buyer@123` | **Purchase Administrator** | Full Purchase, Vendors, Invoicing (AP), Analytics & Reports |
| `mfguser01` | `Mfg@1234` | **Manufacturing Administrator** | Full Manufacturing, BoMs, Work Centers, Quality Control & Inventory |
| `invmgr01` | `Inv@12345` | **Inventory Manager** | Product catalog, Warehouse stock adjustments & Procurement triggers |
| `owner01` | `Owner@123` | **Business Owner** | Executive read-only access, AI Insights, Analytics, Reports & Audit |
| `normaluser` | `User@1234` | **Normal User** | Internal read-only staff access |
| `customer01` | `Cust@1234` | **Customer** | Self-service product catalog, cart checkout, own orders & AR invoices |

---

## Automated Verification

Run the backend `pytest` suite (covers auth/JWT revocation, RBAC & customer IDOR isolation, atomic sequences, inventory ledger invariants, manufacturing stock checks, analytics, QC, and invoicing):

```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
```

Run a production frontend bundle check:

```powershell
cd frontend
npm run build
```

---

## Project Structure

```text
shiv-erp/
├── backend/
│   ├── alembic/                  # Versioned database migrations (SQLite & PostgreSQL)
│   ├── app/
│   │   ├── ai/                   # Forecasting, vendor scoring, risk detection & health
│   │   ├── core/                 # Config, DB pooling, JWT security, RBAC cache & rate limiter
│   │   ├── models/               # SQLAlchemy 2.0 ORM models
│   │   ├── reports/              # fpdf2 branded PDF generators
│   │   ├── routers/              # FastAPI REST endpoints
│   │   └── services/             # Domain state machines, procurement, ledger & sequences
│   ├── tests/                    # pytest integration & security test suite
│   ├── Dockerfile
│   ├── requirements.txt          # Pinned Python dependencies
│   └── seed.py                   # Rich demo dataset seeder
├── frontend/
│   ├── src/
│   │   ├── components/           # Layout, CommandPalette, FeedbackContext, DataTable, UI kit
│   │   ├── data/                 # Product imagery helpers
│   │   └── pages/                # Dashboard, Sales, Purchase, Mfg, QC, Invoices, AI, Reports, Admin
│   ├── Dockerfile
│   ├── nginx.conf                # SPA routing & /api reverse proxy
│   └── vite.config.js
├── .env.example
└── docker-compose.yml
```
