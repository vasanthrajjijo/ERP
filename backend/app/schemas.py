import base64
import re
from datetime import date
from pydantic import BaseModel, EmailStr, field_validator
from typing import Optional

_DATA_IMAGE_RE = re.compile(r"^data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=\r\n]+)$")
_MAX_PHOTO_BYTES = 500 * 1024


def validate_password_strength(pw: str) -> str:
    if len(pw) < 8:
        raise ValueError("Password must be at least 8 characters")
    if not re.search(r"[A-Z]", pw):
        raise ValueError("Password must contain at least one uppercase letter")
    if not re.search(r"[a-z]", pw):
        raise ValueError("Password must contain at least one lowercase letter")
    if not re.search(r"[0-9]", pw):
        raise ValueError("Password must contain at least one digit")
    return pw


# ---------- Auth ----------
class SignupIn(BaseModel):
    name: str
    login_id: Optional[str] = None   # auto-generated from name if omitted
    email: EmailStr
    password: str
    position: str = ""
    department: str = ""

    @field_validator("password")
    @classmethod
    def check_pw(cls, v: str) -> str:
        return validate_password_strength(v)


class UserCreate(BaseModel):
    name: str
    login_id: Optional[str] = None
    email: EmailStr
    password: str
    role: str = "Normal User"
    position: str = ""
    department: str = ""
    mobile: str = ""
    address: str = ""

    @field_validator("password")
    @classmethod
    def check_pw(cls, v: str) -> str:
        return validate_password_strength(v)


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def check_pw(cls, v: str) -> str:
        return validate_password_strength(v)


class AdminResetPasswordIn(BaseModel):
    new_password: str

    @field_validator("new_password")
    @classmethod
    def check_pw(cls, v: str) -> str:
        return validate_password_strength(v)


class UserUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    mobile: Optional[str] = None
    address: Optional[str] = None
    position: Optional[str] = None
    department: Optional[str] = None
    role: Optional[str] = None
    photo: Optional[str] = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: dict


