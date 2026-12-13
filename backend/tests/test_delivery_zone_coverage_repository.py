"""Repository query semantics and uniqueness using a disposable SQLite connection.

SQLite is not a replacement for PostgreSQL integration. It exercises the basic
read predicates and relational contract offline without touching app data.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.delivery import DeliveryZone, DeliveryZoneCoverage
from app.repositories.delivery import DeliveryZoneCoverageRepository


@pytest.fixture
def session():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    # The original PostgreSQL zone model uses now() server defaults. Provide a
    # local SQLite equivalent for isolated predicate/index tests only.
    event.listen(
        engine,
        "connect",
        lambda connection, _: connection.create_function("now", 0, lambda: "2026-11-18 00:00:00"),
    )
    DeliveryZone.__table__.create(engine)
    DeliveryZoneCoverage.__table__.create(engine)
    try:
        with Session(engine, expire_on_commit=False) as current:
            yield current
    finally:
        engine.dispose()


def zone(zone_id, active=True):
    return DeliveryZone(
        id=zone_id,
        name=f"Zone {zone_id}",
        code=f"Z{zone_id}",
        is_active=active,
    )


def coverage(rule_id, zone_id, city="dhaka", area=None, postal=None, active=True):
    return DeliveryZoneCoverage(
        id=rule_id,
        delivery_zone_id=zone_id,
        city_key=city,
        area_key=area,
        postal_code_key=postal,
        is_active=active,
    )


def test_active_zone_and_rule_scoped_by_exact_city(session):
    session.add_all(
        [
            zone(1),
            zone(2, active=False),
            zone(3),
            coverage(11, 1, area="uttara"),
            coverage(12, 1, city="chattogram"),
            coverage(13, 2, area="gulshan"),
            coverage(14, 3, area="banani", active=False),
        ]
    )
    session.commit()
    repo = DeliveryZoneCoverageRepository(session)
    matches = repo.list_active_for_city(city_key="dhaka")
    assert [(r.id, z.id) for r, z in matches] == [(11, 1)]
    assert repo.has_any_active_coverage() is True


def test_no_active_rules_does_not_report_configured(session):
    session.add_all([zone(1, active=False), coverage(1, 1)])
    session.commit()
    repo = DeliveryZoneCoverageRepository(session)
    assert repo.list_active_for_city(city_key="dhaka") == []
    assert repo.has_any_active_coverage() is False


def test_duplicate_rules_with_null_keys_are_rejected_by_expression_index(session):
    session.add_all([zone(1), coverage(1, 1, area="uttara")])
    session.commit()
    session.add(coverage(2, 1, area="uttara"))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()
    assert len(DeliveryZoneCoverageRepository(session).list_active_for_city(city_key="dhaka")) == 1


def test_same_city_can_have_distinct_area_rules_and_rules_for_other_zones(session):
    session.add_all(
        [
            zone(1),
            zone(2),
            coverage(1, 1, area="uttara"),
            coverage(2, 1, area="gulshan"),
            coverage(3, 2, area="uttara"),
        ]
    )
    session.commit()
    assert len(DeliveryZoneCoverageRepository(session).list_active_for_city(city_key="dhaka")) == 3


def test_blank_city_rule_cannot_be_inserted(session):
    session.add(zone(1))
    session.commit()
    session.add(coverage(1, 1, city="   "))
    with pytest.raises(IntegrityError):
        session.commit()
