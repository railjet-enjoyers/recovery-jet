from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class AppointmentBase(BaseModel):
    start_time: datetime
    end_time: datetime
    earliest_possible_date: date | None = None
    cancelled: bool = False
    recovering: bool = False
    customer_id: int


class AppointmentCreate(AppointmentBase):
    pass


class AppointmentUpdate(BaseModel):
    start_time: datetime | None = None
    end_time: datetime | None = None
    earliest_possible_date: date | None = None
    cancelled: bool | None = None
    recovering: bool | None = None


class AppointmentRead(AppointmentBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime
