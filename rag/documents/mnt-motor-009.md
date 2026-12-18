---
doc_id: MNT-MOTOR-009
title: Electric Motor Maintenance Guide
doc_type: maintenance_guide
asset_classes: [motor]
applies_to: [CTM-501, CPM-502, CDM-503]
site: EastRefinery
revision: A
effective_date: 2025-10-06
status: current
owner: EastRefinery Electrical Maintenance
---

# Electric Motor Maintenance Guide

## 1 Purpose

This guide describes the planned maintenance of the medium voltage and low voltage
induction motors of Unit 5 at EastRefinery and the corrective checks for their common
alarms. The motors covered are Cooling Tower Fan Motor 501 (CTM-501), Crude Charge Pump
Motor 502 (CPM-502) and Conveyor Drive Motor 503 (CDM-503).

### 1.1 Alarms covered by this guide

| Alarm | Type | First check | Section |
|---|---|---|---|
| High Winding Temperature | device | Cooling air path and motor current | 4 |
| Motor Overload | device | Load of the driven machine | 5 |
| Bearing Vibration High | device | Bearing condition and grease | 6 |
| Emergency Stop Activated | safety | Reason for the stop, at the machine | 2 |

## 2 Safety

Work on a motor or its driven machine is done under SAF-005. The circuit breaker is
racked out, locked and tagged, and the motor terminals are proved dead and earthed before
the terminal box is opened. An Emergency Stop Activated alarm is investigated at the
machine before any reset.

## 3 Planned maintenance schedule

| Task | Interval | Craft |
|---|---|---|
| Visual inspection and cleaning of cooling fins | 30 days | Electrical |
| Vibration survey | 60 days | Condition monitoring |
| Bearing regreasing | 2000 running hours | Electrical |
| Insulation resistance test | 12 months | Electrical |
| Winding temperature detector check | 12 months | Instrument |
| Protection relay test | 24 months | Electrical |

## 4 High winding temperature

### 4.1 Limits

The motors have class F insulation and are operated to class B temperature rise. The
High Winding Temperature alarm is set at 130 C and the trip at 145 C, measured by
resistance temperature detectors embedded in the stator slots.

### 4.2 Causes and checks

| Probable cause | Check |
|---|---|
| Blocked cooling air path | Fins, fan cowl and air inlet for dust and debris |
| Overload | Motor current against the rating plate |
| High ambient temperature | Air temperature at the motor inlet |
| Voltage unbalance | Phase voltages, unbalance over 1 percent |
| Too many starts | Start counter, more than 2 hot starts per hour |
| Failed temperature detector | Compare the three detectors of the phase |

One detector reading far above the other two with normal current is usually a failed
detector, not a hot winding. Confirm with a resistance measurement before the alarm is
dismissed, and raise a work order to replace the detector.

### 4.3 Corrective action

Clean the cooling path first, because it is the most frequent cause on CTM-501 and
CDM-503, which stand in dusty and wet locations. Reduce the load if the current is above
the rating. Each 10 C of winding temperature above the rated value halves insulation
life, so a recurring High Winding Temperature alarm is not left for the next outage.

## 5 Motor overload

A Motor Overload alarm means the thermal model in the protection relay has passed its
alarm stage. Check the driven machine before the motor: a pump at high flow, a conveyor
with a jammed belt or a fan with a damaged blade all overload a healthy motor. Reset the
relay once only. A second overload within the hour is investigated by an electrician.

## 6 Bearings

### 6.1 Bearing vibration

The Bearing Vibration High alarm is set at 4.5 mm/s and the trip at 9.0 mm/s for these
motors. A reading that rises slowly points to bearing wear or loss of grease. A sudden
rise points to a failed cage, a soft foot or a coupling problem.

### 6.2 Regreasing

Regrease every 2000 running hours with the motor running, using the grease type on the
lubrication plate. Remove the drain plug first so that old grease can leave the housing.
Over-greasing is as harmful as under-greasing, because the grease churns and overheats
the bearing. Record the quantity added.

### 6.3 Replacement

Replace bearings on condition from the vibration spectrum, or at 40000 running hours.
Use an induction heater, never a flame. Check for shaft currents on CPM-502, which is fed
from a variable speed drive, and confirm the insulated bearing at the non-drive end.

## 7 Insulation testing

Measure insulation resistance for one minute at 5 kV on CPM-502 and at 1 kV on the low
voltage motors. The minimum acceptable value is 100 megohm for CPM-502. A polarisation
index below 2.0 calls for drying or cleaning of the winding.

## 8 Records

Record every reading as found and as left on the work order. A motor with a repeat alarm
inside 90 days is reported to the reliability engineer under ESC-006.
