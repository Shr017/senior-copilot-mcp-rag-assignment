"""Tests for the static asset catalogue."""

import pytest

from alarm_simulator.catalog import build_catalog
from alarm_simulator.domain import Asset, Direction

# The canonical asset table: id, name, tag, type, site, unit, criticality.
CANONICAL_ASSETS = [
    ("AST-1001", "Boiler Feed Pump 101", "BFP-101", "pump", "NorthPlant", "Unit 1", "A"),
    ("AST-1002", "Boiler Feed Pump 102", "BFP-102", "pump", "NorthPlant", "Unit 1", "A"),
    ("AST-1003", "Deaerator 110", "DA-110", "vessel", "NorthPlant", "Unit 1", "B"),
    ("AST-1004", "Feedwater Control Valve 115", "FCV-115", "valve", "NorthPlant", "Unit 1", "B"),
    ("AST-1005", "Storage Tank 105", "TK-105", "tank", "NorthPlant", "Unit 1", "C"),
    ("AST-2001", "Boiler 2", "BLR-200", "boiler", "NorthPlant", "Unit 2", "A"),
    ("AST-2002", "Forced Draft Fan 210", "FDF-210", "fan", "NorthPlant", "Unit 2", "B"),
    ("AST-2003", "Air Compressor 201", "AC-201", "compressor", "NorthPlant", "Unit 2", "B"),
    (
        "AST-2004",
        "Instrument Air Compressor 202",
        "IAC-202",
        "compressor",
        "NorthPlant",
        "Unit 2",
        "A",
    ),
    ("AST-2005", "Steam Turbine 220", "ST-220", "turbine", "NorthPlant", "Unit 2", "A"),
    (
        "AST-3001",
        "Process Gas Compressor 301",
        "PGC-301",
        "compressor",
        "SouthPlant",
        "Unit 3",
        "A",
    ),
    ("AST-3002", "Reactor 310", "RX-310", "reactor", "SouthPlant", "Unit 3", "A"),
    ("AST-3003", "Heat Exchanger 320", "HX-320", "heat_exchanger", "SouthPlant", "Unit 3", "B"),
    (
        "AST-3004",
        "Recycle Gas Compressor 302",
        "RGC-302",
        "compressor",
        "SouthPlant",
        "Unit 3",
        "A",
    ),
    ("AST-4001", "Distillation Column 401", "DC-401", "column", "SouthPlant", "Unit 4", "A"),
    ("AST-4002", "Reflux Drum 402", "RD-402", "vessel", "SouthPlant", "Unit 4", "C"),
    ("AST-4003", "Reboiler 410", "RB-410", "heat_exchanger", "SouthPlant", "Unit 4", "B"),
    ("AST-4004", "Product Pump 420", "PP-420", "pump", "SouthPlant", "Unit 4", "B"),
    ("AST-5001", "Cooling Tower Fan Motor 501", "CTM-501", "motor", "EastRefinery", "Unit 5", "B"),
    ("AST-5002", "Crude Charge Pump Motor 502", "CPM-502", "motor", "EastRefinery", "Unit 5", "A"),
    ("AST-5003", "Conveyor Drive Motor 503", "CDM-503", "motor", "EastRefinery", "Unit 5", "C"),
    ("AST-5004", "Crude Charge Pump 510", "CCP-510", "pump", "EastRefinery", "Unit 5", "A"),
    ("AST-5005", "Desalter 520", "DS-520", "vessel", "EastRefinery", "Unit 5", "B"),
    ("AST-5006", "Flare Knockout Drum 530", "FKD-530", "vessel", "EastRefinery", "Unit 5", "A"),
]


@pytest.fixture(scope="module")
def catalog() -> tuple[Asset, ...]:
    return build_catalog()


def test_build_catalog_matches_the_canonical_asset_table(catalog: tuple[Asset, ...]) -> None:
    rows = [
        (a.asset_id, a.asset_name, a.tag, a.asset_type, a.site, a.unit, a.criticality.value)
        for a in catalog
    ]

    assert rows == CANONICAL_ASSETS


def test_build_catalog_gives_every_asset_complete_metadata(catalog: tuple[Asset, ...]) -> None:
    for asset in catalog:
        assert asset.manufacturer, asset.tag
        assert asset.model, asset.tag
        assert asset.parent_system, asset.tag
        assert asset.description, asset.tag
        assert asset.maintenance_strategy, asset.tag
        assert asset.design_limits, asset.tag
        assert asset.alarm_setpoints, asset.tag
        assert asset.related_assets, asset.tag


def test_build_catalog_links_related_assets_to_real_assets(catalog: tuple[Asset, ...]) -> None:
    names_by_id = {asset.asset_id: (asset.asset_name, asset.tag) for asset in catalog}

    for asset in catalog:
        for related in asset.related_assets:
            assert related.asset_id != asset.asset_id
            assert names_by_id[related.asset_id] == (related.asset_name, related.tag)


def test_build_catalog_defines_setpoints_consistently(catalog: tuple[Asset, ...]) -> None:
    for asset in catalog:
        names = [definition.alarm_name for definition in asset.alarm_setpoints]
        assert len(names) == len(set(names)), asset.tag
        for definition in asset.alarm_setpoints:
            is_discrete = definition.direction is Direction.STATE
            assert (definition.setpoint is None) == is_discrete, definition.alarm_name
            assert (definition.unit is None) == is_discrete, definition.alarm_name
            assert definition.relative_frequency >= 0


def test_boiler_feed_pump_metadata_states_the_procedure_limits(
    catalog: tuple[Asset, ...],
) -> None:
    pump = next(asset for asset in catalog if asset.tag == "BFP-101")
    limits = {limit.parameter: (limit.low, limit.high) for limit in pump.design_limits}
    setpoints = {d.alarm_name: d.setpoint for d in pump.alarm_setpoints}
    related = {link.relationship: link.tag for link in pump.related_assets}

    assert limits["Suction pressure, normal operating range"] == (4.5, 6.0)
    assert limits["Suction pressure, trip"] == (2.0, None)
    assert limits["Suction strainer differential pressure"] == (None, 0.5)
    assert limits["Minimum continuous flow"] == (35.0, None)
    assert limits["Bearing temperature, trip"] == (None, 95.0)
    assert limits["Bearing vibration, trip"] == (None, 11.0)
    assert setpoints["Low Suction Pressure"] == 3.0
    assert setpoints["High Bearing Temperature"] == 85.0
    assert setpoints["High Vibration"] == 7.1
    assert related["standby"] == "BFP-102"
    assert related["suction_source"] == "DA-110"
    assert "strainer cleaning every 60 days" in pump.maintenance_strategy


def test_asset_alarm_definition_rejects_an_unknown_alarm(catalog: tuple[Asset, ...]) -> None:
    with pytest.raises(KeyError, match="no alarm named"):
        catalog[0].alarm_definition("No Such Alarm")
