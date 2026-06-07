from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    Float,
    ForeignKey,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.appointment import Appointment
    from app.models.client import Client
    from app.models.recovery_call import RecoveryCall


class Customer(Base, TimestampMixin):
    __tablename__ = "customer"
    __table_args__ = (
        CheckConstraint(
            "flexibility >= 0 AND flexibility <= 1",
            name="ck_customer_flexibility_range",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    salutation: Mapped[str | None] = mapped_column(String(50))
    birthdate: Mapped[date | None] = mapped_column(Date)
    flexibility: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    agent_learnings: Mapped[str | None] = mapped_column(Text)
    phone_number: Mapped[str | None] = mapped_column(String(32))

    client_id: Mapped[int] = mapped_column(
        ForeignKey("client.id", ondelete="CASCADE"), nullable=False, index=True
    )

    client: Mapped[Client] = relationship(back_populates="customers")
    appointments: Mapped[list[Appointment]] = relationship(
        back_populates="customer", cascade="all, delete-orphan"
    )
    recovery_calls: Mapped[list[RecoveryCall]] = relationship(
        back_populates="customer", cascade="all, delete-orphan"
    )
