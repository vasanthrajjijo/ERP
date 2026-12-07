from datetime import datetime, timezone
from sqlalchemy import String, Float, Integer, ForeignKey, DateTime, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base


class QualityInspection(Base):
    __tablename__ = "quality_inspections"

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    mo_id: Mapped[int] = mapped_column(ForeignKey("manufacturing_orders.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    inspector_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="Pending")  # Pending | Passed | Failed
    inspected_qty: Mapped[float] = mapped_column(Float, default=0.0)
    defects_found: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

    mo = relationship("ManufacturingOrder")
    product = relationship("Product")
    inspector = relationship("User")
