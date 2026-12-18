---
doc_id: MNT-PUMP-004
title: Boiler Feed Pump Maintenance Guide
doc_type: maintenance_guide
asset_classes: [pump]
applies_to: [BFP-101, BFP-102]
site: NorthPlant
revision: C
effective_date: 2026-02-02
status: current
owner: NorthPlant Maintenance Planning
---

# Boiler Feed Pump Maintenance Guide

## 1 Purpose

This guide describes the planned maintenance of Boiler Feed Pump 101 (BFP-101) and Boiler
Feed Pump 102 (BFP-102) and the corrective tasks most often raised from pump alarms. It
is written for maintenance planners and mechanical technicians.

## 2 Safety

All tasks in this guide that open the pump, the strainer or the coupling guard are done
under SAF-005, Isolation and Lockout of Rotating Equipment. The pump is changed over to
the standby pump by operations under SOP-BFP-001 before it is handed over.

## 3 Planned maintenance schedule

| Task | Interval | Craft | Section |
|---|---|---|---|
| Suction strainer cleaning | 60 days | Mechanical | 4 |
| Vibration survey | 30 days | Condition monitoring | 5 |
| Lubricating oil sample | 90 days | Condition monitoring | 6 |
| Lubricating oil change | 12 months | Mechanical | 6 |
| Coupling alignment check | 12 months | Mechanical | 7 |
| Mechanical seal inspection | 24 months | Mechanical | 8 |
| Major overhaul | 48 months | Mechanical | 9 |

## 4 Suction strainer cleaning

### 4.1 When to clean

The suction strainer is cleaned every 60 days. It is also cleaned on condition when the
differential pressure reaches the limit of 0.5 bar, or when operations raise a work order
after a Low Suction Pressure alarm. Record the differential pressure before and after
cleaning on the work order.

### 4.2 Task steps

1. Confirm the pump is isolated, vented and drained and that both gauges read zero.
2. Slacken the cover bolts in sequence and crack the cover open away from the body.
3. Lift out the strainer basket. Photograph the deposit before cleaning.
4. Wash the basket with low pressure water. Do not use a wire brush on the mesh.
5. Inspect the mesh for tears and the basket seat for damage. Replace a damaged basket.
6. Fit a new cover gasket, refit the basket and tighten the cover bolts in sequence.
7. Hand the pump back to operations for filling, venting and a test run.

### 4.3 What the deposit tells you

Black magnetic deposit is corrosion product from the condensate system. Amber beads are
resin fines from the polishing plant. Fibrous material is debris from recent work
upstream. Report the type of deposit on the work order, because a strainer that fouls in
less than 60 days points to a source upstream that needs its own action.

## 5 Vibration survey

Vibration is measured as velocity on both bearing housings in the horizontal, vertical
and axial directions. The alarm value is 7.1 mm/s and the trip value is 11 mm/s.

| Overall velocity | Condition | Action |
|---|---|---|
| below 4.5 mm/s | Good | None |
| 4.5 to 7.1 mm/s | Watch | Repeat the survey in 7 days |
| above 7.1 mm/s | Alarm | Spectrum analysis and a work order |
| above 11 mm/s | Trip | Pump stays off line until the cause is found |

A survey taken while the pump is cavitating is not valid for trending. Note the suction
pressure and the flow at the time of the survey.

## 6 Bearings and lubrication

The pump has two sleeve journal bearings and a tilting pad thrust bearing, oil
lubricated from a ring oiler. The bearing temperature alarm is 85 C and the trip is 95 C.

- Check the oil level at the sight glass on every operator round.
- Sample the oil every 90 days for viscosity, water content and wear metals.
- Change the oil every 12 months or when water content exceeds 500 ppm.
- Replace a bearing when the clearance exceeds the maker's limit or after any run above
  the trip temperature.

A bearing that has run hot after repeated cavitation is inspected even if the temperature
came back to normal, because the white metal may have wiped.

## 7 Coupling alignment

Check alignment with the pump at operating temperature where possible. The limits are
0.05 mm offset and 0.05 mm per 100 mm angularity. Record the readings as found and as
left.

## 8 Mechanical seal

Inspect the seal faces, the secondary seals and the flush line orifice. Replace the seal
after any dry run and after a Seal Leak Detected alarm. Clean the seal flush strainer at
every seal inspection.

## 9 Major overhaul

The rotor is removed, the impellers and wear rings are measured, and the balance device
is inspected. Cavitation pitting on the first stage impeller is recorded with photographs
and reported to rotating equipment engineering.

## 10 Work order close-out

Every work order records the cause found, the parts used, the readings as found and as
left, and the alarm that led to the work if there was one. A repeat work order for the
same failure inside 90 days is flagged to the reliability engineer.
