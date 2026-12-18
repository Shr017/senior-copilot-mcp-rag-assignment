---
doc_id: OPG-ALM-003
title: Operator Alarm Response Guideline
doc_type: operator_guideline
asset_classes: [general]
applies_to: []
site: all
revision: B
effective_date: 2025-09-15
status: current
owner: Operations Excellence Manager
---

# Operator Alarm Response Guideline

## 1 Purpose

This guideline sets out how a control room operator responds to an alarm, how quickly an
alarm is to be acknowledged, and how the quality of the response is measured. It applies
to every operator position at NorthPlant, SouthPlant and EastRefinery.

## 2 The response sequence

Every alarm is handled in the same five steps.

1. Acknowledge. Silence the horn and accept the alarm so that the next alarm is noticed.
   Acknowledging is not the same as acting. It only records that the operator has seen it.
2. Read. Read the alarm message, the tag, the live value and the setpoint.
3. Diagnose. Look for related alarms on the same asset in the last 15 minutes. Use the
   operating procedure of the asset to find the cause.
4. Act. Carry out the corrective action in the operating procedure, or send the field
   operator.
5. Record. Write the alarm, the cause found and the action taken in the shift log.

An alarm is never acknowledged in bulk without being read, except by the shift supervisor
during a declared alarm flood.

## 3 Acknowledgement targets

The acknowledgement delay is the time from the start of the alarm to the moment the
operator acknowledges it. The target depends on the severity of the alarm.

| Severity | Acknowledgement target |
|---|---|
| critical | 120 seconds |
| high | 300 seconds |
| medium | 600 seconds |
| low | 1800 seconds |

An alarm acknowledged later than its target counts as a late response. An alarm that
clears before it is acknowledged is counted against the target in the same way, using the
time at which it cleared.

## 4 Operator response efficiency

### 4.1 Definition

Operator response efficiency is the key performance indicator for alarm response. It is
the percentage of alarms acknowledged within the acknowledgement target for their
severity.

    operator response efficiency = alarms acknowledged within target / alarms raised x 100

The indicator is calculated per site, per unit and per shift, over a stated time range.
Alarms shelved for planned work are excluded.

### 4.2 Targets

| Operator response efficiency | Meaning | Action |
|---|---|---|
| 90 percent or more | Target met | None |
| 80 percent up to 90 percent | Below target | Discussed at the weekly operations meeting |
| below 80 percent | Unacceptable | Shift supervisor review within 7 days |

The target for operator response efficiency is 90 percent. A result below 80 percent
needs a shift supervisor review. The review looks at the alarm load during the period,
the staffing of the console, and the alarms that were acknowledged late most often.

### 4.3 Reading the result

A low result is not always a slow operator. During an alarm flood nobody can meet the
targets, so check the flood analysis for the same period first. A unit with many
chattering or stale alarms also scores badly, because operators learn to leave nuisance
alarms unacknowledged. Fix the alarm system before coaching the operator.

## 5 Responding to recurring alarms

When the same alarm returns on the same asset, do not only repeat the standard action.
Note the recurrence in the shift log with the count for the shift. Check the recurrence
thresholds in ESC-006. Three or more high-severity recurrences in 24 hours are escalated
in the same shift.

## 6 Shift handover

The outgoing operator hands over every active alarm, every shelved alarm with its reason
and every alarm that recurred during the shift. The incoming operator reads the standing
alarms before taking the console. Alarms active for more than 180 minutes are stale under
APH-001 and are raised with the shift supervisor at handover.

## 7 Related documents

- APH-001, Alarm Philosophy
- ESC-006, Alarm Escalation Procedure
- ENG-STD-010, Alarm Rationalization and Configuration Standard
