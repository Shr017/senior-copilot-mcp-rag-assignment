"""In-memory store of the calculations that clients have generated.

A generated calculation is only a record: a calculation type, the alarm
selection to run it over, and an identifier. The store keeps a bounded number
of records and evicts the oldest first, so a client that generates
calculations in a loop cannot exhaust the process memory.
"""

import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from alarm_simulator.analytics.calculations import CalculationType

DEFAULT_MAX_CALCULATIONS: Final = 256
CALCULATION_ID_PREFIX: Final = "calc-"
_ID_HEX_DIGITS: Final = 12


@dataclass(frozen=True, slots=True)
class CalculationScope:
    """The alarm selection of a calculation."""

    site: str | None
    unit: str | None
    asset_ids: tuple[str, ...] | None
    start_time: datetime
    end_time: datetime


@dataclass(frozen=True, slots=True)
class StoredCalculation:
    """A calculation a client has generated and may execute later."""

    calculation_id: str
    calculation_type: CalculationType
    filters: CalculationScope
    created_at: datetime


class UnknownCalculationError(LookupError):
    """No calculation with the given identifier is in the store."""


class CalculationStore:
    """A bounded, thread-safe store of generated calculations."""

    def __init__(self, max_calculations: int = DEFAULT_MAX_CALCULATIONS) -> None:
        if max_calculations < 1:
            raise ValueError("max_calculations must be at least 1")
        self._max_calculations = max_calculations
        self._calculations: OrderedDict[str, StoredCalculation] = OrderedDict()
        self._lock = threading.Lock()

    def create(
        self, calculation_type: CalculationType, filters: CalculationScope, created_at: datetime
    ) -> StoredCalculation:
        """Record a new calculation and return it with its identifier."""
        calculation = StoredCalculation(
            calculation_id=f"{CALCULATION_ID_PREFIX}{uuid.uuid4().hex[:_ID_HEX_DIGITS]}",
            calculation_type=calculation_type,
            filters=filters,
            created_at=created_at,
        )
        with self._lock:
            self._calculations[calculation.calculation_id] = calculation
            while len(self._calculations) > self._max_calculations:
                self._calculations.popitem(last=False)
        return calculation

    def get(self, calculation_id: str) -> StoredCalculation:
        """Return the calculation with the given identifier.

        Raises:
            UnknownCalculationError: If it was never generated or has been evicted.
        """
        with self._lock:
            calculation = self._calculations.get(calculation_id)
        if calculation is None:
            raise UnknownCalculationError(calculation_id)
        return calculation

    def __len__(self) -> int:
        with self._lock:
            return len(self._calculations)
