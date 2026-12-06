"""Customer AI shopping-assistant request and response contracts."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CustomerAssistantMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=3, max_length=1200)
    conversation_id: int | None = Field(default=None, gt=0)

    @field_validator("message")
    @classmethod
    def normalize_message(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if len(normalized) < 3:
            raise ValueError("Please enter a message with at least three characters.")
        return normalized


class AssistantProductVariantRead(BaseModel):
    id: int
    name: str
    price: Decimal = Field(ge=0)
    currency: str = Field(min_length=3, max_length=3)
    available_quantity: Decimal = Field(ge=0)
    is_available: bool


class AssistantProductRead(BaseModel):
    product_id: int
    name: str
    slug: str
    brand: str | None = None
    category: str | None = None
    description: str | None = None
    variants: list[AssistantProductVariantRead] = Field(default_factory=list)


class AssistantKnowledgeSourceRead(BaseModel):
    source_type: Literal["knowledge_article", "product_catalog", "customer_order"]
    source_id: int | None = None
    title: str


class AssistantOrderRead(BaseModel):
    order_number: str
    status: str
    payment_status: str
    total_amount: Decimal = Field(ge=0)
    currency: str = Field(min_length=3, max_length=3)
    created_at: datetime


class CustomerAssistantMessageResponse(BaseModel):
    conversation_id: int | None = None
    created_conversation: bool = False
    daily_requests_remaining: int | None = None
    hourly_requests_remaining: int | None = None
    answer: str
    intent: Literal[
        "product_discovery", "product_recommendation", "faq", "order_lookup", "general"
    ]
    products: list[AssistantProductRead] = Field(default_factory=list)
    order: AssistantOrderRead | None = None
    sources: list[AssistantKnowledgeSourceRead] = Field(default_factory=list)
    response_mode: Literal["provider", "grounded_fallback"]
    provider_status: Literal["configured", "unconfigured", "unavailable", "blocked"]
    tools_used: list[str] = Field(default_factory=list)


class AssistantConversationSummary(BaseModel):
    id: int
    title: str
    created_at: datetime
    updated_at: datetime
    last_message_at: datetime
    message_count: int = Field(ge=0)


class AssistantConversationMessageRead(BaseModel):
    id: int
    role: Literal["user", "assistant"]
    content: str
    intent: str | None = None
    response_mode: Literal["provider", "grounded_fallback"] | None = None
    created_at: datetime


class AssistantConversationListResponse(BaseModel):
    items: list[AssistantConversationSummary] = Field(default_factory=list)
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=50)
    offset: int = Field(ge=0)


class AssistantConversationDetailResponse(AssistantConversationSummary):
    messages: list[AssistantConversationMessageRead] = Field(default_factory=list)
