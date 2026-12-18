"""Playbooks for compressor and electric motor alarms."""

from typing import Final

from alarm_simulator.analytics.playbooks.model import (
    Cause,
    FollowUpRule,
    Likelihood,
    Playbook,
    PlaybookStep,
    StepCategory,
)

_IMMEDIATE: Final = StepCategory.IMMEDIATE
_DIAGNOSTIC: Final = StepCategory.DIAGNOSTIC
_CORRECTIVE: Final = StepCategory.CORRECTIVE
_HIGH: Final = Likelihood.HIGH
_MEDIUM: Final = Likelihood.MEDIUM
_LOW: Final = Likelihood.LOW

SURGE_DETECTED: Final = Playbook(
    steps=(
        PlaybookStep(
            _IMMEDIATE,
            "Confirm the anti-surge valve has opened and the compressor has moved away "
            "from the surge line.",
            "Repeated surge cycles damage the thrust bearing and seals.",
        ),
        PlaybookStep(
            _DIAGNOSTIC,
            "Check suction pressure, suction temperature and downstream demand for a sudden "
            "change.",
            "Surge follows a loss of flow through the compressor.",
        ),
        PlaybookStep(
            _CORRECTIVE,
            "Reduce load or increase recycle until operation is stable.",
            "Stable flow above the surge limit ends the event.",
        ),
    ),
    causes=(
        Cause("Sudden drop in downstream demand", _HIGH),
        Cause("Anti-surge valve slow to respond", _MEDIUM),
        Cause("Fouled suction strainer or suction restriction", _LOW),
    ),
    follow_up=FollowUpRule(
        alarm_name="High Discharge Temperature",
        within_minutes=15,
        action_when_seen=(
            "High Discharge Temperature followed this alarm: hold the anti-surge valve open "
            "and reduce load until the discharge temperature recovers."
        ),
        action_to_watch=(
            "If High Discharge Temperature follows within 15 minutes, hold the anti-surge "
            "valve open and reduce load."
        ),
        rationale=(
            "Hot gas recycled during surge raises the discharge temperature towards the trip."
        ),
    ),
)

HIGH_DISCHARGE_TEMPERATURE: Final = Playbook(
    steps=(
        PlaybookStep(
            _IMMEDIATE,
            "Check the discharge temperature trend against the trip limit.",
            "The compressor trips on high discharge temperature to protect seals and valves.",
        ),
        PlaybookStep(
            _DIAGNOSTIC,
            "Check cooler performance, cooling water flow and the recycle valve position.",
            "Poor cooling and prolonged recycle are the usual causes.",
        ),
        PlaybookStep(
            _CORRECTIVE,
            "Reduce the compression ratio or the load until the temperature recovers.",
            "Lower ratio means less heat of compression.",
        ),
    ),
    causes=(
        Cause("Prolonged recycle after a surge event", _HIGH),
        Cause("Fouled intercooler or aftercooler", _MEDIUM),
        Cause("Compression ratio above design", _LOW),
    ),
)

HIGH_WINDING_TEMPERATURE: Final = Playbook(
    steps=(
        PlaybookStep(
            _IMMEDIATE,
            "Check the motor load and reduce it if the process allows.",
            "Winding temperature follows current.",
        ),
        PlaybookStep(
            _DIAGNOSTIC,
            "Check the cooling air path, filters and ambient temperature at {tag}.",
            "Blocked cooling is the most common cause on a correctly loaded motor.",
        ),
        PlaybookStep(
            _CORRECTIVE,
            "If the temperature keeps rising, stop {tag} and raise a work order for an "
            "insulation and cooling check.",
            "Running hot ages the winding insulation quickly.",
        ),
    ),
    causes=(
        Cause("Blocked cooling air path or dirty filters", _HIGH),
        Cause("Sustained overload", _MEDIUM),
        Cause("Winding insulation deterioration", _LOW),
    ),
)

EMERGENCY_STOP_ACTIVATED: Final = Playbook(
    steps=(
        PlaybookStep(
            _IMMEDIATE,
            "Confirm that people are safe and find out who pressed the emergency stop and why.",
            "An emergency stop is a safety action and takes priority over production.",
        ),
        PlaybookStep(
            _DIAGNOSTIC,
            "Inspect {tag} and the driven equipment before any restart.",
            "The condition that prompted the stop may still be present.",
        ),
        PlaybookStep(
            _CORRECTIVE,
            "Reset the emergency stop and restart only with shift supervisor approval.",
            "Restart after a safety stop needs authorisation.",
        ),
    ),
    causes=(
        Cause("Operator response to an unsafe condition at the machine", _HIGH),
        Cause("Accidental operation of the push button", _MEDIUM),
        Cause("Fault in the emergency stop circuit", _LOW),
    ),
)

BEARING_VIBRATION_HIGH: Final = Playbook(
    steps=(
        PlaybookStep(
            _IMMEDIATE,
            "Check {tag} locally for abnormal noise and compare vibration with the trip limit.",
            "A rough-running motor may fail before the trip acts.",
        ),
        PlaybookStep(
            _DIAGNOSTIC,
            "Check bearing lubrication, coupling alignment and hold-down bolts.",
            "These are the usual sources of motor vibration.",
        ),
        PlaybookStep(
            _CORRECTIVE,
            "Raise a work order for a vibration survey and bearing inspection.",
            "Bearing defects get worse with running hours.",
        ),
    ),
    causes=(
        Cause("Bearing wear or lack of lubrication", _HIGH),
        Cause("Coupling misalignment", _MEDIUM),
        Cause("Loose foundation or soft foot", _LOW),
    ),
)
