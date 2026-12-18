"""Operator response playbooks and the lookup that selects one for an alarm."""

from collections.abc import Mapping
from typing import Final

from alarm_simulator.analytics.playbooks import machinery, plant, pumps
from alarm_simulator.analytics.playbooks.generic import GENERIC_PLAYBOOKS
from alarm_simulator.analytics.playbooks.model import Playbook
from alarm_simulator.domain import AlarmType

PLAYBOOKS: Final[Mapping[str, Playbook]] = {
    "Low Suction Pressure": pumps.LOW_SUCTION_PRESSURE,
    "Low Discharge Flow": pumps.LOW_DISCHARGE_FLOW,
    "High Vibration": pumps.HIGH_VIBRATION,
    "High Bearing Temperature": pumps.HIGH_BEARING_TEMPERATURE,
    "Seal Leak Detected": pumps.SEAL_LEAK_DETECTED,
    "Motor Overload": pumps.MOTOR_OVERLOAD,
    "Surge Detected": machinery.SURGE_DETECTED,
    "High Discharge Temperature": machinery.HIGH_DISCHARGE_TEMPERATURE,
    "High Winding Temperature": machinery.HIGH_WINDING_TEMPERATURE,
    "Emergency Stop Activated": machinery.EMERGENCY_STOP_ACTIVATED,
    "Bearing Vibration High": machinery.BEARING_VIBRATION_HIGH,
    "Level Transmitter Fault": plant.LEVEL_TRANSMITTER_FAULT,
    "Valve Position Deviation": plant.VALVE_POSITION_DEVIATION,
    "High Level Switch": plant.HIGH_LEVEL_SWITCH,
    "Boiler Trip": plant.BOILER_TRIP,
}


def find_playbook(alarm_name: str, alarm_type: AlarmType) -> Playbook:
    """Return the playbook for the named alarm, or the generic one for its type."""
    return PLAYBOOKS.get(alarm_name, GENERIC_PLAYBOOKS[alarm_type])
