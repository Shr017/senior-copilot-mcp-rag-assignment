---
doc_id: SOP-BFP-001
title: Boiler Feed Pump Operation and Alarm Response
doc_type: operating_procedure
asset_classes: [pump]
applies_to: [BFP-101, BFP-102]
site: NorthPlant
revision: B
effective_date: 2024-09-02
status: superseded
owner: Unit 1 Operations Superintendent
---

# Boiler Feed Pump Operation and Alarm Response

> This revision is superseded by SOP-BFP-001 rev C and is kept for record only.

## 1 Purpose and scope

This procedure tells the Unit 1 control room operator and the field operator how to run
Boiler Feed Pump 101 (BFP-101) and Boiler Feed Pump 102 (BFP-102) and how to respond to
the pump alarms. BFP-101 is the duty pump and BFP-102 is the standby pump.

The procedure applies at NorthPlant, Unit 1.

## 2 References

- TSG-PUMP-002, Centrifugal Pump Troubleshooting Guide
- SAF-005, Isolation and Lockout of Rotating Equipment

## 3 Operating limits

| Parameter | Normal | Alarm | Trip |
|---|---|---|---|
| Suction pressure | 4.5 to 6.0 bar g | 3.0 bar g (low) | 2.0 bar g (low) |
| Suction strainer differential pressure | below 0.5 bar | 0.8 bar (limit) | none |
| Discharge flow | above 35 percent of rated flow | 35 percent (low) | none |
| Bearing temperature | below 75 C | 85 C (high) | 95 C (high) |
| Bearing housing vibration | below 4.5 mm/s | 7.1 mm/s (high) | 11 mm/s (high) |

The minimum continuous flow of each pump is 35 percent of rated flow.

## 4 Alarm response

### 4.1 General rules

Acknowledge the alarm, read the live value and send the field operator to the pump for
every high and critical alarm. Record the alarm and the action in the shift log.

### 4.2 Low Suction Pressure

The Low Suction Pressure alarm is raised at 3.0 bar g. The pump trips at 2.0 bar g.

1. Check the level in deaerator DA-110 and restore it if it is low.
2. Check the suction strainer differential pressure at the local gauge. The limit is
   0.8 bar.
3. If the strainer differential pressure is over 0.8 bar, plan a changeover to BFP-102.
4. The pump may continue to run with low suction pressure for up to 30 minutes while the
   cause is investigated, provided the suction pressure stays above the trip value.
5. If the alarm has not cleared after 30 minutes, change over to BFP-102 under section 5.

### 4.3 High Vibration

The High Vibration alarm is raised at 7.1 mm/s. The pump trips at 11 mm/s. Have the field
operator check the pump. Continue to monitor the vibration. Change over to BFP-102 if the
vibration persists for more than 30 minutes.

### 4.4 High Bearing Temperature

The High Bearing Temperature alarm is raised at 85 C. The pump trips at 95 C. Check the
lubricating oil level and top up if required. Change over to BFP-102 if the temperature
continues to rise.

### 4.5 Low Discharge Flow

The Low Discharge Flow alarm is raised at 35 percent of rated flow. Confirm that the
minimum flow recirculation valve has opened and check the boiler demand.

### 4.6 Seal Leak Detected

Change over to BFP-102, stop BFP-101 and isolate it under SAF-005. Tell the shift
supervisor.

## 5 Changeover to the standby pump

1. Tell the boiler operator that a changeover is about to start.
2. Start BFP-102 and confirm suction pressure above 4.5 bar g.
3. Open the BFP-102 discharge valve and confirm flow above 35 percent.
4. Stop BFP-101 and confirm that its discharge check valve has seated.
5. Record the changeover in the shift log.

## 6 Revision history

| Revision | Date | Change |
|---|---|---|
| B | 2024-09-02 | Standby pump changeover steps added. |
| A | 2022-05-09 | First issue. |
