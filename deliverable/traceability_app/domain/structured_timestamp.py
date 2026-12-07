from __future__ import annotations
from datetime import datetime, timezone
from typing import Callable
import calendar
from ..common import DomainError

class StructuredTimestamp:

    def __init__(self, year: int, month: int, day: int, hour: int, minute: int) -> None:
        for value, lower, upper, code in [(year, 1, 9999, 'INVALID_YEAR'), (month, 1, 12, 'INVALID_MONTH')]:
            if type(value) is not int or not lower <= value <= upper:
                raise DomainError(code, 'Invalid timestamp component')
        for value, upper, code in [(day, calendar.monthrange(year, month)[1], 'INVALID_DAY'), (hour, 23, 'INVALID_HOUR'), (minute, 59, 'INVALID_MINUTE')]:
            lower = 1 if code == 'INVALID_DAY' else 0
            if type(value) is not int or not lower <= value <= upper:
                raise DomainError(code, 'Invalid timestamp component')
        self.year, self.month, self.day, self.hour, self.minute = (year, month, day, hour, minute)

    def getYear(self) -> int:
        return self.year

    def getMonth(self) -> int:
        return self.month

    def getDay(self) -> int:
        return self.day

    def getHour(self) -> int:
        return self.hour

    def getMinute(self) -> int:
        return self.minute

    @staticmethod
    def fromClock(clock: Callable[[], datetime] | None=None) -> StructuredTimestamp:
        value = clock() if clock is not None else datetime.now(timezone.utc)
        if not isinstance(value, datetime):
            raise DomainError('INVALID_INPUT', 'Clock must return datetime')
        return StructuredTimestamp(value.year, value.month, value.day, value.hour, value.minute)
