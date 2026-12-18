"""Designed scenarios: the alarm patterns the dataset is built to contain.

Each scenario plans the occurrences of one story, for example the cavitation
chain on Boiler Feed Pump 101 or the alarm flood after the Boiler 2 trip. The
stories are what make the analytics worth running: every one of them can be
found again through the public API.

All times are expressed relative to the reference time, so the stories keep
their shape when the dataset is anchored to a different moment.
"""

from collections.abc import Mapping
from typing import Final

from alarm_simulator.scenarios import feed_pumps, floods, machinery, nuisance, standing
from alarm_simulator.scenarios.planning import Scenario

SCENARIOS: Final[Mapping[str, Scenario]] = {
    "bfp_101_cavitation": feed_pumps.bfp_101_cavitation,
    "bfp_102_standby": feed_pumps.bfp_102_standby,
    "boiler_2_trip_flood": floods.boiler_2_trip_flood,
    "instrument_air_upset": floods.instrument_air_upset,
    "process_gas_compressor_trip": floods.process_gas_compressor_trip,
    "unit_1_stale_alarms": nuisance.unit_1_stale_alarms,
    "unit_4_chattering": nuisance.unit_4_chattering,
    "compressor_surges": machinery.compressor_surges,
    "unit_5_motors": machinery.unit_5_motors,
    "east_refinery_active": standing.east_refinery_active,
    "standing_acknowledged": standing.standing_acknowledged,
    "shelved_alarms": standing.shelved_alarms,
}
