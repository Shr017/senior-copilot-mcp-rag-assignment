"""Playbooks for pump alarms, in line with the boiler feed pump procedure."""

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

LOW_SUCTION_PRESSURE: Final = Playbook(
    steps=(
        PlaybookStep(
            _IMMEDIATE,
            "Check that {suction_source} level is at least 60 percent.",
            "A low level in the suction vessel reduces the net positive suction head "
            "available to the pump.",
        ),
        PlaybookStep(
            _DIAGNOSTIC,
            "Check the suction strainer differential pressure against the 0.5 bar limit.",
            "A fouled suction strainer is the most common cause of low suction pressure.",
        ),
        PlaybookStep(
            _CORRECTIVE,
            "If the strainer differential pressure is over the limit, change over to {standby}.",
            "Running on with a restricted suction leads to cavitation and bearing damage.",
        ),
        PlaybookStep(
            _CORRECTIVE,
            "Raise a work order to clean the suction strainer.",
            "The restriction stays until the strainer is cleaned, so the alarm will recur.",
        ),
    ),
    causes=(
        Cause("Suction strainer fouling restricting flow to the pump", _HIGH),
        Cause("Low level in the suction vessel", _MEDIUM),
        Cause("Suction isolation valve not fully open", _LOW),
    ),
    follow_up=FollowUpRule(
        alarm_name="High Vibration",
        within_minutes=10,
        action_when_seen=(
            "High Vibration followed this alarm: treat it as cavitation and change over to "
            "{standby} at once."
        ),
        action_to_watch=(
            "If High Vibration follows within 10 minutes, treat it as cavitation and change "
            "over to {standby} at once."
        ),
        rationale=(
            "Vibration soon after low suction pressure means the pump is cavitating; "
            "continued running damages the impeller, bearings and seal."
        ),
    ),
)

LOW_DISCHARGE_FLOW: Final = Playbook(
    steps=(
        PlaybookStep(
            _IMMEDIATE,
            "Confirm the minimum flow recirculation valve is open and flow is above "
            "35 percent of rated flow.",
            "Running below minimum flow overheats the pump.",
        ),
        PlaybookStep(
            _DIAGNOSTIC,
            "Compare suction pressure and discharge pressure with their normal values.",
            "Low suction pressure points to the suction side; normal suction pressure "
            "points to the discharge side or the pump itself.",
        ),
        PlaybookStep(
            _CORRECTIVE,
            "If flow cannot be restored, change over to {standby}.",
            "Sustained low flow starves the downstream consumer.",
        ),
    ),
    causes=(
        Cause("Restricted suction reducing pump capacity", _HIGH),
        Cause("Discharge or control valve not opening as demanded", _MEDIUM),
        Cause("Internal wear increasing recirculation inside the pump", _LOW),
    ),
)

HIGH_VIBRATION: Final = Playbook(
    steps=(
        PlaybookStep(
            _IMMEDIATE,
            "Check {tag} locally for abnormal noise and compare vibration with the trip limit.",
            "A machine that is audibly rough may fail before the trip acts.",
        ),
        PlaybookStep(
            _DIAGNOSTIC,
            "Check suction conditions, bearing temperatures and lubrication.",
            "Cavitation, bearing wear and loss of lubrication are the usual sources of vibration.",
        ),
        PlaybookStep(
            _CORRECTIVE,
            "If vibration keeps rising towards the trip limit, change over to {standby} "
            "and stop {tag}.",
            "A controlled stop avoids damage that a trip at full load may cause.",
        ),
        PlaybookStep(
            _CORRECTIVE,
            "Raise a work order for a vibration survey before the machine is returned to service.",
            "A spectrum identifies whether the cause is imbalance, misalignment or a bearing.",
        ),
    ),
    causes=(
        Cause("Cavitation caused by poor suction conditions", _HIGH),
        Cause("Bearing wear", _MEDIUM),
        Cause("Misalignment or imbalance", _LOW),
    ),
)

HIGH_BEARING_TEMPERATURE: Final = Playbook(
    steps=(
        PlaybookStep(
            _IMMEDIATE,
            "Check the bearing temperature trend and how far it is from the trip limit.",
            "A fast rise leaves little time before the trip.",
        ),
        PlaybookStep(
            _DIAGNOSTIC,
            "Check the lube oil level, oil condition and cooling water flow to the bearing.",
            "Most bearing overheating comes from lubrication or cooling.",
        ),
        PlaybookStep(
            _CORRECTIVE,
            "If the temperature keeps rising, change over to {standby} and stop {tag}.",
            "A bearing run to its trip temperature is usually damaged.",
        ),
    ),
    causes=(
        Cause("Bearing distress following vibration or cavitation", _HIGH),
        Cause("Low or degraded lubricating oil", _MEDIUM),
        Cause("Loss of cooling water to the bearing housing", _LOW),
    ),
)

SEAL_LEAK_DETECTED: Final = Playbook(
    steps=(
        PlaybookStep(
            _IMMEDIATE,
            "Keep people clear of {tag} and confirm the leak locally from a safe distance.",
            "Leaking process fluid can be hot, pressurised or flammable.",
        ),
        PlaybookStep(
            _CORRECTIVE,
            "Change over to {standby}, then stop and isolate {tag}.",
            "A leaking mechanical seal does not recover in service.",
        ),
        PlaybookStep(
            _CORRECTIVE,
            "Raise a work order to replace the mechanical seal and apply isolation and lockout "
            "before work starts.",
            "Seal replacement needs the pump isolated, drained and locked out.",
        ),
    ),
    causes=(
        Cause("Mechanical seal face damage after running with vibration or cavitation", _HIGH),
        Cause("Loss of seal flush or cooling", _MEDIUM),
        Cause("Seal at the end of its service life", _LOW),
    ),
)

MOTOR_OVERLOAD: Final = Playbook(
    steps=(
        PlaybookStep(
            _IMMEDIATE,
            "Check the motor current against the full load current and reduce the load "
            "if possible.",
            "Sustained overload overheats the windings.",
        ),
        PlaybookStep(
            _DIAGNOSTIC,
            "Check the driven equipment for mechanical binding or a process demand above design.",
            "Overload usually originates in the driven machine or the process.",
        ),
        PlaybookStep(
            _CORRECTIVE,
            "If the overload persists, stop {tag} and raise a work order for an electrical "
            "and mechanical check.",
            "Repeated overload trips shorten insulation life.",
        ),
    ),
    causes=(
        Cause("Process demand above the design load", _HIGH),
        Cause("Mechanical binding or bearing drag in the driven equipment", _MEDIUM),
        Cause("Low supply voltage or phase imbalance", _LOW),
    ),
)
