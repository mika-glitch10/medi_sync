from datetime import date, datetime, timezone
from sqlalchemy import (
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Facility(Base):
    __tablename__ = "facilities"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset: Mapped[str] = mapped_column(String(32), index=True, default="demo")
    code: Mapped[str] = mapped_column(String(16), index=True)
    name: Mapped[str] = mapped_column(String(160))
    type: Mapped[str] = mapped_column(String(32))  # hospital | clinic | PHC
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    storage_capacity: Mapped[int] = mapped_column(Integer)
    region: Mapped[str] = mapped_column(String(64), default="Metro")

    batches: Mapped[list["Batch"]] = relationship(
        back_populates="facility", cascade="all, delete-orphan"
    )
    consumption_logs: Mapped[list["ConsumptionLog"]] = relationship(
        back_populates="facility", cascade="all, delete-orphan"
    )


class Medicine(Base):
    __tablename__ = "medicines"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset: Mapped[str] = mapped_column(String(32), index=True, default="demo")
    code: Mapped[str] = mapped_column(String(16), index=True)
    name: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(80))
    criticality: Mapped[str] = mapped_column(String(32))  # essential | high | normal
    unit: Mapped[str] = mapped_column(String(32))
    supplier_lead_time_days: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[float] = mapped_column(Float, default=10.0)

    batches: Mapped[list["Batch"]] = relationship(
        back_populates="medicine", cascade="all, delete-orphan"
    )
    consumption_logs: Mapped[list["ConsumptionLog"]] = relationship(
        back_populates="medicine", cascade="all, delete-orphan"
    )


class Batch(Base):
    __tablename__ = "batches"
    __table_args__ = (
        Index("ix_batches_dataset_fac_med", "dataset", "facility_id", "medicine_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset: Mapped[str] = mapped_column(String(32), index=True, default="demo")
    facility_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("facilities.id", ondelete="CASCADE"), index=True
    )
    medicine_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("medicines.id", ondelete="CASCADE"), index=True
    )
    batch_number: Mapped[str] = mapped_column(String(64))
    quantity: Mapped[int] = mapped_column(Integer)
    expiry_date: Mapped[date] = mapped_column(Date, index=True)
    received_date: Mapped[date] = mapped_column(Date)

    facility: Mapped["Facility"] = relationship(back_populates="batches")
    medicine: Mapped["Medicine"] = relationship(back_populates="batches")


class ConsumptionLog(Base):
    __tablename__ = "consumption_logs"
    __table_args__ = (
        UniqueConstraint(
            "dataset", "facility_id", "medicine_id", "date", name="uq_consumption_day"
        ),
        Index(
            "ix_consumption_lookup", "dataset", "facility_id", "medicine_id", "date"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset: Mapped[str] = mapped_column(String(32), index=True, default="demo")
    facility_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("facilities.id", ondelete="CASCADE"), index=True
    )
    medicine_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("medicines.id", ondelete="CASCADE"), index=True
    )
    date: Mapped[date] = mapped_column(Date, index=True)
    units_used: Mapped[float] = mapped_column(Float)

    facility: Mapped["Facility"] = relationship(back_populates="consumption_logs")
    medicine: Mapped["Medicine"] = relationship(back_populates="consumption_logs")


class FacilityDistance(Base):
    __tablename__ = "facility_distances"
    __table_args__ = (
        UniqueConstraint(
            "dataset",
            "from_facility_id",
            "to_facility_id",
            name="uq_facility_distance_pair",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset: Mapped[str] = mapped_column(String(32), index=True, default="demo")
    from_facility_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("facilities.id", ondelete="CASCADE"), index=True
    )
    to_facility_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("facilities.id", ondelete="CASCADE"), index=True
    )
    distance_km: Mapped[float] = mapped_column(Float)
    transport_hours: Mapped[float] = mapped_column(Float)
    transport_days: Mapped[float] = mapped_column(Float)


class TransferProposal(Base):
    __tablename__ = "transfer_proposals"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset: Mapped[str] = mapped_column(String(32), index=True, default="demo")
    from_facility_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("facilities.id", ondelete="CASCADE"), index=True
    )
    to_facility_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("facilities.id", ondelete="CASCADE"), index=True
    )
    medicine_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("medicines.id", ondelete="CASCADE"), index=True
    )
    batch_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("batches.id", ondelete="SET NULL"), nullable=True
    )
    quantity: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)
    explanation_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    confidence: Mapped[str] = mapped_column(String(32), default="High")
    transit_days: Mapped[float] = mapped_column(Float, default=0.5)
    estimated_arrival_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    recipient_stockout_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    batch_expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    audit_logs: Mapped[list["AuditLog"]] = relationship(
        back_populates="proposal",
        cascade="all, delete-orphan",
        order_by="AuditLog.created_at.desc()",
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset: Mapped[str] = mapped_column(String(32), index=True, default="demo")
    proposal_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("transfer_proposals.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    action: Mapped[str] = mapped_column(String(32))  # proposed | approved | rejected | edited | executed
    actor_role: Mapped[str] = mapped_column(String(32))  # Pharmacist | Admin | System
    actor_name: Mapped[str] = mapped_column(String(120))
    details: Mapped[str] = mapped_column(Text)
    previous_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    new_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )

    proposal: Mapped["TransferProposal | None"] = relationship(back_populates="audit_logs")
