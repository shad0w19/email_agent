from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, EmailStr, Field


class InboundEmailResult(BaseModel):
    id: str
    from_email: str
    subject: str
    body_clean: str
    category: str
    summary: str
    draft_reply: str


class OutboundRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=1000)


class OutboundResponse(BaseModel):
    to_email: Optional[str] = None
    subject: str = Field(min_length=1, max_length=500)
    body: str = Field(min_length=1, max_length=10000)


class SendRequest(BaseModel):
    to: EmailStr
    subject: str = Field(min_length=1, max_length=500)
    body: str = Field(min_length=1, max_length=10000)


class SendResponse(BaseModel):
    message_id: str
    status: str
