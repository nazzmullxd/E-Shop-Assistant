"""MVP 06 customer shopping-assistant retrieval, privacy and API tests."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.config import Settings
from app.dependencies import get_current_principal, get_customer_assistant_service
from app.errors import PermissionDeniedError
from app.models.ai import AIRun
from app.schemas.assistant import CustomerAssistantMessageRequest
from app.services.assistant_integration import ProviderCompletion
from app.services.customer_assistant import (
    CustomerAssistantService,
    _intent_for,
    _keywords,
    _price_bounds,
)


def principal(role="customer", user_id=31):
    return NS(user=NS(id=user_id, role=role, is_active=True))


def product(product_id=7, *, name="Premium Rice", price="120.00", stock="12"):
    return NS(
        id=product_id,
        name=name,
        slug="premium-rice",
        brand="Harvest",
        category=NS(name="Rice & Grains"),
        description="Locally sourced aromatic rice.",
        variants=[
            NS(
                id=71,
                variant_name="1 kg pack",
                price=Decimal(price),
                is_active=True,
            )
        ],
    )


class FakeCatalog:
    def __init__(self, products=None):
        self.products = list(products or [product()])
        self.calls = []

    def list_products(self, **kwargs):
        self.calls.append(kwargs)
        rows = self.products
        search = kwargs.get("search")
        if search:
            rows = [
                row
                for row in rows
                if any(
                    term in (row.name + " " + (row.description or "")).lower()
                    for term in search.lower().split()
                )
            ]
        min_price, max_price = kwargs.get("min_price"), kwargs.get("max_price")
        if min_price is not None or max_price is not None:
            rows = [
                row
                for row in rows
                if all(
                    (min_price is None or v.price >= min_price)
                    and (max_price is None or v.price <= max_price)
                    for v in row.variants
                )
            ]
        quantities = {variant.id: Decimal("12") for row in rows for variant in row.variants}
        return NS(
            items=rows[: kwargs.get("limit", 5)], available_quantities=quantities, total=len(rows)
        )


class FakeSession:
    def __init__(self):
        self.added = []
        self.commits = 0
        self.rollbacks = 0

    def add(self, item):
        self.added.append(item)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class FakeKnowledge:
    def __init__(self, articles=None):
        self.articles = list(articles or [])
        self.queries = []

    def search_published(self, *, query, limit):
        self.queries.append((query, limit))
        return self.articles[:limit]


class FakeOrders:
    def __init__(self, order=None):
        self.order = order
        self.by_number_calls = []
        self.latest_calls = []

    def get_for_customer_by_order_number(self, *, order_number, customer_id):
        self.by_number_calls.append((order_number, customer_id))
        if (
            self.order
            and self.order.order_number == order_number
            and self.order.customer_id == customer_id
        ):
            return self.order
        return None

    def list_for_customer(self, *, customer_id, limit, offset):
        self.latest_calls.append((customer_id, limit, offset))
        if self.order and self.order.customer_id == customer_id:
            return [self.order]
        return []


class FakeAssistantRepository:
    def __init__(self, session):
        self.session = session
        self.conversations = {}
        self.messages = {}
        self.next_conversation_id = 1
        self.next_message_id = 1
        self.daily = {}
        self.hourly = {}

    def count_conversations(self, *, customer_id):
        return sum(row.customer_id == customer_id for row in self.conversations.values())

    def consume_usage(self, *, customer_id, now=None):
        self.daily[customer_id] = self.daily.get(customer_id, 0) + 1
        self.hourly[customer_id] = self.hourly.get(customer_id, 0) + 1
        return self.daily[customer_id], self.hourly[customer_id]

    def lock_customer(self, *, customer_id):
        return None

    def create_conversation(self, *, customer_id, title):
        now = datetime.now(UTC)
        row = NS(
            id=self.next_conversation_id,
            customer_id=customer_id,
            title=title,
            created_at=now,
            updated_at=now,
            last_message_at=now,
        )
        self.next_conversation_id += 1
        self.conversations[row.id] = row
        self.messages[row.id] = []
        return row

    def get_owned_conversation(self, *, conversation_id, customer_id, for_update=False):
        row = self.conversations.get(conversation_id)
        return row if row and row.customer_id == customer_id else None

    def count_messages(self, *, conversation_id):
        return len(self.messages.get(conversation_id, []))

    def list_messages(self, *, conversation_id, limit=20):
        return self.messages.get(conversation_id, [])[-limit:]

    def append_message(self, *, conversation, role, content, metadata=None):
        now = datetime.now(UTC)
        row = NS(
            id=self.next_message_id,
            conversation_id=conversation.id,
            role=role,
            content=content,
            message_metadata=metadata or {},
            created_at=now,
        )
        self.next_message_id += 1
        self.messages[conversation.id].append(row)
        conversation.updated_at = conversation.last_message_at = now
        return row

    def list_conversations(self, *, customer_id, limit=20, offset=0):
        rows = [row for row in self.conversations.values() if row.customer_id == customer_id]
        rows.sort(key=lambda row: row.last_message_at, reverse=True)
        selected = rows[offset : offset + limit]
        return [(row, len(self.messages[row.id])) for row in selected], len(rows)

    def delete_owned_conversation(self, *, conversation_id, customer_id):
        row = self.get_owned_conversation(conversation_id=conversation_id, customer_id=customer_id)
        if row is None:
            return False
        del self.conversations[conversation_id]
        del self.messages[conversation_id]
        return True


class FakeUow:
    def __init__(self, *, articles=None, order=None):
        self.session = FakeSession()
        self.knowledge_articles = FakeKnowledge(articles)
        self.orders = FakeOrders(order)
        self.customer_assistant = FakeAssistantRepository(self.session)

    def commit(self):
        self.session.commit()

    def rollback(self):
        self.session.rollback()


class FakeProvider:
    def __init__(self, content="I found a matching option."):
        self.content = content
        self.calls = []

    def generate(self, *, system_prompt, user_message, context):
        self.calls.append((system_prompt, user_message, context))
        return ProviderCompletion(
            content=self.content,
            provider="fake_provider",
            model="fake-model",
            input_tokens=10,
            output_tokens=8,
        )


class FailingProvider:
    def generate(self, **kwargs):
        raise RuntimeError("provider unavailable")


def settings(**overrides):
    values = dict(
        _env_file=None,
        app_env="test",
        auth_jwt_secret_key=SecretStr("test-only-secret-key-with-at-least-32-bytes"),
        ai_provider="disabled",
        ai_api_key=SecretStr(""),
    )
    values.update(overrides)
    return Settings(**values)


def make_service(*, products=None, articles=None, order=None, config=None, provider=None):
    uow = FakeUow(articles=articles, order=order)
    catalog = FakeCatalog(products)
    service = CustomerAssistantService(
        uow=uow,
        catalog=catalog,
        settings=config or settings(),
        provider=provider,
    )
    return service, uow, catalog


def test_intent_router_separates_order_faq_and_product_requests():
    assert _intent_for("Where is my order COD-ABCD1234?") == "order_lookup"
    assert _intent_for("What is your cash on delivery policy?") == "faq"
    assert _intent_for("Recommend rice for my family") == "product_recommendation"
    assert _intent_for("Show me milk") == "product_discovery"


def test_keyword_and_price_extraction_is_bounded_and_decimal_safe():
    assert _keywords("Please recommend rice under 150 taka") == ["rice"]
    assert _price_bounds("rice under 150 taka") == (None, Decimal("150"))
    assert _price_bounds("snacks between 50 and 125") == (Decimal("50"), Decimal("125"))
    assert _price_bounds("milk above 80") == (Decimal("80"), None)


def test_product_discovery_returns_structured_catalog_grounded_cards_and_logs_no_raw_prompt():
    service, uow, catalog = make_service()
    result = service.reply(principal=principal(), message="Show me premium rice")
    assert result.intent == "product_discovery"
    assert result.response_mode == "grounded_fallback"
    assert result.products[0].name == "Premium Rice"
    assert result.products[0].variants[0].price == Decimal("120.00")
    assert result.products[0].variants[0].is_available is True
    assert "Premium Rice" in result.answer
    assert uow.session.rollbacks == 0 and uow.session.commits >= 3
    run = next(item for item in uow.session.added if isinstance(item, AIRun))
    assert run.requested_by == 31 and run.assistant_type == "customer"
    assert "message_chars=" in run.request_summary
    assert "premium rice" not in run.request_summary.lower()
    assert catalog.calls


def test_product_recommendation_uses_featured_products_when_no_search_term():
    service, _, catalog = make_service()
    result = service.reply(principal=principal(), message="Recommend something")
    assert result.intent == "product_recommendation"
    assert result.products
    assert any(call.get("featured") is True for call in catalog.calls)


def test_product_budget_is_applied_to_server_catalog_results():
    service, _, catalog = make_service(
        products=[product(price="120"), product(8, name="Budget Rice", price="80")]
    )
    result = service.reply(principal=principal(), message="Show rice under 100 taka")
    assert result.products
    assert all(
        variant.price <= Decimal("100") for item in result.products for variant in item.variants
    )


def test_faq_uses_published_knowledge_and_returns_source_reference():
    article = NS(
        id=14,
        title="Cash on delivery",
        category="Payments",
        content="Cash is collected when the order is delivered.",
    )
    service, uow, _ = make_service(articles=[article])
    result = service.reply(principal=principal(), message="What is your cash on delivery policy?")
    assert result.intent == "faq"
    assert "Cash is collected" in result.answer
    assert result.sources[0].source_id == 14
    assert uow.knowledge_articles.queries[0][1] == 3


def test_faq_does_not_invent_policy_when_no_published_article_matches():
    service, _, _ = make_service(articles=[])
    result = service.reply(principal=principal(), message="What is your return policy?")
    assert "couldn't find a matching published help article" in result.answer
    assert result.sources == []


def test_explicit_order_lookup_is_scoped_to_authenticated_customer():
    order = NS(
        id=90,
        customer_id=31,
        order_number="COD-ABCD1234",
        status="out_for_delivery",
        payment_status="unpaid",
        total_amount=Decimal("540.00"),
        currency="BDT",
        created_at=datetime(2026, 11, 19, tzinfo=UTC),
        recipient_phone_snapshot="01700000000",
        address_line1_snapshot="Private address",
    )
    service, uow, _ = make_service(order=order)
    result = service.reply(principal=principal(user_id=31), message="Track order COD-ABCD1234")
    assert result.order is not None and result.order.order_number == "COD-ABCD1234"
    assert result.order.status == "out_for_delivery"
    assert uow.orders.by_number_calls == [("COD-ABCD1234", 31)]
    assert "Private address" not in result.answer
    assert "01700000000" not in result.answer


def test_order_lookup_without_number_uses_only_latest_owned_order():
    order = NS(
        id=90,
        customer_id=31,
        order_number="COD-ABCD1234",
        status="delivered",
        payment_status="paid",
        total_amount=Decimal("540.00"),
        currency="BDT",
        created_at=datetime(2026, 11, 19, tzinfo=UTC),
    )
    service, uow, _ = make_service(order=order)
    result = service.reply(principal=principal(user_id=31), message="Where is my order?")
    assert result.order and result.order.order_number == "COD-ABCD1234"
    assert uow.orders.latest_calls == [(31, 1, 0)]


def test_foreign_or_missing_order_is_not_disclosed():
    foreign_order = NS(
        id=90,
        customer_id=99,
        order_number="COD-ABCD1234",
        status="delivered",
        payment_status="paid",
        total_amount=Decimal("540.00"),
        currency="BDT",
        created_at=datetime(2026, 11, 19, tzinfo=UTC),
    )
    service, _, _ = make_service(order=foreign_order)
    result = service.reply(principal=principal(user_id=31), message="Track COD-ABCD1234")
    assert result.order is None
    assert "couldn't find that order in your account" in result.answer


def test_provider_receives_only_authorized_bounded_context():
    provider = FakeProvider()
    order = NS(
        id=90,
        customer_id=31,
        order_number="COD-ABCD1234",
        status="processing",
        payment_status="unpaid",
        total_amount=Decimal("540.00"),
        currency="BDT",
        created_at=datetime(2026, 11, 19, tzinfo=UTC),
        recipient_phone_snapshot="01700000000",
        address_line1_snapshot="Secret address",
    )
    service, _, _ = make_service(
        order=order,
        config=settings(ai_provider="openai_compatible", ai_api_key=SecretStr("test-key")),
        provider=provider,
    )
    result = service.reply(principal=principal(), message="Where is my order COD-ABCD1234?")
    assert result.response_mode == "provider" and result.provider_status == "configured"
    _, user_message, context = provider.calls[0]
    assert "COD-ABCD1234" in user_message
    serialized = str(context)
    assert "Secret address" not in serialized and "01700000000" not in serialized
    assert "owned_order" in context


def test_provider_failure_degrades_to_grounded_fallback():
    order = NS(
        id=90,
        customer_id=31,
        order_number="COD-ABCD1234",
        status="processing",
        payment_status="unpaid",
        total_amount=Decimal("540.00"),
        currency="BDT",
        created_at=datetime(2026, 11, 19, tzinfo=UTC),
    )
    service, _, _ = make_service(
        order=order,
        config=settings(ai_provider="openai_compatible", ai_api_key=SecretStr("test-key")),
        provider=FailingProvider(),
    )
    result = service.reply(principal=principal(), message="Where is my order COD-ABCD1234?")
    assert result.response_mode == "grounded_fallback"
    assert result.provider_status == "unavailable"
    assert "processing" in result.answer


def test_non_customer_role_is_rejected_at_service_boundary():
    service, _, _ = make_service()
    with pytest.raises(PermissionDeniedError):
        service.reply(principal=principal(role="manager"), message="Show rice")


def test_request_schema_strips_whitespace_and_rejects_extra_or_empty_fields():
    assert CustomerAssistantMessageRequest(message="  show   rice  ").message == "show rice"
    for payload in ({"message": "  "}, {"message": "ok"}, {"message": "show rice", "order_id": 1}):
        with pytest.raises(ValidationError):
            CustomerAssistantMessageRequest(**payload)


def test_customer_assistant_http_endpoint_is_private_authenticated_and_customer_only(app):

    service, _, _ = make_service()
    app.dependency_overrides[get_current_principal] = lambda: principal()
    app.dependency_overrides[get_customer_assistant_service] = lambda: service
    client = TestClient(app)
    response = client.post(
        "/api/v1/customers/me/assistant/message",
        json={"message": "show rice"},
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["products"][0]["name"] == "Premium Rice"
    app.dependency_overrides[get_current_principal] = lambda: principal(role="support")
    denied = client.post("/api/v1/customers/me/assistant/message", json={"message": "show rice"})
    assert denied.status_code == 403
    app.dependency_overrides.clear()


def test_openai_provider_returns_none_without_api_key():
    from app.services.assistant_integration import OpenAICompatibleProvider

    provider = OpenAICompatibleProvider(settings(ai_provider="openai_compatible"))
    assert provider.generate(system_prompt="system", user_message="hello", context={}) is None


def test_openai_compatible_provider_builds_bounded_request_without_exposing_context_elsewhere(
    monkeypatch,
):
    import json

    from app.services.assistant_integration import OpenAICompatibleProvider

    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size=-1):
            return json.dumps(
                {
                    "model": "test-model",
                    "choices": [{"message": {"content": "Grounded answer."}}],
                    "usage": {"prompt_tokens": 9, "completion_tokens": 4},
                }
            ).encode()

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["payload"] = json.loads(request.data)
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    provider = OpenAICompatibleProvider(
        settings(
            ai_provider="openai_compatible",
            ai_api_key=SecretStr("secret-test-key"),
            ai_base_url="https://provider.example/v1",
            ai_model="test-model",
            ai_timeout_seconds=6,
        )
    )
    result = provider.generate(
        system_prompt="system",
        user_message="show rice",
        context={"products": [{"name": "Rice"}]},
    )
    assert result and result.content == "Grounded answer."
    assert result.input_tokens == 9 and result.output_tokens == 4
    assert captured["url"] == "https://provider.example/v1/chat/completions"
    assert captured["payload"]["max_tokens"] == 350
    assert captured["timeout"] == 6
    assert captured["headers"]["Authorization"] == "Bearer secret-test-key"


def test_general_greeting_does_not_trigger_an_unrequested_catalog_search():
    service, _, catalog = make_service()
    result = service.reply(principal=principal(), message="hello")
    assert result.intent == "general"
    assert result.products == []
    assert "help find products" in result.answer
    assert catalog.calls == []
