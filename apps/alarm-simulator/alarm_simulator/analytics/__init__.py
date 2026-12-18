"""Alarm analytics: pure functions that turn lists of alarms into findings.

Each module holds one analysis. The functions take alarms that the caller has
already selected, and return immutable result objects. They do no I/O and keep
no state, so every number they return can be recomputed from the alarm list.
"""
