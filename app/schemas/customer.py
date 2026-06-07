from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class CustomerBase(BaseModel):
    name: str
    salutation: str | None = None
    birthdate: date | None = None
    flexibility: float = Field(default=0.5, ge=0, le=1)
    agent_learnings: str | None = None
    phone_number: str | None = None
    client_id: int


class CustomerCreate(CustomerBase):
    pass


class CustomerRead(CustomerBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime
