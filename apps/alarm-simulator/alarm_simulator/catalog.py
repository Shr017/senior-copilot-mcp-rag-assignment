"""The static asset catalogue: 24 assets on three sites and five units.

The catalogue is the single source of asset identity for the simulator. Each
asset takes its design limits, alarms and maintenance strategy from an
equipment profile, and its links to neighbouring assets from the relationship
table below.
"""

from collections.abc import Mapping
from datetime import date
from typing import Final, NamedTuple

from alarm_simulator.domain import Asset, Criticality, RelatedAsset
from alarm_simulator.profiles import PROFILES

_AREA_BY_UNIT: Final = {
    "Unit 1": "Boiler Feedwater",
    "Unit 2": "Steam and Utilities",
    "Unit 3": "Gas Processing",
    "Unit 4": "Distillation",
    "Unit 5": "Crude Handling",
}


class _AssetRow(NamedTuple):
    """One line of the asset table below."""

    asset_id: str
    name: str
    tag: str
    asset_type: str
    site: str
    unit: str
    criticality: str
    profile: str
    manufacturer: str
    model: str
    installed_on: date
    parent_system: str
    description: str


# fmt: off
_ASSET_ROWS: Final = (
    _AssetRow(
        "AST-1001", "Boiler Feed Pump 101", "BFP-101", "pump",
        "NorthPlant", "Unit 1", "A", "boiler_feed_pump",
        "Halden Pumps", "HMB-8x10-13", date(2014, 3, 18),
        "Boiler Feedwater System",
        "Duty multistage centrifugal pump feeding Boiler 2 from the deaerator.",
    ),
    _AssetRow(
        "AST-1002", "Boiler Feed Pump 102", "BFP-102", "pump",
        "NorthPlant", "Unit 1", "A", "boiler_feed_pump",
        "Halden Pumps", "HMB-8x10-13", date(2014, 3, 18),
        "Boiler Feedwater System",
        "Standby multistage centrifugal pump, identical to Boiler Feed Pump 101.",
    ),
    _AssetRow(
        "AST-1003", "Deaerator 110", "DA-110", "vessel",
        "NorthPlant", "Unit 1", "B", "deaerator",
        "Brannock Vessels", "DA-250T", date(2013, 11, 4),
        "Boiler Feedwater System",
        "Spray-tray deaerator and feedwater storage vessel; suction source of the feed pumps.",
    ),
    _AssetRow(
        "AST-1004", "Feedwater Control Valve 115", "FCV-115", "valve",
        "NorthPlant", "Unit 1", "B", "control_valve",
        "Corvane Controls", "GX-6-600", date(2014, 4, 2),
        "Boiler Feedwater System",
        "Drum level control valve on the feedwater line to Boiler 2.",
    ),
    _AssetRow(
        "AST-1005", "Storage Tank 105", "TK-105", "tank",
        "NorthPlant", "Unit 1", "C", "storage_tank",
        "Brannock Vessels", "API650-1200", date(2012, 8, 21),
        "Demineralised Water System",
        "Atmospheric demineralised water storage tank supplying deaerator make-up.",
    ),
    _AssetRow(
        "AST-2001", "Boiler 2", "BLR-200", "boiler",
        "NorthPlant", "Unit 2", "A", "boiler",
        "Ardent Steam", "WT-120-42", date(2013, 9, 30),
        "Steam Generation System",
        "Gas-fired water tube boiler rated at 120 t/h of steam at 42 bar g.",
    ),
    _AssetRow(
        "AST-2002", "Forced Draft Fan 210", "FDF-210", "fan",
        "NorthPlant", "Unit 2", "B", "fan",
        "Tessler Air", "CF-1600", date(2013, 9, 30),
        "Boiler 2 Combustion Air System",
        "Centrifugal fan supplying combustion air to Boiler 2.",
    ),
    _AssetRow(
        "AST-2003", "Air Compressor 201", "AC-201", "compressor",
        "NorthPlant", "Unit 2", "B", "air_compressor",
        "Kestrel Compression", "RS-250", date(2015, 6, 12),
        "Plant Air System",
        "Oil-flooded rotary screw compressor supplying plant air.",
    ),
    _AssetRow(
        "AST-2004", "Instrument Air Compressor 202", "IAC-202", "compressor",
        "NorthPlant", "Unit 2", "A", "air_compressor",
        "Kestrel Compression", "OF-160", date(2015, 6, 12),
        "Instrument Air System",
        "Oil-free rotary screw compressor supplying dry instrument air.",
    ),
    _AssetRow(
        "AST-2005", "Steam Turbine 220", "ST-220", "turbine",
        "NorthPlant", "Unit 2", "A", "turbine",
        "Ardent Steam", "BP-12", date(2013, 10, 14),
        "Steam Turbine Generator",
        "Back-pressure steam turbine driving a 12 MW generator.",
    ),
    _AssetRow(
        "AST-3001", "Process Gas Compressor 301", "PGC-301", "compressor",
        "SouthPlant", "Unit 3", "A", "process_compressor",
        "Kestrel Compression", "BCL-406", date(2016, 2, 9),
        "Process Gas Compression",
        "Multistage centrifugal compressor feeding process gas to Reactor 310.",
    ),
    _AssetRow(
        "AST-3002", "Reactor 310", "RX-310", "reactor",
        "SouthPlant", "Unit 3", "A", "reactor",
        "Brannock Vessels", "FBR-3B", date(2016, 1, 20),
        "Reaction Section",
        "Fixed-bed catalytic reactor with three beds and inter-bed quench.",
    ),
    _AssetRow(
        "AST-3003", "Heat Exchanger 320", "HX-320", "heat_exchanger",
        "SouthPlant", "Unit 3", "B", "heat_exchanger",
        "Tessler Heat Transfer", "AES-900", date(2016, 1, 20),
        "Reaction Section",
        "Shell and tube feed-effluent exchanger downstream of Reactor 310.",
    ),
    _AssetRow(
        "AST-3004", "Recycle Gas Compressor 302", "RGC-302", "compressor",
        "SouthPlant", "Unit 3", "A", "process_compressor",
        "Kestrel Compression", "BCL-304", date(2016, 2, 9),
        "Recycle Gas Loop",
        "Centrifugal compressor returning recycle gas to Reactor 310.",
    ),
    _AssetRow(
        "AST-4001", "Distillation Column 401", "DC-401", "column",
        "SouthPlant", "Unit 4", "A", "column",
        "Brannock Vessels", "TC-40T", date(2015, 5, 5),
        "Distillation Train",
        "Forty-tray atmospheric distillation column.",
    ),
    _AssetRow(
        "AST-4002", "Reflux Drum 402", "RD-402", "vessel",
        "SouthPlant", "Unit 4", "C", "reflux_drum",
        "Brannock Vessels", "HD-18", date(2015, 5, 5),
        "Distillation Train",
        "Horizontal overhead accumulator receiving condensed overheads from Column 401.",
    ),
    _AssetRow(
        "AST-4003", "Reboiler 410", "RB-410", "heat_exchanger",
        "SouthPlant", "Unit 4", "B", "heat_exchanger",
        "Tessler Heat Transfer", "AKT-750", date(2015, 5, 5),
        "Distillation Train",
        "Kettle reboiler heating the bottoms of Column 401 with medium pressure steam.",
    ),
    _AssetRow(
        "AST-4004", "Product Pump 420", "PP-420", "pump",
        "SouthPlant", "Unit 4", "B", "process_pump",
        "Halden Pumps", "OH2-3x4-10", date(2015, 5, 19),
        "Product Rundown System",
        "Single-stage overhung pump sending distillate product to storage.",
    ),
    _AssetRow(
        "AST-5001", "Cooling Tower Fan Motor 501", "CTM-501", "motor",
        "EastRefinery", "Unit 5", "B", "motor",
        "Aldyne Motors", "TEFC-315-90", date(2017, 7, 11),
        "Cooling Water System",
        "90 kW induction motor driving cooling tower cell fan 1.",
    ),
    _AssetRow(
        "AST-5002", "Crude Charge Pump Motor 502", "CPM-502", "motor",
        "EastRefinery", "Unit 5", "A", "motor",
        "Aldyne Motors", "TEFC-450-630", date(2017, 7, 11),
        "Crude Charge System",
        "630 kW medium voltage induction motor driving Crude Charge Pump 510.",
    ),
    _AssetRow(
        "AST-5003", "Conveyor Drive Motor 503", "CDM-503", "motor",
        "EastRefinery", "Unit 5", "C", "motor",
        "Aldyne Motors", "TEFC-250-55", date(2018, 3, 6),
        "Solids Handling System",
        "55 kW induction motor driving the coke conveyor.",
    ),
    _AssetRow(
        "AST-5004", "Crude Charge Pump 510", "CCP-510", "pump",
        "EastRefinery", "Unit 5", "A", "process_pump",
        "Halden Pumps", "BB2-8x10-17", date(2017, 7, 11),
        "Crude Charge System",
        "Between-bearings pump charging desalted crude to the preheat train.",
    ),
    _AssetRow(
        "AST-5005", "Desalter 520", "DS-520", "vessel",
        "EastRefinery", "Unit 5", "B", "desalter",
        "Brannock Vessels", "ED-2S", date(2017, 6, 27),
        "Crude Charge System",
        "Electrostatic desalter removing salt and water from crude.",
    ),
    _AssetRow(
        "AST-5006", "Flare Knockout Drum 530", "FKD-530", "vessel",
        "EastRefinery", "Unit 5", "A", "knockout_drum",
        "Brannock Vessels", "KO-30", date(2017, 6, 27),
        "Flare System",
        "Knockout drum removing liquid from relief gas ahead of the flare.",
    ),
)
# fmt: on

