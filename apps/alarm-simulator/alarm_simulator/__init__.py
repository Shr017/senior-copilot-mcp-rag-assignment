"""Alarm Management API simulator.

A self-contained FastAPI service that stands in for a plant alarm management
system. It serves a deterministic, generated alarm history over the HTTP
contract in ``postman/`` so the rest of the system can be developed, tested
and demonstrated without access to a real plant.
"""

SERVICE_NAME = "alarm-api-simulator"
SERVICE_VERSION = "1.0.0"
