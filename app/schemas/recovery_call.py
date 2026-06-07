from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import CallDirection, RecoveryResult


class RecoveryCallBase(BaseModel):
    result: RecoveryResult
    direction: CallDirection
    start_time: datetime
    end_time: datetime | None = None
    transcript: str | None = None
    summary: str | None = None
    appointment_id: int
    customer_id: int


class RecoveryCallCreate(RecoveryCallBase):
    pass


class RecoveryCallRead(RecoveryCallBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime
