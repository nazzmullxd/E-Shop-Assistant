"""Bounded tool selection and management assistant contracts."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(default="", max_length=200)
    status: (
        Literal[
            "pending",
            "confirmed",
            "processing",
            "packed",
            "out_for_delivery",
            "delivered",
            "cancelled",
            "failed_delivery",
        ]
        | None
    ) = None


class AgentToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Literal[
        "search_products",
        "read_store_help",
        "lookup_my_order",
        "inventory_alerts",
        "list_orders",
        "support_queue",
    ]
    arguments: ToolArguments = Field(default_factory=ToolArguments)


class AgentMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=3, max_length=1200)


class AgentRecord(BaseModel):
    title: str
    detail: str
    href: str


class ManagementAgentResponse(BaseModel):
    answer: str
    response_mode: Literal["provider", "grounded_fallback"]
    provider_status: Literal["configured", "unconfigured", "unavailable", "blocked"]
    tools_used: list[str]
    records: list[AgentRecord]
    total_records: int = Field(ge=0)


TOOL_DESCRIPTIONS = {
    "search_products": (
        "Find public products by product name, category, or budget. Put the search "
        "request in query."
    ),
    "read_store_help": "Search published store policies and customer help using query.",
    "lookup_my_order": (
        "Look up the authenticated customer's order. Include its order number in query if given."
    ),
    "inventory_alerts": "Read current low-stock, expiring, expired, and quarantined stock alerts.",
    "list_orders": (
        "Read a bounded page of management orders. Set status only when the user "
        "requests that status."
    ),
    "support_queue": "Read the customer support queue requiring staff attention.",
}


def tool_definitions(names: list[str]) -> list[dict]:
    """Construct only the functions authorized for this request."""
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": TOOL_DESCRIPTIONS[name],
                "parameters": ToolArguments.model_json_schema(),
            },
        }
        for name in names
    ]