# asset_id, related asset_id, relationship of the related asset to the asset
_RELATIONSHIPS: Final = (
    ("AST-1001", "AST-1002", "standby"),
    ("AST-1001", "AST-1003", "suction_source"),
    ("AST-1001", "AST-1004", "downstream"),
    ("AST-1002", "AST-1001", "standby"),
    ("AST-1002", "AST-1003", "suction_source"),
    ("AST-1002", "AST-1004", "downstream"),
    ("AST-1003", "AST-1005", "upstream"),
    ("AST-1003", "AST-1001", "downstream"),
    ("AST-1003", "AST-1002", "downstream"),
    ("AST-1004", "AST-1001", "upstream"),
    ("AST-1004", "AST-2001", "downstream"),
    ("AST-1005", "AST-1003", "downstream"),
    ("AST-2001", "AST-1004", "upstream"),
    ("AST-2001", "AST-2002", "combustion_air_supply"),
    ("AST-2001", "AST-2005", "downstream"),
    ("AST-2002", "AST-2001", "downstream"),
    ("AST-2003", "AST-2004", "backup_supply"),
    ("AST-2004", "AST-2003", "backup_supply"),
    ("AST-2005", "AST-2001", "upstream"),
    ("AST-3001", "AST-3002", "downstream"),
    ("AST-3001", "AST-3004", "same_gas_loop"),
    ("AST-3002", "AST-3001", "upstream"),
    ("AST-3002", "AST-3003", "downstream"),
    ("AST-3003", "AST-3002", "upstream"),
    ("AST-3004", "AST-3002", "downstream"),
    ("AST-3004", "AST-3001", "same_gas_loop"),
    ("AST-4001", "AST-4002", "downstream"),
    ("AST-4001", "AST-4003", "heat_source"),
    ("AST-4002", "AST-4001", "upstream"),
    ("AST-4002", "AST-4004", "downstream"),
    ("AST-4003", "AST-4001", "downstream"),
    ("AST-4004", "AST-4002", "suction_source"),
    ("AST-5001", "AST-5002", "same_power_bus"),
    ("AST-5002", "AST-5004", "driven_equipment"),
    ("AST-5002", "AST-5001", "same_power_bus"),
    ("AST-5003", "AST-5002", "same_power_bus"),
    ("AST-5004", "AST-5002", "driver"),
    ("AST-5004", "AST-5005", "suction_source"),
    ("AST-5005", "AST-5004", "downstream"),
    ("AST-5006", "AST-5005", "relief_source"),
)


