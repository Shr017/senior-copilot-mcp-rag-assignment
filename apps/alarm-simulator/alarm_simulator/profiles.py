"""Equipment profiles: the engineering data shared by assets of one kind.

A profile holds the design limits, configured alarms and maintenance strategy
of a class of equipment, for example every boiler feed pump. The catalogue
gives each asset a profile, so two pumps of the same class cannot disagree
about their alarm setpoints.

The boiler feed pump figures match the site operating procedure SOP-BFP-001.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from alarm_simulator.domain import AlarmDefinition, AlarmType, DesignLimit, Direction, Severity

_PROCESS: Final = AlarmType.PROCESS
_SAFETY: Final = AlarmType.SAFETY
_DEVICE: Final = AlarmType.DEVICE
_SYSTEM: Final = AlarmType.SYSTEM
_LOW: Final = Severity.LOW
_MEDIUM: Final = Severity.MEDIUM
_HIGH: Final = Severity.HIGH
_CRITICAL: Final = Severity.CRITICAL

# Relative frequencies of alarms that should not dominate routine operation.
OCCASIONAL: Final = 0.25
RARE: Final = 0.1
SCENARIO_ONLY: Final = 0.0


@dataclass(frozen=True, slots=True)
class EquipmentProfile:
    """Design limits, alarms and maintenance strategy of an equipment class."""

    design_limits: tuple[DesignLimit, ...]
    alarms: tuple[AlarmDefinition, ...]
    maintenance_strategy: str


def _high(
    name: str,
    alarm_type: AlarmType,
    severity: Severity,
    parameter: str,
    unit: str,
    setpoint: float,
    frequency: float = 1.0,
) -> AlarmDefinition:
    """Define an alarm that rings when a measurement rises above its setpoint."""
    return AlarmDefinition(
        name, alarm_type, severity, parameter, unit, setpoint, Direction.HIGH, frequency
    )


def _low(
    name: str,
    alarm_type: AlarmType,
    severity: Severity,
    parameter: str,
    unit: str,
    setpoint: float,
    frequency: float = 1.0,
) -> AlarmDefinition:
    """Define an alarm that rings when a measurement falls below its setpoint."""
    return AlarmDefinition(
        name, alarm_type, severity, parameter, unit, setpoint, Direction.LOW, frequency
    )


def _state(
    name: str,
    alarm_type: AlarmType,
    severity: Severity,
    parameter: str,
    frequency: float = 1.0,
) -> AlarmDefinition:
    """Define a discrete alarm, such as a trip or a switch, with no setpoint."""
    return AlarmDefinition(
        name, alarm_type, severity, parameter, None, None, Direction.STATE, frequency
    )


_CONDITION_BASED: Final = (
    "Condition-based maintenance: monthly vibration survey, quarterly oil analysis "
    "and thermography, overhaul on condition."
)
_TIME_BASED: Final = (
    "Time-based preventive maintenance: quarterly inspection and annual overhaul during "
    "the unit shutdown."
)
_INSPECTION_BASED: Final = (
    "Inspection-based maintenance: annual external inspection and internal inspection "
    "at each statutory interval."
)
_INSTRUMENT_BASED: Final = (
    "Instrument maintenance: six-monthly calibration and stroke test, repair on failure."
)

PROFILES: Final[Mapping[str, EquipmentProfile]] = {
    "boiler_feed_pump": EquipmentProfile(
        design_limits=(
            DesignLimit("Suction pressure, normal operating range", "bar g", 4.5, 6.0),
            DesignLimit("Suction pressure, trip", "bar g", 2.0, None),
            DesignLimit("Suction strainer differential pressure", "bar", None, 0.5),
            DesignLimit("Minimum continuous flow", "percent of rated flow", 35.0, None),
            DesignLimit("Bearing temperature, trip", "C", None, 95.0),
            DesignLimit("Bearing vibration, trip", "mm/s", None, 11.0),
        ),
        alarms=(
            _low("Low Suction Pressure", _PROCESS, _HIGH, "Suction pressure", "bar g", 3.0),
            _low("Low Discharge Flow", _PROCESS, _MEDIUM, "Discharge flow", "percent", 35.0),
            _high("High Vibration", _DEVICE, _CRITICAL, "Bearing vibration", "mm/s", 7.1),
            _high("High Bearing Temperature", _DEVICE, _HIGH, "Bearing temperature", "C", 85.0),
            _state("Seal Leak Detected", _SAFETY, _CRITICAL, "Seal leak detector"),
            _high("Motor Overload", _DEVICE, _MEDIUM, "Motor current", "percent", 110.0),
            _state("Motor Space Heater Fault", _SYSTEM, _LOW, "Space heater circuit"),
        ),
        maintenance_strategy=(
            "Condition-based maintenance: monthly vibration survey, quarterly oil analysis, "
            "suction strainer cleaning every 60 days, overhaul on condition."
        ),
    ),
    "process_pump": EquipmentProfile(
        design_limits=(
            DesignLimit("Discharge pressure, normal operating range", "bar g", 8.0, 14.0),
            DesignLimit("Bearing temperature, trip", "C", None, 95.0),
            DesignLimit("Bearing vibration, trip", "mm/s", None, 11.0),
        ),
        alarms=(
            _low("Low Discharge Pressure", _PROCESS, _HIGH, "Discharge pressure", "bar g", 7.0),
            _high("High Vibration", _DEVICE, _HIGH, "Bearing vibration", "mm/s", 7.1),
            _high("High Bearing Temperature", _DEVICE, _HIGH, "Bearing temperature", "C", 85.0),
            _state("Seal Leak Detected", _SAFETY, _CRITICAL, "Seal leak detector", RARE),
            _high("Motor Overload", _DEVICE, _MEDIUM, "Motor current", "percent", 110.0),
        ),
        maintenance_strategy=_CONDITION_BASED,
    ),
    "deaerator": EquipmentProfile(
        design_limits=(
            DesignLimit("Level, normal operating range", "percent", 60.0, 85.0),
            DesignLimit("Operating pressure", "bar g", 0.2, 1.5),
        ),
        alarms=(
            _low("Low Level", _PROCESS, _HIGH, "Level", "percent", 60.0),
            _high("High Level", _PROCESS, _MEDIUM, "Level", "percent", 90.0),
            _low("Low Pressure", _PROCESS, _MEDIUM, "Pressure", "bar g", 0.2),
        ),
        maintenance_strategy=_INSPECTION_BASED,
    ),
    "control_valve": EquipmentProfile(
        design_limits=(
            DesignLimit("Actuator air supply pressure", "bar g", 4.0, 7.0),
            DesignLimit("Travel", "percent", 0.0, 100.0),
        ),
        alarms=(
            _high(
                "Valve Position Deviation",
                _DEVICE,
                _MEDIUM,
                "Position deviation",
                "percent",
                5.0,
                SCENARIO_ONLY,
            ),
            _low("Low Actuator Air Pressure", _DEVICE, _MEDIUM, "Air supply", "bar g", 4.0),
            _state("Positioner Fault", _SYSTEM, _LOW, "Positioner diagnostics"),
        ),
        maintenance_strategy=_INSTRUMENT_BASED,
    ),
    "storage_tank": EquipmentProfile(
        design_limits=(DesignLimit("Level, normal operating range", "percent", 15.0, 90.0),),
        alarms=(
            _state(
                "Level Transmitter Fault",
                _SYSTEM,
                _LOW,
                "Level transmitter diagnostics",
                SCENARIO_ONLY,
            ),
            _high("High Level", _PROCESS, _MEDIUM, "Level", "percent", 90.0),
            _low("Low Level", _PROCESS, _LOW, "Level", "percent", 15.0),
        ),
        maintenance_strategy=_INSPECTION_BASED,
    ),
    "boiler": EquipmentProfile(
        design_limits=(
            DesignLimit("Steam pressure", "bar g", 36.0, 44.0),
            DesignLimit("Drum level", "percent", 30.0, 75.0),
            DesignLimit("Furnace pressure", "mbar", -2.0, 5.0),
        ),
        alarms=(
            _state("Boiler Trip", _SAFETY, _CRITICAL, "Master fuel trip", SCENARIO_ONLY),
            _state("Flame Failure", _SAFETY, _CRITICAL, "Flame scanner", RARE),
            _low("Low Drum Level", _PROCESS, _HIGH, "Drum level", "percent", 30.0),
            _high("High Drum Level", _PROCESS, _MEDIUM, "Drum level", "percent", 75.0),
            _high("High Steam Pressure", _PROCESS, _HIGH, "Steam pressure", "bar g", 42.0),
            _high("High Furnace Pressure", _PROCESS, _MEDIUM, "Furnace pressure", "mbar", 5.0),
            _low("Low Feedwater Flow", _PROCESS, _MEDIUM, "Feedwater flow", "t/h", 40.0),
            _state("Burner Management System Fault", _SYSTEM, _MEDIUM, "BMS diagnostics", RARE),
        ),
        maintenance_strategy=_INSPECTION_BASED,
    ),
    "fan": EquipmentProfile(
        design_limits=(
            DesignLimit("Bearing vibration, trip", "mm/s", None, 11.0),
            DesignLimit("Bearing temperature, trip", "C", None, 95.0),
        ),
        alarms=(
            _high("High Vibration", _DEVICE, _HIGH, "Bearing vibration", "mm/s", 7.1),
            _high("High Bearing Temperature", _DEVICE, _HIGH, "Bearing temperature", "C", 85.0),
            _high("Motor Overload", _DEVICE, _MEDIUM, "Motor current", "percent", 110.0),
            _low("Low Air Flow", _PROCESS, _HIGH, "Combustion air flow", "percent", 40.0),
        ),
        maintenance_strategy=_TIME_BASED,
    ),
    "air_compressor": EquipmentProfile(
        design_limits=(
            DesignLimit("Discharge pressure", "bar g", 6.5, 8.5),
            DesignLimit("Discharge temperature, trip", "C", None, 120.0),
            DesignLimit("Lube oil pressure, trip", "bar g", 1.0, None),
        ),
        alarms=(
            _high(
                "High Discharge Temperature", _PROCESS, _HIGH, "Discharge temperature", "C", 110.0
            ),
            _low("Low Discharge Pressure", _PROCESS, _MEDIUM, "Discharge pressure", "bar g", 6.5),
            _low("Low Lube Oil Pressure", _DEVICE, _HIGH, "Lube oil pressure", "bar g", 1.5),
            _high("High Vibration", _DEVICE, _HIGH, "Bearing vibration", "mm/s", 7.1),
            _state("Dryer Fault", _SYSTEM, _LOW, "Air dryer diagnostics"),
        ),
        maintenance_strategy=_TIME_BASED,
    ),
    "process_compressor": EquipmentProfile(
        design_limits=(
            DesignLimit("Discharge temperature, trip", "C", None, 150.0),
            DesignLimit("Lube oil pressure, trip", "bar g", 0.8, None),
            DesignLimit("Surge margin", "percent", 10.0, None),
            DesignLimit("Shaft vibration, trip", "mm/s", None, 11.0),
        ),
        alarms=(
            _low("Surge Detected", _PROCESS, _HIGH, "Surge margin", "percent", 10.0, SCENARIO_ONLY),
            _high(
                "High Discharge Temperature", _PROCESS, _HIGH, "Discharge temperature", "C", 135.0
            ),
            _low(
                "Low Lube Oil Pressure",
                _DEVICE,
                _CRITICAL,
                "Lube oil pressure",
                "bar g",
                1.2,
                OCCASIONAL,
            ),
            _high("High Vibration", _DEVICE, _CRITICAL, "Shaft vibration", "mm/s", 7.1, OCCASIONAL),
            _low(
                "Low Seal Gas Differential Pressure",
                _SAFETY,
                _HIGH,
                "Seal gas differential pressure",
                "bar",
                0.3,
            ),
            _state("Anti-Surge Controller Fault", _SYSTEM, _MEDIUM, "Controller diagnostics", RARE),
        ),
        maintenance_strategy=_CONDITION_BASED,
    ),
    "turbine": EquipmentProfile(
        design_limits=(
            DesignLimit("Inlet steam pressure", "bar g", 38.0, 44.0),
            DesignLimit("Bearing temperature, trip", "C", None, 105.0),
            DesignLimit("Shaft vibration, trip", "mm/s", None, 11.0),
        ),
        alarms=(
            _state("Turbine Trip", _SAFETY, _CRITICAL, "Trip relay", SCENARIO_ONLY),
            _high("High Vibration", _DEVICE, _CRITICAL, "Shaft vibration", "mm/s", 7.1, OCCASIONAL),
            _high("High Bearing Temperature", _DEVICE, _HIGH, "Bearing temperature", "C", 95.0),
            _low("Low Inlet Steam Pressure", _PROCESS, _MEDIUM, "Inlet pressure", "bar g", 38.0),
            _high("High Exhaust Temperature", _PROCESS, _MEDIUM, "Exhaust temperature", "C", 120.0),
            _state("Governor Fault", _SYSTEM, _MEDIUM, "Governor diagnostics", RARE),
        ),
        maintenance_strategy=_CONDITION_BASED,
    ),
    "reactor": EquipmentProfile(
        design_limits=(
            DesignLimit("Bed temperature", "C", 340.0, 395.0),
            DesignLimit("Operating pressure", "bar g", 45.0, 60.0),
        ),
        alarms=(
            _high(
                "High Reactor Temperature",
                _PROCESS,
                _CRITICAL,
                "Bed temperature",
                "C",
                385.0,
                OCCASIONAL,
            ),
            _high("High Reactor Pressure", _SAFETY, _CRITICAL, "Pressure", "bar g", 58.0, RARE),
            _high(
                "High Bed Differential Temperature",
                _PROCESS,
                _HIGH,
                "Bed differential temperature",
                "C",
                25.0,
            ),
            _low("Low Feed Flow", _PROCESS, _MEDIUM, "Feed flow", "m3/h", 60.0),
            _state("Quench Valve Fault", _SYSTEM, _MEDIUM, "Quench valve diagnostics", RARE),
        ),
        maintenance_strategy=_INSPECTION_BASED,
    ),
    "heat_exchanger": EquipmentProfile(
        design_limits=(
            DesignLimit("Shell side differential pressure", "bar", None, 1.5),
            DesignLimit("Outlet temperature", "C", 120.0, 180.0),
        ),
        alarms=(
            _high("High Outlet Temperature", _PROCESS, _MEDIUM, "Outlet temperature", "C", 175.0),
            _low("Low Outlet Temperature", _PROCESS, _LOW, "Outlet temperature", "C", 125.0),
            _high(
                "High Differential Pressure",
                _PROCESS,
                _MEDIUM,
                "Shell side differential pressure",
                "bar",
                1.2,
            ),
        ),
        maintenance_strategy=(
            "Time-based preventive maintenance: bundle cleaning at each unit shutdown, "
            "sooner if the differential pressure trend calls for it."
        ),
    ),
    "column": EquipmentProfile(
        design_limits=(
            DesignLimit("Top pressure", "bar g", 1.2, 2.6),
            DesignLimit("Column differential pressure", "bar", None, 0.4),
        ),
        alarms=(
            _high("High Column Pressure", _PROCESS, _HIGH, "Top pressure", "bar g", 2.4),
            _high(
                "High Differential Pressure",
                _PROCESS,
                _HIGH,
                "Column differential pressure",
                "bar",
                0.35,
            ),
            _low("Low Reflux Flow", _PROCESS, _MEDIUM, "Reflux flow", "m3/h", 18.0),
            _high("High Bottoms Level", _PROCESS, _MEDIUM, "Bottoms level", "percent", 85.0),
            _low("Low Tray Temperature", _PROCESS, _LOW, "Tray 12 temperature", "C", 96.0),
        ),
        maintenance_strategy=_INSPECTION_BASED,
    ),
    "reflux_drum": EquipmentProfile(
        design_limits=(
            DesignLimit("Level, normal operating range", "percent", 20.0, 80.0),
            DesignLimit("Operating pressure", "bar g", 0.8, 2.2),
        ),
        alarms=(
            _state("High Level Switch", _PROCESS, _MEDIUM, "Level switch", SCENARIO_ONLY),
            _low("Low Level", _PROCESS, _MEDIUM, "Level", "percent", 20.0),
            _high("High Pressure", _PROCESS, _MEDIUM, "Pressure", "bar g", 2.0),
        ),
        maintenance_strategy=_INSPECTION_BASED,
    ),
    "motor": EquipmentProfile(
        design_limits=(
            DesignLimit("Winding temperature, trip", "C", None, 145.0),
            DesignLimit("Bearing vibration, trip", "mm/s", None, 7.1),
            DesignLimit("Load", "percent of full load current", None, 110.0),
        ),
        alarms=(
            _high("High Winding Temperature", _DEVICE, _HIGH, "Winding temperature", "C", 130.0),
            _high("Motor Overload", _DEVICE, _MEDIUM, "Motor current", "percent", 110.0),
            _high("Bearing Vibration High", _DEVICE, _HIGH, "Bearing vibration", "mm/s", 4.5),
            _state("Emergency Stop Activated", _SAFETY, _CRITICAL, "Emergency stop", RARE),
            _state("Drive Communication Failure", _SYSTEM, _LOW, "Drive communication"),
        ),
        maintenance_strategy=(
            "Condition-based maintenance: monthly vibration survey, annual insulation "
            "resistance test, bearing regreasing every 2000 running hours."
        ),
    ),
    "desalter": EquipmentProfile(
        design_limits=(
            DesignLimit("Interface level", "percent", 30.0, 70.0),
            DesignLimit("Operating pressure", "bar g", 8.0, 14.0),
        ),
        alarms=(
            _high("High Interface Level", _PROCESS, _MEDIUM, "Interface level", "percent", 70.0),
            _low("Low Interface Level", _PROCESS, _MEDIUM, "Interface level", "percent", 30.0),
            _high("High Pressure", _SAFETY, _HIGH, "Pressure", "bar g", 14.0, RARE),
            _state("Transformer Trip", _DEVICE, _HIGH, "Grid transformer"),
        ),
        maintenance_strategy=_INSPECTION_BASED,
    ),
    "knockout_drum": EquipmentProfile(
        design_limits=(DesignLimit("Liquid level", "percent", None, 60.0),),
        alarms=(
            _high("High Level", _SAFETY, _CRITICAL, "Liquid level", "percent", 60.0, OCCASIONAL),
            _state("Pump-Out Failure", _DEVICE, _HIGH, "Pump-out pump"),
            _high("Level Transmitter Deviation", _SYSTEM, _LOW, "Level deviation", "percent", 5.0),
        ),
        maintenance_strategy=_INSPECTION_BASED,
    ),
}
