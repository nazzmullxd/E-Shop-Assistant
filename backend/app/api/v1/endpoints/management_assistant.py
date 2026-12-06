"""Permission-protected SmartStock management agent."""
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.api.v1.http_helpers import private_response
from app.dependencies.authorization import require_permissions
from app.dependencies.services import get_management_agent_service
from app.schemas.agent import AgentMessageRequest, ManagementAgentResponse
from app.security.permissions import Permission

router = APIRouter(prefix="/admin/assistant")


@router.post("/message", response_model=ManagementAgentResponse)
def management_agent_message(
    payload: AgentMessageRequest, response: Response,
    principal: Annotated[object, Depends(require_permissions(Permission.MANAGER_ASSISTANT_USE))],
    service: Annotated[object, Depends(get_management_agent_service)],
):
    private_response(response)
    return service.reply(principal=principal, message=payload.message)


@router.post("/support-message", response_model=ManagementAgentResponse)
def support_agent_message(
    payload: AgentMessageRequest, response: Response,
    principal: Annotated[object, Depends(require_permissions(Permission.SUPPORT_ASSISTANT_USE))],
    service: Annotated[object, Depends(get_management_agent_service)],
):
    private_response(response)
    return service.reply_support(principal=principal, message=payload.message)
