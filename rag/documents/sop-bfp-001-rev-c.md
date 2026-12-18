---
doc_id: SOP-BFP-001
title: Boiler Feed Pump Operation and Alarm Response
doc_type: operating_procedure
asset_classes: [pump]
applies_to: [BFP-101, BFP-102]
site: NorthPlant
revision: C
effective_date: 2026-03-16
status: current
owner: Unit 1 Operations Superintendent
supersedes: SOP-BFP-001 rev B
---

# Boiler Feed Pump Operation and Alarm Response

## 1 Purpose and scope

This procedure tells the Unit 1 control room operator and the field operator how to run
Boiler Feed Pump 101 (BFP-101) and Boiler Feed Pump 102 (BFP-102) inside their limits and
how to respond to each pump alarm. BFP-101 is the duty pump. BFP-102 is the standby pump
and is kept warmed through and lined up for an immediate start.

The procedure applies at NorthPlant, Unit 1. It is the controlling document for these two
pumps. Where a troubleshooting guide or a knowledge article disagrees with it, this
procedure is followed and the disagreement is reported to the document owner.

## 2 References

- TSG-PUMP-002, Centrifugal Pump Troubleshooting Guide
- MNT-PUMP-004, Boiler Feed Pump Maintenance Guide
- SAF-005, Isolation and Lockout of Rotating Equipment
- ESC-006, Alarm Escalation Procedure
- OPG-ALM-003, Operator Alarm Response Guideline

## 3 Operating limits

The pumps are operated inside the limits below. The alarm and trip values are the
configured setpoints in the control system and are not changed without an approved
management of change.

| Parameter | Normal | Alarm | Trip |
|---|---|---|---|
| Suction pressure | 4.5 to 6.0 bar g | 3.0 bar g (low) | 2.0 bar g (low) |
| Suction strainer differential pressure | below 0.3 bar | 0.5 bar (limit) | none |
| Discharge flow | above 35 percent of rated flow | 35 percent (low) | none |
| Bearing temperature | below 75 C | 85 C (high) | 95 C (high) |
| Bearing housing vibration | below 4.5 mm/s | 7.1 mm/s (high) | 11 mm/s (high) |
| Deaerator DA-110 level | 60 to 80 percent | 60 percent (low) | none |

The minimum continuous flow of each pump is 35 percent of rated flow. The minimum flow
recirculation valve opens automatically below this value. A pump is never run against a
closed discharge with the recirculation line isolated.

## 4 Alarm response

### 4.1 General rules

Acknowledge the alarm within the target time for its severity given in OPG-ALM-003. Read
the alarm message and the live value before acting. Send the field operator to the pump
for every high and critical alarm. Record the alarm, the readings taken and the action in
the shift log.

Do not shelve a boiler feed pump alarm to silence it. An alarm on these pumps is shelved
only for planned work under SAF-005 and with the agreement of the shift supervisor.

### 4.2 Low Suction Pressure

The Low Suction Pressure alarm is raised at 3.0 bar g. The pump trips at 2.0 bar g. The
normal suction pressure is 4.5 to 6.0 bar g. Low suction pressure means the pump is close
to the net positive suction head it needs, and continued running risks cavitation.

1. Check that the level in deaerator DA-110 is at least 60 percent. If the level is below
   60 percent, restore it with feedwater control valve FCV-115 before any other action.
2. Check the suction strainer differential pressure at the local gauge. The limit is
   0.5 bar.
3. If the strainer differential pressure is over 0.5 bar, change over to BFP-102 under
   section 5. Do not wait for the alarm to clear.
4. Raise a work order to clean the suction strainer of the pump that was taken off line.
5. If the strainer differential pressure is below the limit and the deaerator level is
   normal, check that the suction block valve is fully open and that the deaerator
   pressure is steady, then call the shift supervisor.

If a High Vibration alarm follows a Low Suction Pressure alarm within 10 minutes, treat
the pump as cavitating and change over to BFP-102 at once. Continued running with low
suction pressure is not permitted. The 30 minute allowance in revision B of this procedure
is withdrawn.

### 4.3 High Vibration

The High Vibration alarm is raised at 7.1 mm/s. The pump trips at 11 mm/s. Check whether a
Low Suction Pressure or Low Discharge Flow alarm came in during the previous 10 minutes. If
one did, the cause is cavitation and section 4.2 applies: change over to BFP-102 at once.

If there is no suction or flow alarm, have the field operator check for loose guards,
abnormal noise and a hot bearing housing. Change over to BFP-102 if the vibration stays
above 7.1 mm/s for 15 minutes or rises toward the trip value. Raise a work order for a
vibration survey under MNT-PUMP-004.

### 4.4 High Bearing Temperature

The High Bearing Temperature alarm is raised at 85 C. The pump trips at 95 C. Check the
lubricating oil level and the oil cooler outlet temperature. A bearing temperature alarm
that comes in 10 to 30 minutes after a High Vibration alarm is a consequence of the
vibration, usually cavitation, and is handled by changing over the pump, not by adding
oil. Change over to BFP-102 if the temperature passes 90 C or rises by more than 2 C per
minute.

### 4.5 Low Discharge Flow

The Low Discharge Flow alarm is raised at 35 percent of rated flow. Confirm that the
minimum flow recirculation valve has opened. Check the position of FCV-115 and the boiler
demand. Low discharge flow together with low suction pressure points to a fouled suction
strainer; follow section 4.2.

### 4.6 Seal Leak Detected

Seal Leak Detected is a safety alarm. Change over to BFP-102 at once, keep people clear of
the pump, and stop BFP-101. Isolate the pump under SAF-005 before anyone approaches the
seal area. Tell the shift supervisor and raise an emergency work order.

### 4.7 Motor Overload

Check the motor current against the rating plate and check the discharge flow. An overload
at high flow is corrected by reducing flow. An overload at normal flow is reported to the
electrical technician. Do not reset an overload relay more than once.

## 5 Changeover to the standby pump

### 5.1 Preconditions

BFP-102 is available, its suction valve is open, its casing is vented and its lubricating
oil level is normal. The deaerator level is at least 60 percent.

### 5.2 Steps

1. Tell the boiler operator that a changeover is about to start.
2. Start BFP-102 and confirm suction pressure above 4.5 bar g and discharge pressure
   rising.
3. Open the BFP-102 discharge valve and confirm flow above 35 percent.
4. Stop BFP-101 and confirm that its discharge check valve has seated.
5. Confirm stable drum level on Boiler 2 feedwater supply for 5 minutes.
6. Record the changeover and the reason in the shift log.

## 6 After the event

Raise a work order for every changeover caused by an alarm. Count the recurrences of the
alarm: 3 or more high-severity recurrences in 24 hours, or 10 or more in 30 days, are
escalated to the reliability engineer under ESC-006 and need a tracked issue.

## 7 Revision history

| Revision | Date | Change |
|---|---|---|
| C | 2026-03-16 | Strainer differential pressure limit reduced from 0.8 bar to 0.5 bar. Continued running with low suction pressure for 30 minutes is no longer allowed. Cavitation rule added in 4.2. |
| B | 2024-09-02 | Standby pump changeover steps added. |
| A | 2022-05-09 | First issue. |
