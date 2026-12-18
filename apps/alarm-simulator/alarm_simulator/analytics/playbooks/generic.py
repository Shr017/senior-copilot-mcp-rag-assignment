"""Fallback playbooks, one per alarm type, for alarms without a specific one."""

from collections.abc import Mapping
from typing import Final

from alarm_simulator.analytics.playbooks.model import (
    Cause,
    Likelihood,
    Playbook,
    PlaybookStep,
    StepCategory,
)
from alarm_simulator.domain import AlarmType

_IMMEDIATE: Final = StepCategory.IMMEDIATE
_DIAGNOSTIC: Final = StepCategory.DIAGNOSTIC
_CORRECTIVE: Final = StepCategory.CORRECTIVE
_HIGH: Final = Likelihood.HIGH
_MEDIUM: Final = Likelihood.MEDIUM
_LOW: Final = Likelihood.LOW

GENERIC_PLAYBOOKS: Final[Mapping[AlarmType, Playbook]] = {
    AlarmType.PROCESS: Playbook(
        steps=(
            PlaybookStep(
                _IMMEDIATE,
                "Check the measurement at {tag} against its setpoint and its recent trend.",
                "The trend shows whether the deviation is growing or recovering.",
            ),
            PlaybookStep(
                _DIAGNOSTIC,
                "Check the controllers and valves that act on this measurement.",
                "A process deviation usually follows a control or supply disturbance.",
            ),
            PlaybookStep(
                _CORRECTIVE,
                "Bring the process back inside its operating range following the unit "
                "operating procedure.",
                "Operation outside the range risks a trip or off-specification product.",
            ),
        ),
        causes=(
            Cause("Process disturbance upstream or downstream", _HIGH),
            Cause("Control loop not acting as expected", _MEDIUM),
            Cause("Faulty measurement", _LOW),
        ),
    ),
    AlarmType.SAFETY: Playbook(
        steps=(
            PlaybookStep(
                _IMMEDIATE,
                "Confirm that people are safe and that the protective action at {tag} "
                "has taken place.",
                "A safety alarm takes priority over production.",
            ),
            PlaybookStep(
                _DIAGNOSTIC,
                "Find the initiating condition before resetting anything.",
                "Resetting without the cause invites a repeat.",
            ),
            PlaybookStep(
                _CORRECTIVE,
                "Inform the shift supervisor and restart only with approval.",
                "Restart after a safety event needs authorisation.",
            ),
        ),
        causes=(
            Cause("Real unsafe process condition", _HIGH),
            Cause("Faulty safety instrument", _LOW),
        ),
    ),
    AlarmType.DEVICE: Playbook(
        steps=(
            PlaybookStep(
                _IMMEDIATE,
                "Check {tag} locally for abnormal noise, heat, smell or leakage.",
                "A local check confirms whether the equipment is in distress.",
            ),
            PlaybookStep(
                _DIAGNOSTIC,
                "Check lubrication, cooling and load.",
                "These account for most equipment condition alarms.",
            ),
            PlaybookStep(
                _CORRECTIVE,
                "If the condition worsens, change over to {standby} and raise a work order.",
                "Planned intervention is cheaper than a failure in service.",
            ),
        ),
        causes=(
            Cause("Mechanical wear or lack of lubrication", _HIGH),
            Cause("Operation outside the design envelope", _MEDIUM),
            Cause("Faulty condition monitoring sensor", _LOW),
        ),
    ),
    AlarmType.SYSTEM: Playbook(
        steps=(
            PlaybookStep(
                _DIAGNOSTIC,
                "Check the instrument or control system diagnostics for {tag}.",
                "A system alarm reports the health of the instrumentation, not the process.",
            ),
            PlaybookStep(
                _CORRECTIVE,
                "Raise a work order for the instrument technician and monitor the affected "
                "measurement by other means until it is repaired.",
                "The process is unprotected where its instrumentation is unhealthy.",
            ),
        ),
        causes=(
            Cause("Instrument, wiring or power supply fault", _HIGH),
            Cause("Communication or input card fault", _MEDIUM),
        ),
    ),
}
