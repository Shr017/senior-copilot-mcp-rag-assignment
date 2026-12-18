---
doc_id: ENG-STD-010
title: Alarm Rationalization and Configuration Standard
doc_type: engineering_standard
asset_classes: [general]
applies_to: []
site: all
revision: B
effective_date: 2025-07-14
status: current
owner: Control Systems Engineering
---

# Alarm Rationalization and Configuration Standard

## 1 Purpose

This standard sets the engineering rules for rationalizing alarms and for configuring
their setpoints, deadbands and delays. It turns the principles of APH-001, Alarm
Philosophy, into rules a control systems engineer can apply and audit.

## 2 Definitions

Rationalization is the documented review of an alarm against the alarm philosophy. The
review decides whether the alarm is justified and records its cause, consequence,
corrective action, time to respond, priority and setpoint in the master alarm database.

The terms alarm flood, stale alarm, chattering alarm and nuisance alarm are defined in
APH-001 and are used here with the same meaning.

## 3 When an alarm is rationalized

Every new alarm is rationalized before it is commissioned. An existing alarm is brought
back for rationalization when any of the following applies.

- It occurred more than 5 times in 30 days on the same asset.
- It was active for more than 180 minutes without operator action.
- It chattered, with occurrences that cleared in under 60 seconds.
- It was part of an alarm flood and added no information to the first-out alarm.
- Operations, maintenance or an incident review requested it.

The candidate list is produced monthly from the alarm history and ranked by a score that
combines recurrence, standing time and chattering. The 10 highest ranked candidates of
each unit are reviewed first.

## 4 The rationalization review

### 4.1 Team

The review is held by a control systems engineer, a process engineer and an experienced
operator of the unit. A reliability engineer joins when the alarm concerns rotating
equipment.

### 4.2 Questions

1. Does the alarm need an operator action? If not, it is not an alarm.
2. Is the action written down and is there time to carry it out?
3. Is this the best alarm for the condition, or does another alarm give the same message?
4. Is the setpoint far enough from normal operation and close enough to the limit?
5. Is the priority consistent with the severity and the response time?

### 4.3 Outcomes

| Outcome | When it is used |
|---|---|
| Keep unchanged | The alarm is justified and correctly configured |
| Change setpoint | The alarm is justified but annunciates in normal operation |
| Add deadband or delay | The alarm chatters or repeats on a noisy signal |
| Change priority | The severity or response time was assessed wrongly |
| Suppress by state | The alarm is valid only in some operating modes |
| Remove | No operator action exists |
| Repair equipment | The alarm is correct and the equipment is failing |

A recurring alarm on failing equipment is not a nuisance alarm. Low Suction Pressure on a
pump with a fouling strainer is a correct alarm, and the outcome is Repair equipment, not
a setpoint change. Setpoints that protect equipment are never moved to stop an alarm.

## 5 Deadband

A deadband is the change in the signal, back toward normal, that is needed before an
alarm clears. It stops an alarm from clearing and returning when the signal sits at the
setpoint. Starting values, as a percentage of the instrument range:

| Signal type | Deadband |
|---|---|
| Flow | 5 percent |
| Level | 5 percent |
| Pressure | 2 percent |
| Temperature | 1 percent |

## 6 On-delay and off-delay

An on-delay is the time a condition must persist before the alarm is raised. An off-delay
is the time the condition must be absent before the alarm clears. Delays remove
chattering on noisy signals. Starting values:

| Signal type | On-delay | Off-delay |
|---|---|---|
| Flow | 15 seconds | 15 seconds |
| Level | 60 seconds | 60 seconds |
| Pressure | 15 seconds | 15 seconds |
| Temperature | 60 seconds | 60 seconds |
| Discrete switch | 5 seconds | 10 seconds |

A delay is never longer than one tenth of the time available to respond. Safety alarms
and trip pre-alarms have no on-delay unless a documented review allows it. A chattering
level switch, such as a high level switch on a reflux drum, is treated first with an
off-delay and then, if it still chatters, by replacing the switch with a transmitter.

## 7 Stale alarms

A stale alarm is resolved by repair, by state-based suppression or by removal. A
transmitter fault alarm standing for days is a repair, and the work order priority is
raised. A valve position deviation standing for days is checked in the field before the
alarm deadband is touched.

## 8 Management of change

Every change to a setpoint, deadband, delay, priority or suppression is made through the
management of change process, entered in the master alarm database, and told to the
operators of the unit before it goes live. The alarm management lead audits 10 percent
of changes each quarter.

## 9 Measuring the result

After a change the alarm is tracked for 30 days. The change is successful when the alarm
no longer meets any trigger in section 3 and no incident was hidden by the change.
