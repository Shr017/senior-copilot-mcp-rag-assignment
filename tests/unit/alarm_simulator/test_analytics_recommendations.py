"""Tests for operator action recommendations."""

from collections.abc import Callable
from datetime import datetime, timedelta

import pytest

from alarm_simulator.analytics.recommendations import (
    describe_history,
    find_related_alarms,
    recommend_actions,
)
from alarm_simulator.catalog import build_catalog
from alarm_simulator.domain import Alarm, AlarmType, Asset, Severity

DAY = 86_400


@pytest.fixture(scope="module")
def assets() -> dict[str, Asset]:
    return {asset.tag: asset for asset in build_catalog()}


@pytest.fixture
def low_suction(make_alarm: Callable[..., Alarm]) -> Callable[[float], Alarm]:
    def factory(at: float) -> Alarm:
        return make_alarm(
            at,
            name="Low Suction Pressure",
            asset_id="AST-1001",
            tag="BFP-101",
            severity=Severity.HIGH,
            ack=120,
            clear=1200,
        )

    return factory


def test_recommend_actions_follows_the_low_suction_pressure_procedure(
    assets: dict[str, Asset], low_suction: Callable[[float], Alarm]
) -> None:
    alarm = low_suction(0)

    guidance = recommend_actions(alarm, assets["BFP-101"], [alarm])

    actions = " ".join(step.action for step in guidance.recommendations)
    assert "DA-110 level is at least 60 percent" in actions
    assert "strainer differential pressure against the 0.5 bar limit" in actions
    assert "change over to BFP-102" in actions
    assert "work order to clean the suction strainer" in actions
    assert "High Vibration follows within 10 minutes" in actions
    assert [step.step for step in guidance.recommendations] == list(
        range(1, len(guidance.recommendations) + 1)
    )
    assert {step.category for step in guidance.recommendations} == {
        "immediate",
        "diagnostic",
        "corrective",
    }
    assert guidance.probable_causes[0].cause.startswith("Suction strainer fouling")
    assert guidance.probable_causes[0].likelihood == "high"


def test_recommend_actions_treats_a_following_high_vibration_as_cavitation(
    assets: dict[str, Asset],
    low_suction: Callable[[float], Alarm],
    make_alarm: Callable[..., Alarm],
) -> None:
    alarm = low_suction(0)
    vibration = make_alarm(
        300, name="High Vibration", asset_id="AST-1001", tag="BFP-101", severity=Severity.CRITICAL
    )

    guidance = recommend_actions(alarm, assets["BFP-101"], [alarm, vibration])

    first = guidance.recommendations[0]
    assert first.category == "immediate"
    assert "cavitation" in first.action
    assert "change over to BFP-102 at once" in first.action
    assert "5 minutes" in first.rationale


def test_recommend_actions_ignores_a_high_vibration_outside_the_follow_up_window(
    assets: dict[str, Asset],
    low_suction: Callable[[float], Alarm],
    make_alarm: Callable[..., Alarm],
) -> None:
    alarm = low_suction(0)
    vibration = make_alarm(660, name="High Vibration", asset_id="AST-1001", tag="BFP-101")

    guidance = recommend_actions(alarm, assets["BFP-101"], [alarm, vibration])

    assert "DA-110" in guidance.recommendations[0].action


def test_recommend_actions_escalates_after_ten_occurrences_in_thirty_days(
    assets: dict[str, Asset], low_suction: Callable[[float], Alarm]
) -> None:
    occurrences = [low_suction(index * 2 * DAY) for index in range(10)]

    guidance = recommend_actions(occurrences[-1], assets["BFP-101"], occurrences)

    last = guidance.recommendations[-1]
    assert last.category == "escalation"
    assert "reliability engineer" in last.action
    assert "tracked issue" in last.action
    assert "10 occurrences in 30 days" in last.rationale


