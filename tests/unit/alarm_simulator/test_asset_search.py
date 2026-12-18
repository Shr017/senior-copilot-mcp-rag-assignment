"""Tests for free-text asset search."""

import pytest

from alarm_simulator.asset_search import match_score, search_assets
from alarm_simulator.catalog import build_catalog
from alarm_simulator.domain import Asset


@pytest.fixture(scope="module")
def catalog() -> tuple[Asset, ...]:
    return build_catalog()


def tags(
    catalog: tuple[Asset, ...],
    query: str,
    *,
    site: str | None = None,
    unit: str | None = None,
    asset_type: str | None = None,
) -> list[str]:
    result = search_assets(
        catalog, query, site=site, unit=unit, asset_type=asset_type, limit=len(catalog)
    )
    return [match.asset.tag for match in result.matches]


def test_search_assets_finds_an_exact_name_first(catalog: tuple[Asset, ...]) -> None:
    result = search_assets(catalog, "boiler feed pump 101", limit=10)

    assert [match.asset.asset_id for match in result.matches] == ["AST-1001"]
    assert result.matches[0].match_score == 1.0
    assert result.total == 1


def test_search_assets_requires_every_word(catalog: tuple[Asset, ...]) -> None:
    assert tags(catalog, "boiler feed pump") == ["BFP-101", "BFP-102"]
    assert tags(catalog, "boiler feed pump 999") == []


def test_search_assets_matches_the_tag(catalog: tuple[Asset, ...]) -> None:
    assert tags(catalog, "bfp-102") == ["BFP-102"]
    assert tags(catalog, "RD-4") == ["RD-402"]


def test_search_assets_matches_the_asset_type(catalog: tuple[Asset, ...]) -> None:
    assert tags(catalog, "vessel") == ["DA-110", "RD-402", "DS-520", "FKD-530"]
    assert tags(catalog, "heat exchanger")[0] == "HX-320"
    assert "RB-410" in tags(catalog, "heat exchanger")


def test_search_assets_orders_by_score_then_identifier(catalog: tuple[Asset, ...]) -> None:
    assert tags(catalog, "compressor") == ["AC-201", "IAC-202", "PGC-301", "RGC-302"]
    assert tags(catalog, "boiler") == ["BFP-101", "BFP-102", "BLR-200", "RB-410"]


def test_search_assets_puts_a_better_score_before_a_lower_identifier(
    catalog: tuple[Asset, ...],
) -> None:
    found = tags(catalog, "2")

    assert found[0] == "BLR-200"
    assert found.index("BLR-200") < found.index("BFP-102")


def test_search_assets_ranks_a_name_match_above_a_type_match(catalog: tuple[Asset, ...]) -> None:
    by_tag = {asset.tag: asset for asset in catalog}

    assert match_score("motor", by_tag["CTM-501"]) == 1.0
    assert match_score("heat", by_tag["RB-410"]) == 0.5
    assert match_score("comp", by_tag["AC-201"]) == 0.75
    assert match_score("motor pump", by_tag["CTM-501"]) is None
    assert match_score("   ", by_tag["CTM-501"]) is None


def test_search_assets_filters_by_site_unit_and_type(catalog: tuple[Asset, ...]) -> None:
    assert tags(catalog, "motor", unit="Unit 5") == ["CTM-501", "CPM-502", "CDM-503"]
    assert tags(catalog, "pump", site="eastrefinery") == ["CPM-502", "CCP-510"]
    assert tags(catalog, "pump", asset_type="motor") == ["CPM-502"]
    assert tags(catalog, "pump", site="NorthPlant", unit="Unit 2") == []


def test_search_assets_limits_results_but_reports_the_total(catalog: tuple[Asset, ...]) -> None:
    result = search_assets(catalog, "compressor", limit=2)

    assert [match.asset.tag for match in result.matches] == ["AC-201", "IAC-202"]
    assert result.total == 4
