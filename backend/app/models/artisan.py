from datetime import datetime, date, timezone
from sqlalchemy import String, Float, Date, DateTime, ForeignKey, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base


class Artisan(Base):
    __tablename__ = "artisans"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(140), index=True)
    phone: Mapped[str] = mapped_column(String(40), default="")
    village_cluster: Mapped[str] = mapped_column(String(120), index=True, default="")
    work_center_id: Mapped[int | None] = mapped_column(ForeignKey("work_centers.id"), nullable=True)
    primary_skill: Mapped[str] = mapped_column(String(80), default="Handloom Weaving")
    wage_model: Mapped[str] = mapped_column(String(20), default="Hybrid")  # Daily | Piece-Rate | Hybrid
    daily_rate: Mapped[float] = mapped_column(Float, default=450.0)
    piece_rate_default: Mapped[float] = mapped_column(Float, default=80.0)
    upi_id: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(20), default="Active")  # Active | Inactive
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

    work_center = relationship("WorkCenter")


class ArtisanAttendance(Base):
    __tablename__ = "artisan_attendances"
    __table_args__ = (UniqueConstraint("artisan_id", "date", name="uq_artisan_attendance_date"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    artisan_id: Mapped[int] = mapped_column(ForeignKey("artisans.id"), index=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    shift: Mapped[str] = mapped_column(String(20), default="Full Day")  # Full Day | Morning | Half Day
    status: Mapped[str] = mapped_column(String(20), default="Present")  # Present | Half-Day | Absent
    check_in_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    check_out_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")

    artisan = relationship("Artisan")


class ArtisanWorkLog(Base):
    __tablename__ = "artisan_work_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    artisan_id: Mapped[int] = mapped_column(ForeignKey("artisans.id"), index=True)
    mo_id: Mapped[int] = mapped_column(ForeignKey("manufacturing_orders.id"), index=True)
    work_order_id: Mapped[int | None] = mapped_column(ForeignKey("mo_work_orders.id"), nullable=True)
    work_date: Mapped[date] = mapped_column(Date, index=True)
    units_completed: Mapped[float] = mapped_column(Float, default=0.0)
    defective_units: Mapped[float] = mapped_column(Float, default=0.0)
    piece_rate_applied: Mapped[float] = mapped_column(Float, default=0.0)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

    artisan = relationship("Artisan")
    mo = relationship("ManufacturingOrder")
    work_order = relationship("MoWorkOrder")


class ArtisanPayout(Base):
    __tablename__ = "artisan_payouts"

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    artisan_id: Mapped[int] = mapped_column(ForeignKey("artisans.id"), index=True)
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    days_worked: Mapped[float] = mapped_column(Float, default=0.0)
    units_produced: Mapped[float] = mapped_column(Float, default=0.0)
    defective_units: Mapped[float] = mapped_column(Float, default=0.0)
    base_wage: Mapped[float] = mapped_column(Float, default=0.0)
    piece_earnings: Mapped[float] = mapped_column(Float, default=0.0)
    defect_deduction: Mapped[float] = mapped_column(Float, default=0.0)
    net_payable: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(20), default="Draft")  # Draft | Approved | Paid
    payment_method: Mapped[str] = mapped_column(String(30), default="UPI")  # UPI | Bank Transfer | Cash
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

    artisan = relationship("Artisan")
