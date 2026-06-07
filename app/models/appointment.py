from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.customer import Customer
    from app.models.recovery_call import RecoveryCall


class Appointment(Base, TimestampMixin):
    __tablename__ = "appointment"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    earliest_possible_date: Mapped[date | None] = mapped_column(Date)
    cancelled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    recovering: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customer.id", ondelete="CASCADE"), nullable=False, index=True
    )

    customer: Mapped[Customer] = relationship(back_populates="appointments")
    recovery_calls: Mapped[list[RecoveryCall]] = relationship(
        back_populates="appointment", cascade="all, delete-orphan"
    )
