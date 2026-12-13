"""Customer support, staff replies, and published-help administration."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response

from app.api.http import private_response
from app.dependencies import (
    get_knowledge_management_service,
    get_support_service,
    require_permissions,
)
from app.schemas.support import (
    ArticlePage,
    ArticleRead,
    ArticleWrite,
    StaffTicketReply,
    TicketCreate,
    TicketDetail,
    TicketPage,
    TicketReply,
    TicketStatus,
    TicketUpdate,
)
from app.security.permissions import Permission

customer_router = APIRouter(prefix="/customers/me/support")
staff_router = APIRouter(prefix="/admin/support")
knowledge_router = APIRouter(prefix="/admin/knowledge")
TicketID = Annotated[int, Path(gt=0)]
Limit = Annotated[int, Query(ge=1, le=50)]
Offset = Annotated[int, Query(ge=0, le=10000)]
Support = Annotated[object, Depends(get_support_service)]
Knowledge = Annotated[object, Depends(get_knowledge_management_service)]
CustomerRead = Annotated[object, Depends(require_permissions(Permission.CUSTOMER_SUPPORT_READ_OWN))]
StaffRead = Annotated[object, Depends(require_permissions(Permission.SUPPORT_TICKETS_READ))]
KnowledgeAccess = Annotated[object, Depends(require_permissions(Permission.KNOWLEDGE_BASE_MANAGE))]


@customer_router.get("", response_model=TicketPage)
def my_support(
    principal: CustomerRead,
    service: Support,
    response: Response,
    status: TicketStatus | None = None,
    limit: Limit = 20,
    offset: Offset = 0,
):
    private_response(response)
    return service.list(principal, staff=False, status=status, limit=limit, offset=offset)


@customer_router.post("", response_model=TicketDetail, status_code=201)
def create_support(
    payload: TicketCreate,
    service: Support,
    response: Response,
    principal: Annotated[object, Depends(require_permissions(Permission.CUSTOMER_SUPPORT_CREATE))],
):
    private_response(response)
    return service.create(principal, payload)


@customer_router.get("/{ticket_id}", response_model=TicketDetail)
def my_support_detail(
    ticket_id: TicketID, principal: CustomerRead, service: Support, response: Response
):
    private_response(response)
    return service.detail(principal, ticket_id, staff=False)


@customer_router.post("/{ticket_id}/messages", response_model=TicketDetail)
def customer_reply(
    ticket_id: TicketID,
    payload: TicketReply,
    service: Support,
    response: Response,
    principal: Annotated[
        object, Depends(require_permissions(Permission.CUSTOMER_SUPPORT_REPLY_OWN))
    ],
):
    private_response(response)
    return service.reply(principal, ticket_id, payload, staff=False)


@staff_router.get("", response_model=TicketPage)
def support_queue(
    principal: StaffRead,
    service: Support,
    response: Response,
    status: TicketStatus | None = None,
    limit: Limit = 20,
    offset: Offset = 0,
):
    private_response(response)
    return service.list(principal, staff=True, status=status, limit=limit, offset=offset)


@staff_router.get("/{ticket_id}", response_model=TicketDetail)
def support_detail(ticket_id: TicketID, principal: StaffRead, service: Support, response: Response):
    private_response(response)
    return service.detail(principal, ticket_id, staff=True)


@staff_router.post("/{ticket_id}/messages", response_model=TicketDetail)
def staff_reply(
    ticket_id: TicketID,
    payload: StaffTicketReply,
    service: Support,
    response: Response,
    principal: Annotated[object, Depends(require_permissions(Permission.SUPPORT_TICKETS_REPLY))],
):
    private_response(response)
    return service.reply(principal, ticket_id, payload, staff=True)


@staff_router.patch("/{ticket_id}", response_model=TicketDetail)
def update_support(
    ticket_id: TicketID,
    payload: TicketUpdate,
    service: Support,
    response: Response,
    principal: Annotated[object, Depends(require_permissions(Permission.SUPPORT_TICKETS_UPDATE))],
):
    private_response(response)
    return service.update(principal, ticket_id, payload)


@knowledge_router.get("", response_model=ArticlePage)
def list_articles(
    principal: KnowledgeAccess,
    service: Knowledge,
    response: Response,
    limit: Limit = 20,
    offset: Offset = 0,
):
    private_response(response)
    return service.list(principal, limit=limit, offset=offset)


@knowledge_router.post("", response_model=ArticleRead, status_code=201)
def create_article(
    payload: ArticleWrite, principal: KnowledgeAccess, service: Knowledge, response: Response
):
    private_response(response)
    return service.save(principal, payload)


@knowledge_router.put("/{article_id}", response_model=ArticleRead)
def update_article(
    article_id: Annotated[int, Path(gt=0)],
    payload: ArticleWrite,
    principal: KnowledgeAccess,
    service: Knowledge,
    response: Response,
):
    private_response(response)
    return service.save(principal, payload, article_id=article_id)
