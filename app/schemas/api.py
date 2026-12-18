"""Request and response models for the HTTP API."""

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=200)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None


class TicketRequest(BaseModel):
    query: str = Field(min_length=3, max_length=4000)
    conversation_id: str | None = None


class DemoOrderRequest(BaseModel):
    customer_id: int
    item_name: str = Field(min_length=2, max_length=160)
    amount_cents: int = Field(ge=1, le=1_000_000)
    status: str = "placed"


class TicketUpdate(BaseModel):
    status: str | None = None
    priority: str | None = None
    assignee_id: int | None = None


class NoteRequest(BaseModel):
    body: str = Field(min_length=2, max_length=4000)


class AccountUpdate(BaseModel):
    role: str | None = None
    is_active: bool | None = None


class PolicyUpload(BaseModel):
    filename: str = Field(min_length=5, max_length=48)
    text: str = Field(min_length=20, max_length=20000)
