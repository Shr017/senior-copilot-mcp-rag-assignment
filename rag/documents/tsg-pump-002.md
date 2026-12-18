---
doc_id: TSG-PUMP-002
title: Centrifugal Pump Troubleshooting Guide
doc_type: troubleshooting_guide
asset_classes: [pump]
applies_to: [BFP-101, BFP-102, PP-420, CCP-510]
site: all
revision: B
effective_date: 2025-11-10
status: current
owner: Rotating Equipment Engineering
---

# Centrifugal Pump Troubleshooting Guide

## 1 Purpose

This guide helps operators, technicians and reliability engineers find the cause of the
common alarms on centrifugal pumps. It explains what each symptom means, how the symptoms
are linked, and which checks separate one cause from another. It does not replace the
operating procedure of the pump. The limits and the immediate actions are in the operating
procedure, for example SOP-BFP-001 for the boiler feed pumps.

## 2 How pump alarms are linked

Pump alarms seldom come alone. A restriction on the suction side lowers the suction
pressure. When the pressure at the impeller eye falls below the vapour pressure of the
liquid, vapour bubbles form and collapse inside the pump. This is cavitation. Cavitation
shakes the rotor, so vibration rises within minutes. The vibration loads the bearings, so
bearing temperature rises some tens of minutes later. Long exposure damages the mechanical
seal, which then leaks.

The usual chain on a boiler feed pump is therefore:

1. Low Suction Pressure
2. Low Discharge Flow
3. High Vibration, typically 2 to 10 minutes after the suction pressure alarm
4. High Bearing Temperature, typically 10 to 30 minutes after the vibration alarm
5. Seal Leak Detected, after repeated events

Treat the first alarm in the chain as the problem and the later alarms as consequences.
Replacing a bearing does not cure a pump that is short of suction head.

## 3 Cavitation and low suction pressure

### 3.1 Symptoms

- Suction pressure below the alarm value, for the boiler feed pumps 3.0 bar g
- A crackling noise at the suction end, like gravel in the casing
- Discharge pressure and flow that swing
- Vibration that rises with broadband noise, not at a single frequency
- Pitting on the impeller inlet vanes at the next inspection

### 3.2 Causes and checks

| Probable cause | Check | Finding that confirms it |
|---|---|---|
| Fouled suction strainer | Strainer differential pressure | Above 0.5 bar on the boiler feed pumps |
| Low level in the suction vessel | Vessel level | Deaerator DA-110 below 60 percent |
| Suction valve not fully open | Valve position at the pump | Stem not at the open stop |
| Liquid too hot for the pressure | Suction temperature and vessel pressure | Margin to saturation under 5 C |
| Pump run far above rated flow | Discharge flow | Flow above 110 percent of rated |

A fouled suction strainer is the most frequent cause on feedwater service. Corrosion
product and resin fines collect on the mesh after a deaerator upset or after work on the
condensate system. The differential pressure then climbs over days, and the Low Suction
Pressure alarm starts to recur at high load.

### 3.3 Net positive suction head

The net positive suction head available must exceed the head the pump requires by at
least 1 metre at every flow. Each 0.1 bar of strainer differential pressure removes about
1 metre of available head. A strainer at 0.5 bar has therefore used the whole design
margin of the boiler feed pumps, which is why 0.5 bar is the limit.

## 4 High vibration

Vibration is measured as velocity on the bearing housings. For the boiler feed pumps the
alarm is 7.1 mm/s and the trip is 11 mm/s.

| Pattern | Likely cause |
|---|---|
| Rises with a suction pressure or flow alarm, broadband | Cavitation, see section 3 |
| Steady at running speed, grows over weeks | Imbalance from impeller wear or deposit |
| Twice running speed, high axial component | Misalignment of pump and motor |
| Appears below minimum flow | Recirculation, flow under 35 percent of rated |
| Sudden step change | Loose foundation bolt or broken coupling element |

Vibration caused by cavitation disappears when the suction condition is restored. If the
vibration stays after a changeover and a strainer clean, request a vibration survey.

## 5 High bearing temperature

For the boiler feed pumps the alarm is 85 C and the trip is 95 C.

- Follows a vibration alarm by 10 to 30 minutes: consequence of the vibration. Cure the
  cause of the vibration.
- Rises slowly over days with normal vibration: degraded or contaminated lubricating oil,
  or a low oil level.
- Rises after a bearing change: too much grease, wrong clearance or a blocked cooler.
- One bearing only, with high axial vibration: thrust overload from a worn balance device.

## 6 Mechanical seal leakage

A seal leaks after dry running, after cavitation, when the seal flush is blocked or when
the faces are worn. A Seal Leak Detected alarm on hot feedwater service is a safety alarm
because the leak flashes to steam. The pump is changed over and isolated before any
inspection. Two seal leaks on the same pump inside 90 days call for a root cause review of
the suction condition, not only a seal change.

## 7 Low discharge flow

Low flow with normal suction pressure points downstream: a control valve closing, a
blocked discharge strainer or low demand. Low flow together with low suction pressure
points upstream and is handled as section 3. Running below the minimum continuous flow of
35 percent overheats the liquid in the casing and causes recirculation damage.

## 8 When to involve reliability engineering

Send the case to the reliability engineer when the same alarm keeps returning after the
standard action, when two alarms of the chain in section 2 appear together more than
twice in a week, or when the escalation thresholds of ESC-006 are met.
