"""Company days off used by pool scheduling."""
from datetime import date, timedelta
from functools import lru_cache

from .models import CompanyHoliday


def orthodox_easter(year):
    """Julian Easter converted to the Gregorian calendar (modern years)."""
    a, b, c = year % 4, year % 7, year % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    month, day = divmod(d + e + 114, 31)
    offset = year // 100 - year // 400 - 2
    return date(year, month, day + 1) + timedelta(days=offset)


@lru_cache(maxsize=32)
def greek_holidays(year):
    """Default company holiday dates; admin records override these."""
    easter = orthodox_easter(year)
    return frozenset({
        date(year, 1, 1),
        date(year, 1, 6),
        easter - timedelta(days=48),  # Clean Monday
        date(year, 3, 25),
        easter - timedelta(days=2),   # Good Friday
        easter,
        easter + timedelta(days=1),   # Easter Monday
        date(year, 5, 1),             # Override if officially transferred
        easter + timedelta(days=50),  # Holy Spirit Monday
        date(year, 8, 15),
        date(year, 10, 28),
        date(year, 12, 25),
        date(year, 12, 26),
    })


def is_company_day_off(day):
    """An explicit admin setting takes priority over default holidays."""
    override = CompanyHoliday.objects.filter(date=day).values_list(
        'is_day_off', flat=True
    ).first()
    if override is not None:
        return override
    return day in greek_holidays(day.year)
