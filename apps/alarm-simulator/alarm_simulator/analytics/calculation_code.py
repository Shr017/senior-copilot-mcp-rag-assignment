"""Illustrative source text for each built-in calculation.

The text is returned to API clients so they can see how a KPI is derived. It
is documentation only: the service never executes it, and never executes code
supplied by a client. The calculation that actually runs is the function of
the same name in ``calculations``.
"""

from typing import Final

ALARM_FLOOD_INDEX_CODE: Final = '''\
def alarm_flood_index(alarms, start, end, threshold=10, window_minutes=10):
    """Percentage of the period spent in alarm flood."""
    window = timedelta(minutes=window_minutes)
    starts = sorted(alarm.start_time for alarm in alarms)
    floods = []
    for index, window_start in enumerate(starts):
        in_window = [t for t in starts[index:] if t < window_start + window]
        if len(in_window) < threshold:
            continue
        if floods and window_start <= floods[-1][1]:
            floods[-1][1] = window_start + window
        else:
            floods.append([window_start, window_start + window])
    flood_seconds = sum((min(e, end) - s).total_seconds() for s, e in floods)
    return 100.0 * flood_seconds / (end - start).total_seconds()
'''

CRITICAL_ALARM_DENSITY_CODE: Final = '''\
def critical_alarm_density(alarms, start, end):
    """Critical alarms per day over the period."""
    critical = [alarm for alarm in alarms if alarm.severity == "critical"]
    days = (end - start).total_seconds() / 86400
    return len(critical) / days
'''

OPERATOR_RESPONSE_EFFICIENCY_CODE: Final = '''\
ACK_TARGET_SECONDS = {"critical": 120, "high": 300, "medium": 600, "low": 1800}


def operator_response_efficiency(alarms, as_of):
    """Percentage of alarms acknowledged within the target for their severity."""
    evaluated = within_target = 0
    for alarm in alarms:
        target = ACK_TARGET_SECONDS[alarm.severity]
        if alarm.ack_delay_seconds is not None:
            evaluated += 1
            within_target += alarm.ack_delay_seconds <= target
        elif alarm.cleared_time is None:
            waiting = (as_of - alarm.start_time).total_seconds()
            evaluated += waiting > target
    return 100.0 * within_target / evaluated if evaluated else None
'''

NUISANCE_ALARM_SCORE_CODE: Final = '''\
def nuisance_alarm_score(alarms, as_of, chatter_seconds=60, stale_minutes=180):
    """Percentage of alarm occurrences that were chattering or stale."""
    nuisance = 0
    for alarm in alarms:
        end = alarm.cleared_time or as_of
        standing = (end - alarm.start_time).total_seconds()
        chattering = alarm.cleared_time is not None and standing < chatter_seconds
        stale = standing >= stale_minutes * 60
        nuisance += chattering or stale
    return 100.0 * nuisance / len(alarms) if alarms else None
'''
