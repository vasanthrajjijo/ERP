from datetime import datetime, timezone
from sqlalchemy import String, Float, Integer, ForeignKey, DateTime, Text, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base


class QualityInspection(Base):
    __tablename__ = "quality_inspections"

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    mo_id: Mapped[int] = mapped_column(ForeignKey("manufacturing_orders.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    inspector_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    artisan_id: Mapped[int | None] = mapped_column(ForeignKey("artisans.id"), nullable=True)
    batch_code: Mapped[str] = mapped_column(String(40), default="")
    status: Mapped[str] = mapped_column(String(20), default="Pending")  # Pending | Passed | Failed
    defect_category: Mapped[str] = mapped_column(String(60), default="None")
    rework_required: Mapped[bool] = mapped_column(Boolean, default=False)
    rework_mo_id: Mapped[int | None] = mapped_column(ForeignKey("manufacturing_orders.id"), nullable=True)
    inspected_qty: Mapped[float] = mapped_column(Float, default=0.0)
    defects_found: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

    mo = relationship("ManufacturingOrder", foreign_keys=[mo_id])
    rework_mo = relationship("ManufacturingOrder", foreign_keys=[rework_mo_id])
    product = relationship("Product")
    inspector = relationship("User")
    artisan = relationship("Artisan")
