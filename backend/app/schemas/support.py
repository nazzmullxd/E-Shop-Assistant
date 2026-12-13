"""Public support and staff knowledge contracts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TicketStatus = Literal["open", "in_progress", "waiting_customer", "resolved", "closed"]


class TicketCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    subject: str = Field(min_length=3, max_length=180)
    message: str = Field(min_length=3, max_length=4000)
    order_id: int | None = Field(default=None, gt=0)


class TicketReply(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=4000)


class StaffTicketReply(TicketReply):
    internal: bool = False


class TicketUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: TicketStatus


class TicketRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    ticket_number: str
    subject: str
    status: TicketStatus
    priority: str
    order_id: int | None
    created_at: datetime
    updated_at: datetime


class TicketPage(BaseModel):
    items: list[TicketRead]
    total: int
    limit: int
    offset: int


class TicketMessageRead(BaseModel):
    id: int
    body: str
    from_staff: bool
    internal: bool
    created_at: datetime


class TicketDetail(BaseModel):
    ticket: TicketRead
    messages: list[TicketMessageRead]
    total_messages: int


class ArticleWrite(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    slug: str = Field(min_length=3, max_length=180, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    title: str = Field(min_length=3, max_length=220)
    category: str = Field(min_length=2, max_length=80)
    content: str = Field(min_length=10, max_length=12000)
    is_published: bool = False


class ArticleRead(ArticleWrite):
    model_config = ConfigDict(from_attributes=True)
    id: int
    updated_at: datetime


class ArticlePage(BaseModel):
    items: list[ArticleRead]
    total: int
    limit: int
    offset: int
