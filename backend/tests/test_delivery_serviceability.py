"""Part 7 exact-match business rules: no fuzzy locality inference."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.services.delivery_serviceability import (
    DeliveryServiceabilityResolver,
    normalize_locality,
    normalize_postal_code,
)


def rule(zone_id, *, city="dhaka", area=None, postal=None, active=True):
    return (
        SimpleNamespace(city_key=city, area_key=area, postal_code_key=postal, is_active=active),
        SimpleNamespace(id=zone_id, code=f"Z{zone_id}", name=f"Zone {zone_id}", is_active=True),
    )


class FakeCoverage:
    def __init__(self, *rows, active_count=None):
        self.rows = list(rows)
        self.active_count = active_count
        self.city_calls = []
        self.configured_calls = 0

    def list_active_for_city(self, *, city_key):
        self.city_calls.append(city_key)
        return [
            (r, z) for r, z in self.rows if r.city_key == city_key and r.is_active and z.is_active
        ]

    def has_any_active_coverage(self):
        self.configured_calls += 1
        return bool(self.rows) if self.active_count is None else self.active_count > 0


def check(repo, *, city="Dhaka", area="Uttara", postal_code="1230"):
    return DeliveryServiceabilityResolver(repo).check(city=city, area=area, postal_code=postal_code)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("  DHAKA  ", "dhaka"),
        ("Dhaka\tNorth", "dhaka north"),
        ("ＤＨＡＫＡ", "dhaka"),
        (None, None),
        (" \t ", None),
    ],
)
def test_locality_normalization(raw, expected):
    assert normalize_locality(raw) == expected


@pytest.mark.parametrize("raw,expected", [("12 30", "1230"), ("ab- 12", "AB-12"), (None, None)])
def test_postal_normalization(raw, expected):
    assert normalize_postal_code(raw) == expected


def test_matching_is_exact_and_case_insensitive():
    repo = FakeCoverage(rule(2, area="uttara", postal="1230"))
    result = check(repo, city="  DHAKA ", area=" UtTaRa ", postal_code="12 30")
    assert result.serviceable is True and result.reason == "SERVICEABLE"
    assert (result.zone_id, result.zone_code, result.zone_name) == (2, "Z2", "Zone 2")
    assert repo.city_calls == ["dhaka"]
    assert repo.configured_calls == 0


def test_unknown_locality_and_postal_do_not_guess_a_matching_zone():
    repo = FakeCoverage(rule(1, area="uttara", postal="1230"))
    for kwargs in [
        {"area": "Uttara Sector 3"},
        {"postal_code": "1231"},
        {"city": "Dhaka City"},
        {"area": None},
        {"postal_code": None},
    ]:
        result = check(repo, **kwargs)
        assert result.serviceable is False
        assert result.reason == "OUTSIDE_DELIVERY_AREA"
        assert result.zone_id is None


def test_empty_configuration_is_distinct_from_outside_coverage():
    assert check(FakeCoverage(active_count=0)).reason == "COVERAGE_NOT_CONFIGURED"
    assert check(FakeCoverage(active_count=1)).reason == "OUTSIDE_DELIVERY_AREA"


def test_more_specific_rule_takes_precedence_over_city_only_and_single_fields():
    repo = FakeCoverage(
        rule(1),
        rule(2, area="uttara"),
        rule(3, postal="1230"),
        rule(4, area="uttara", postal="1230"),
    )
    assert check(repo).zone_id == 4
    assert check(repo, postal_code=None).zone_id == 2
    assert check(repo, area=None).zone_id == 3
    assert check(repo, area=None, postal_code=None).zone_id == 1


def test_city_only_rule_is_an_explicit_whole_city_grant_not_a_guess():
    result = check(FakeCoverage(rule(1)), area="Unlisted district", postal_code=None)
    assert result.serviceable is True and result.zone_id == 1


def test_two_equally_specific_zones_fail_closed_without_leaking_identity():
    repo = FakeCoverage(rule(1, area="uttara"), rule(2, postal="1230"))
    result = check(repo)
    assert result.reason == "AMBIGUOUS_COVERAGE"
    assert result.serviceable is False
    assert result.zone_id is result.zone_name is result.zone_code is None


def test_repeated_matching_rules_in_one_zone_do_not_create_false_ambiguity():
    repo = FakeCoverage(rule(2, area="uttara"), rule(2, area="uttara"))
    assert check(repo).zone_id == 2


def test_inactive_zone_or_rule_do_not_make_address_serviceable():
    r, z = rule(1)
    z.is_active = False
    repo = FakeCoverage((r, z))
    assert check(repo).serviceable is False
    r, z = rule(2)
    r.is_active = False
    assert check(FakeCoverage((r, z))).serviceable is False


def test_zone_change_is_visible_on_next_request_without_address_mutation():
    r, z = rule(1, area="uttara")
    repo = FakeCoverage((r, z))
    assert check(repo).serviceable
    r.is_active = False
    assert check(repo).serviceable is False
    r.is_active = True
    z.is_active = False
    assert check(repo).serviceable is False


def test_required_city_fails_closed():
    with pytest.raises(ValueError):
        check(FakeCoverage(rule(1)), city=" \t ")
