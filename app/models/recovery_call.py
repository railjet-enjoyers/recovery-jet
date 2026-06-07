from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, DateTime
from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.enums import CallDirection, RecoveryResult

if TYPE_CHECKING:
    from app.models.appointment import Appointment
    from app.models.customer import Customer


class RecoveryCall(Base, TimestampMixin):
    __tablename__ = "recovery_call"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    result: Mapped[RecoveryResult] = mapped_column(
        SAEnum(RecoveryResult, name="recovery_result", create_type=False),
        nullable=False,
    )
    direction: Mapped[CallDirection] = mapped_column(
        SAEnum(CallDirection, name="call_direction", create_type=False),
        nullable=False,
    )
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    transcript: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)

    appointment_id: Mapped[int] = mapped_column(
        ForeignKey("appointment.id", ondelete="CASCADE"), nullable=False, index=True
    )
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customer.id", ondelete="CASCADE"), nullable=False, index=True
    )

    appointment: Mapped[Appointment] = relationship(back_populates="recovery_calls")
    customer: Mapped[Customer] = relationship(back_populates="recovery_calls")