def _related_assets(asset_id: str, rows_by_id: Mapping[str, _AssetRow]) -> tuple[RelatedAsset, ...]:
    return tuple(
        RelatedAsset(
            asset_id=related_id,
            asset_name=rows_by_id[related_id].name,
            tag=rows_by_id[related_id].tag,
            relationship=relationship,
        )
        for owner_id, related_id, relationship in _RELATIONSHIPS
        if owner_id == asset_id
    )


def _build_asset(row: _AssetRow, rows_by_id: Mapping[str, _AssetRow]) -> Asset:
    profile = PROFILES[row.profile]
    return Asset(
        asset_id=row.asset_id,
        asset_name=row.name,
        tag=row.tag,
        asset_type=row.asset_type,
        site=row.site,
        unit=row.unit,
        area=_AREA_BY_UNIT[row.unit],
        criticality=Criticality(row.criticality),
        manufacturer=row.manufacturer,
        model=row.model,
        installed_on=row.installed_on,
        parent_system=row.parent_system,
        description=row.description,
        design_limits=profile.design_limits,
        alarm_setpoints=profile.alarms,
        related_assets=_related_assets(row.asset_id, rows_by_id),
        maintenance_strategy=profile.maintenance_strategy,
    )


def build_catalog() -> tuple[Asset, ...]:
    """Build the asset catalogue, ordered by asset identifier."""
    rows_by_id = {row.asset_id: row for row in _ASSET_ROWS}
    assets = (_build_asset(row, rows_by_id) for row in _ASSET_ROWS)
    return tuple(sorted(assets, key=lambda asset: asset.asset_id))