class ProfileUpdate(BaseModel):
    name: Optional[str] = None
    address: Optional[str] = None
    mobile: Optional[str] = None
    photo: Optional[str] = None
    position: Optional[str] = None  # admin-only enforced in router

    @field_validator("photo")
    @classmethod
    def check_photo(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v == "":
            return v
        m = _DATA_IMAGE_RE.match(v.strip())
        if not m:
            raise ValueError("Photo must be a valid base64 data:image/(png|jpeg|webp) URL")
        b64_part = m.group(2).replace("\r", "").replace("\n", "")
        try:
            raw = base64.b64decode(b64_part, validate=True)
        except Exception as exc:
            raise ValueError("Invalid base64 image data") from exc
        if len(raw) > _MAX_PHOTO_BYTES:
            raise ValueError("Photo must be smaller than 500 KB")
        return v.strip()


# ---------- Partners ----------
class CustomerCreate(BaseModel):
    name: str
    email: str = ""
    phone: str = ""
    address: str = ""


class CustomerUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None


class CustomerOut(BaseModel):
    id: int
    name: str
    email: str = ""
    phone: str = ""
    address: str = ""
    user_id: Optional[int] = None


CustomerIn = CustomerCreate


class VendorCreate(BaseModel):
    name: str
    email: str = ""
    phone: str = ""
    address: str = ""
    lead_time_days: int = 7


class VendorUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    lead_time_days: Optional[int] = None


VendorIn = VendorCreate


# ---------- Product ----------
class ProductIn(BaseModel):
    name: str
    sales_price: float = 0
    cost_price: float = 0
    on_hand_qty: float = 0
    unit: str = "Units"
    procure_on_demand: bool = False
    procurement_type: str = ""
    vendor_id: Optional[int] = None
    bom_id: Optional[int] = None
    photo: Optional[str] = None


# ---------- BoM ----------
class BomComponentIn(BaseModel):
    component_id: int
    quantity: float = 1


class BomOperationIn(BaseModel):
    name: str
    work_center_id: Optional[int] = None
    duration_minutes: int = 0


class BomIn(BaseModel):
    finished_product_id: int
    quantity: float = 1
    components: list[BomComponentIn] = []
    operations: list[BomOperationIn] = []


# ---------- Sales ----------
class SOLineIn(BaseModel):
    product_id: int
    ordered_qty: float = 1
    sales_price: Optional[float] = None


class SalesOrderIn(BaseModel):
    customer_id: int
    customer_address: str = ""
    salesperson_id: Optional[int] = None
    lines: list[SOLineIn] = []


class PlaceOrderIn(BaseModel):
    lines: list[SOLineIn] = []


class DeliverIn(BaseModel):
    deliveries: dict[int, float] = {}


# ---------- Purchase ----------
class POLineIn(BaseModel):
    product_id: int
    ordered_qty: float = 1
    cost_price: Optional[float] = None


class PurchaseOrderIn(BaseModel):
    vendor_id: int
    vendor_address: str = ""
    responsible_id: Optional[int] = None
    lines: list[POLineIn] = []


class ReceiveIn(BaseModel):
    receipts: dict[int, float] = {}


# ---------- Manufacturing ----------
class MOComponentIn(BaseModel):
    component_id: int
    to_consume_qty: float = 0
    consumed_qty: float = 0


class MOWorkOrderIn(BaseModel):
    operation: str
    work_center_id: Optional[int] = None
    expected_duration: int = 0
    real_duration: int = 0


class ManufacturingOrderIn(BaseModel):
    finished_product_id: int
    bom_id: Optional[int] = None
    quantity: float = 1
    assignee_id: Optional[int] = None
    components: Optional[list[MOComponentIn]] = None
    work_orders: Optional[list[MOWorkOrderIn]] = None


class WorkCenterIn(BaseModel):
    name: str
    village_cluster: str = ""
    active_artisans: int = 1
    capacity_per_hour: float = 1


class WorkOrderStatusIn(BaseModel):
    status: str  # Pending | In-Progress | Done
    assigned_artisan_id: Optional[int] = None
    real_duration: Optional[int] = None


# ---------- Inventory Adjustment ----------
class StockAdjustIn(BaseModel):
    new_qty: float
    reason: str = "Physical count"

    @field_validator("new_qty")
    @classmethod
    def check_qty(cls, v: float) -> float:
        if v < 0:
            raise ValueError("Adjusted stock quantity cannot be negative")
        return v


# ---------- Quality Control ----------
class QualityInspectionIn(BaseModel):
    mo_id: int
    artisan_id: Optional[int] = None
    batch_code: str = ""
    status: str = "Pending"
    defect_category: str = "None"
    rework_required: bool = False
    inspected_qty: float = 0
    defects_found: int = 0
    notes: str = ""


class QualityInspectionUpdate(BaseModel):
    artisan_id: Optional[int] = None
    batch_code: Optional[str] = None
    status: Optional[str] = None
    defect_category: Optional[str] = None
    rework_required: Optional[bool] = None
    inspected_qty: Optional[float] = None
    defects_found: Optional[int] = None
    notes: Optional[str] = None


# ---------- Invoicing & Payments ----------
class InvoiceFromOrderIn(BaseModel):
    sales_order_id: Optional[int] = None
    purchase_order_id: Optional[int] = None
    tax_rate: float = 18.0
    due_days: int = 30
    issue_immediately: bool = True
    notes: str = ""


class InvoiceUpdateIn(BaseModel):
    status: Optional[str] = None
    tax_rate: Optional[float] = None
    due_days: Optional[int] = None
    notes: Optional[str] = None


class PaymentIn(BaseModel):
    amount: float
    method: str = "Bank Transfer"
    reference: str = ""

    @field_validator("amount")
    @classmethod
    def check_amount(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("Payment amount must be greater than zero")
        return v


# ---------- Artisans, Attendance, Work Logs & Payouts ----------
class ArtisanIn(BaseModel):
    name: str
    phone: str = ""
    village_cluster: str = ""
    work_center_id: Optional[int] = None
    primary_skill: str = "Handloom Weaving"
    wage_model: str = "Hybrid"
    daily_rate: float = 450.0
    piece_rate_default: float = 80.0
    upi_id: str = ""
    status: str = "Active"


class ArtisanUpdate(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    village_cluster: Optional[str] = None
    work_center_id: Optional[int] = None
    primary_skill: Optional[str] = None
    wage_model: Optional[str] = None
    daily_rate: Optional[float] = None
    piece_rate_default: Optional[float] = None
    upi_id: Optional[str] = None
    status: Optional[str] = None


class AttendanceRecordIn(BaseModel):
    artisan_id: int
    shift: str = "Full Day"
    status: str = "Present"
    notes: str = ""


class AttendanceBulkIn(BaseModel):
    date: date
    records: list[AttendanceRecordIn]


class WorkLogIn(BaseModel):
    artisan_id: int
    mo_id: int
    work_order_id: Optional[int] = None
    work_date: Optional[date] = None
    units_completed: float
    defective_units: float = 0.0
    piece_rate_applied: Optional[float] = None
    notes: str = ""


class PayoutCalculateIn(BaseModel):
    period_start: date
    period_end: date
    artisan_id: Optional[int] = None


class PayoutPayIn(BaseModel):
    payment_method: str = "UPI"


class AiChatIn(BaseModel):
    message: str


class RebalanceMoIn(BaseModel):
    mo_id: int
    target_work_center_id: int
    reason: str = ""


class AutoDraftPoIn(BaseModel):
    product_ids: Optional[list[int]] = None


class ParseFieldNoteIn(BaseModel):
    note: str
    default_date: Optional[date] = None