def test_recommend_actions_escalates_after_three_occurrences_in_a_day(
    assets: dict[str, Asset], low_suction: Callable[[float], Alarm]
) -> None:
    occurrences = [low_suction(index * 3600) for index in range(3)]

    guidance = recommend_actions(occurrences[-1], assets["BFP-101"], occurrences)

    assert guidance.recommendations[-1].category == "escalation"
    assert "3 in 24 hours" in guidance.recommendations[-1].rationale


def test_recommend_actions_does_not_escalate_isolated_or_minor_alarms(
    assets: dict[str, Asset],
    low_suction: Callable[[float], Alarm],
    make_alarm: Callable[..., Alarm],
) -> None:
    isolated = low_suction(0)
    minor = [
        make_alarm(index * 60, name="Motor Overload", asset_id="AST-1001", tag="BFP-101")
        for index in range(12)
    ]

    assert all(
        step.category != "escalation"
        for step in recommend_actions(isolated, assets["BFP-101"], [isolated]).recommendations
    )
    assert all(
        step.category != "escalation"
        for step in recommend_actions(minor[-1], assets["BFP-101"], minor).recommendations
    )


def test_recommend_actions_falls_back_to_generic_guidance_by_alarm_type(
    assets: dict[str, Asset], make_alarm: Callable[..., Alarm]
) -> None:
    alarm = make_alarm(name="Unlisted Alarm", alarm_type=AlarmType.SYSTEM, tag="TK-105")

    guidance = recommend_actions(alarm, assets["TK-105"], [alarm])

    assert len(guidance.recommendations) >= 2
    assert guidance.probable_causes


def test_recommend_actions_uses_generic_wording_without_a_standby(
    assets: dict[str, Asset], make_alarm: Callable[..., Alarm]
) -> None:
    alarm = make_alarm(name="High Vibration", alarm_type=AlarmType.DEVICE, tag="PP-420")

    guidance = recommend_actions(alarm, assets["PP-420"], [alarm])

    actions = " ".join(step.action for step in guidance.recommendations)
    assert "{" not in actions
    assert "the standby unit" in actions


def test_find_related_alarms_returns_nearby_alarms_in_time_order(
    make_alarm: Callable[..., Alarm],
) -> None:
    subject = make_alarm(3600, name="Subject")
    before = make_alarm(3600 - 600, name="Before")
    after = make_alarm(3600 + 900, name="After")
    far = make_alarm(3600 + 3 * 3600, name="Far")

    related = find_related_alarms(subject, [before, subject, after, far])

    assert [alarm.alarm_name for alarm in related] == ["Before", "After"]


def test_find_related_alarms_keeps_the_nearest_when_limited(
    make_alarm: Callable[..., Alarm],
) -> None:
    subject = make_alarm(3600, name="Subject")
    others = [make_alarm(3600 + offset, name=f"N{offset}") for offset in (60, 120, 180, 240)]

    related = find_related_alarms(subject, [subject, *others], limit=2)

    assert [alarm.alarm_name for alarm in related] == ["N60", "N120"]


def test_describe_history_summarises_the_last_ninety_days(
    low_suction: Callable[[float], Alarm], make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    occurrences = [low_suction(day * DAY) for day in (0, 50, 100, 110)]
    vibrations = [
        make_alarm(day * DAY + 240, name="High Vibration", asset_id="AST-1001")
        for day in (100, 110)
    ]
    flow = [make_alarm(110 * DAY - 120, name="Low Discharge Flow", asset_id="AST-1001")]
    as_of = t0 + timedelta(days=120)

    history = describe_history(occurrences[-1], [*occurrences, *vibrations, *flow], as_of)

    assert history.occurrences_last_90_days == 3
    assert history.typical_time_to_clear_minutes == 20.0
    assert history.most_common_co_alarm == "High Vibration"


def test_describe_history_handles_an_alarm_with_no_history(
    make_alarm: Callable[..., Alarm], t0: datetime
) -> None:
    alarm = make_alarm(0)

    history = describe_history(alarm, [alarm], t0 + timedelta(days=1))

    assert history.occurrences_last_90_days == 1
    assert history.typical_time_to_clear_minutes is None
    assert history.most_common_co_alarm is None
