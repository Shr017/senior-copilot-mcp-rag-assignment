---
doc_id: TSG-COMP-008
title: Centrifugal Compressor Troubleshooting Guide
doc_type: troubleshooting_guide
asset_classes: [compressor]
applies_to: [PGC-301, RGC-302, AC-201, IAC-202]
site: all
revision: B
effective_date: 2025-08-25
status: current
owner: Rotating Equipment Engineering
---

# Centrifugal Compressor Troubleshooting Guide

## 1 Purpose

This guide helps operators and engineers find the cause of the common alarms on the
centrifugal compressors: Process Gas Compressor 301 (PGC-301) and Recycle Gas Compressor
302 (RGC-302) at SouthPlant, and Air Compressor 201 (AC-201) and Instrument Air
Compressor 202 (IAC-202) at NorthPlant. The immediate actions are in the operating
procedure of each machine. This guide explains the symptoms and the checks.

## 2 Compressor surge

### 2.1 What surge is

Surge is the reversal of flow through a centrifugal compressor. It happens when the flow
falls below the minimum the compressor can sustain at the pressure ratio it is asked to
deliver. The gas flows backward, the discharge pressure collapses, forward flow returns,
and the cycle repeats every one to three seconds until the operating point moves away
from the surge line.

### 2.2 Symptoms

- A Surge Detected alarm from the anti-surge controller
- A deep repeating booming noise from the machine and its piping
- Suction flow, discharge pressure and motor current swinging together
- Axial vibration and thrust bearing temperature rising
- A High Discharge Temperature alarm a few minutes later, because hot gas is recycled
  through the machine

### 2.3 Causes and checks

| Probable cause | Check | Finding that confirms it |
|---|---|---|
| Anti-surge valve slow or stuck | Valve stroke test and positioner | Opens in more than 2 seconds |
| Surge margin set too small | Controller surge control line | Margin under 10 percent of flow |
| Downstream demand dropped | Process flow to the consumer | Step fall before the event |
| Fouled suction filter or cooler | Differential pressure | Above the maker's limit |
| Flow transmitter fault | Compare with the redundant transmitter | Deviation over 5 percent |
| Gas lighter than design | Gas analysis, molecular weight | Outside the design range |

### 2.4 Operator response

Open the anti-surge valve in manual if the controller has not already opened it. Reduce
the pressure ratio by lowering the discharge pressure setpoint. Do not hold a machine in
surge. A compressor that surges more than 3 times in 10 minutes is unloaded and, if surge
continues, stopped. Each surge cycle reverses the thrust load and shortens bearing and
seal life.

## 3 High discharge temperature

A High Discharge Temperature alarm that follows a Surge Detected alarm is a consequence
of the surge and clears when the surge stops. When there has been no surge, check the
following.

| Probable cause | Check |
|---|---|
| Intercooler or aftercooler fouled | Cooling water flow and approach temperature |
| High suction temperature | Upstream cooler and ambient temperature |
| Pressure ratio above design | Suction and discharge pressure |
| Internal recirculation from worn seals | Efficiency calculated from the last test |
| Anti-surge valve leaking or left open | Valve position and downstream temperature |

The discharge temperature limit protects the seals and, on air service, prevents oil
vapour ignition. Reduce the load before the trip value is reached.

## 4 High vibration

| Pattern | Likely cause |
|---|---|
| Sub-synchronous, appears with surge | Surge or rotating stall |
| At running speed, grows over weeks | Fouling or erosion of the impeller |
| At running speed, sudden step | Lost blade material or liquid carry-over |
| Twice running speed | Misalignment |

Liquid carry-over from the suction drum is checked first on PGC-301 and RGC-302. Check
the suction drum level and its high level alarm history before restarting.

## 5 Low lube oil pressure and high bearing temperature

Check the oil filter differential pressure, the standby oil pump auto-start and the oil
cooler. A thrust bearing temperature that rises after repeated surge events is inspected
at the next opportunity, because surge overloads the thrust bearing in both directions.

## 6 Air compressors AC-201 and IAC-202

Loss of instrument air affects every control valve at NorthPlant, so IAC-202 alarms are
treated with the urgency of the highest criticality asset. The common alarms are low
discharge pressure, high discharge temperature and dryer dew point high. Check the inlet
filter, the intercooler, the unloading valve and the dryer changeover sequence. If IAC-202
cannot hold header pressure, start AC-201 and cross-tie the plant air header.

## 7 When to involve reliability engineering

Escalate under ESC-006 when Surge Detected recurs 3 or more times in 24 hours on one
machine, when surge is followed by a vibration trip, or when the anti-surge valve fails a
stroke test. Send the trend of flow, pressure ratio and valve position with the case.
