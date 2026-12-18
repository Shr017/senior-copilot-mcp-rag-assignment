"""Playbooks for instrument, valve, vessel and boiler alarms."""

from typing import Final

from alarm_simulator.analytics.playbooks.model import (
    Cause,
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

LEVEL_TRANSMITTER_FAULT: Final = Playbook(
    steps=(
        PlaybookStep(
            _IMMEDIATE,
            "Confirm the actual level at {tag} from the local gauge.",
            "With the transmitter failed the control room cannot see the level.",
        ),
        PlaybookStep(
            _DIAGNOSTIC,
            "Check the transmitter power, signal and impulse lines.",
            "A standing transmitter fault is an instrument problem, not a process problem.",
        ),
        PlaybookStep(
            _CORRECTIVE,
            "Raise a work order to repair the transmitter and shelve the alarm under a permit "
            "if it must stand until then.",
            "A stale alarm hides new alarms and trains operators to ignore the panel.",
        ),
    ),
    causes=(
        Cause("Transmitter or sensor failure", _HIGH),
        Cause("Blocked or frozen impulse line", _MEDIUM),
        Cause("Wiring or input card fault", _LOW),
    ),
)

VALVE_POSITION_DEVIATION: Final = Playbook(
    steps=(
        PlaybookStep(
            _IMMEDIATE,
            "Compare the controller output with the position feedback of {tag}.",
            "The deviation shows whether the valve is stuck or the feedback is wrong.",
        ),
        PlaybookStep(
            _DIAGNOSTIC,
            "Check the instrument air supply and stroke the valve if the process allows.",
            "Low air pressure and a sticking stem are the usual causes.",
        ),
        PlaybookStep(
            _CORRECTIVE,
            "Take the loop to manual if control is unstable and raise a work order for the "
            "positioner and actuator.",
            "A valve that does not follow its signal cannot hold the process.",
        ),
    ),
    causes=(
        Cause("Sticking valve stem or packing too tight", _HIGH),
        Cause("Positioner out of calibration", _MEDIUM),
        Cause("Low instrument air supply pressure", _LOW),
    ),
)

HIGH_LEVEL_SWITCH: Final = Playbook(
    steps=(
        PlaybookStep(
            _IMMEDIATE,
            "Check the level at {tag} on the level transmitter to confirm whether it is "
            "really high.",
            "A switch that chatters while the transmitter reads normal is not a real high level.",
        ),
        PlaybookStep(
            _DIAGNOSTIC,
            "Check whether the level is hovering at the switch point or the switch is faulty.",
            "Chattering comes from a process sitting at the setpoint or from the instrument.",
        ),
        PlaybookStep(
            _CORRECTIVE,
            "Raise a request to add an on-delay or deadband to the alarm under management "
            "of change.",
            "A delay timer or deadband stops brief excursions from annunciating.",
        ),
    ),
    causes=(
        Cause("Level controlled too close to the switch point", _HIGH),
        Cause("Turbulence or foaming at the switch", _MEDIUM),
        Cause("Failing level switch", _LOW),
    ),
)

BOILER_TRIP: Final = Playbook(
    steps=(
        PlaybookStep(
            _IMMEDIATE,
            "Confirm the fuel is isolated and the furnace purge has started.",
            "Unburnt fuel in the furnace is an explosion hazard.",
        ),
        PlaybookStep(
            _IMMEDIATE,
            "Deal with the first-out cause and ignore consequential alarms until the unit is safe.",
            "A trip raises many alarms; only the first-out alarm shows the cause.",
        ),
        PlaybookStep(
            _DIAGNOSTIC,
            "Read the first-out indication on the burner management system.",
            "The first-out records which condition tripped the boiler.",
        ),
        PlaybookStep(
            _CORRECTIVE,
            "Restart only after the cause is found and the shift supervisor approves.",
            "Relighting on an unresolved cause repeats the trip.",
        ),
    ),
    causes=(
        Cause("Loss of flame or combustion air", _HIGH),
        Cause("Drum level outside its trip limits", _MEDIUM),
        Cause("Spurious trip from a faulty instrument", _LOW),
    ),
)
