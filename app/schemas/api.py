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
