"""Customer-owned AI assistant and conversation-history endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.v1.http_helpers import private_response
from app.dependencies.authorization import require_permissions
from app.dependencies.services import get_customer_assistant_service
from app.schemas.assistant import (
    CustomerAssistantMessageRequest, CustomerAssistantMessageResponse,
    AssistantConversationDetailResponse, AssistantConversationListResponse,
)
from app.security.permissions import Permission
from app.services.customer_assistant import CustomerAssistantService
from app.services.sessions import AuthenticatedPrincipal

router = APIRouter(prefix="/customers/me/assistant")
_CustomerAssistant = Annotated[
    AuthenticatedPrincipal,
    Depends(require_permissions(Permission.CUSTOMER_ASSISTANT_USE)),
]
_AssistantService = Annotated[
    CustomerAssistantService,
    Depends(get_customer_assistant_service),
]


@router.post(
    "/message",
    response_model=CustomerAssistantMessageResponse,
    summary="Send a message to the customer shopping assistant",
    description=(
        "Creates or continues a customer-owned conversation. The assistant is read-only; "
        "it cannot place orders, change addresses, or modify inventory."
    ),
)
def send_customer_assistant_message(
    payload: CustomerAssistantMessageRequest,
    principal: _CustomerAssistant,
    service: _AssistantService,
    response: Response,
) -> CustomerAssistantMessageResponse:
    private_response(response)
    return service.reply(
        principal=principal, message=payload.message, conversation_id=payload.conversation_id
    )


@router.get(
    "/conversations", response_model=AssistantConversationListResponse,
    summary="List the authenticated customer's assistant conversations",
)
def list_customer_assistant_conversations(
    principal: _CustomerAssistant, service: _AssistantService, response: Response,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> AssistantConversationListResponse:
    private_response(response)
    return service.list_conversations(principal=principal, limit=limit, offset=offset)


@router.get(
    "/conversations/{conversation_id}", response_model=AssistantConversationDetailResponse,
    summary="Read one of the customer's assistant conversations",
)
def get_customer_assistant_conversation(
    conversation_id: int, principal: _CustomerAssistant, service: _AssistantService,
    response: Response,
) -> AssistantConversationDetailResponse:
    private_response(response)
    return service.get_conversation(principal=principal, conversation_id=conversation_id)


@router.delete(
    "/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete one of the customer's assistant conversations and its messages",
)
def delete_customer_assistant_conversation(
    conversation_id: int, principal: _CustomerAssistant, service: _AssistantService,
    response: Response,
) -> Response:
    private_response(response)
    service.delete_conversation(principal=principal, conversation_id=conversation_id)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
