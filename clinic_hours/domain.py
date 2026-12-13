"""Calendar, money and record rules shared by all interfaces."""

from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, model_validator

TORONTO = ZoneInfo("America/Toronto")
D = Decimal
CENT = D(".01")


def today() -> date:
    return datetime.now(TORONTO).date()


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def money(n) -> str:
    return f"${n:,.2f}"


def duration(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    return f"{h:,} h" + (f" {m} min" if m else "")


class Record(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    kind: Literal["shift", "pay", "annual", "expense"]
    day: date
    party: int | None = None
    minutes: int = Field(default=0, ge=0, le=527040)
    rate: Decimal = Field(default=D(0), ge=0, max_digits=10, decimal_places=2)
    amount: Decimal = Field(default=D(0), ge=0, max_digits=14, decimal_places=2)
    frequency: str = ""
    start: date | None = None
    end: date | None = None
    vendor: str = Field(default="", max_length=120)
    category: str = ""
    percent: int = Field(default=100, ge=0, le=100)
    review: bool = False
    receipt: str = ""
    notes: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def validate_fields(self):
        if self.kind != "expense" and not self.party:
            raise ValueError("Choose a clinic or employer.")
        if self.kind == "shift":
            if not 0 < self.minutes <= 1440 or self.rate <= 0:
                raise ValueError("Enter a duration up to 24 hours and a positive rate.")
            self.amount = cents(self.minutes * self.rate / 60)
        elif self.kind == "expense":
            if not self.vendor or not self.category:
                raise ValueError("Enter a vendor and category.")
        elif self.kind == "pay":
            if not self.start or not self.end or self.start > self.end:
                raise ValueError("Check the pay period dates.")
            if self.minutes > ((self.end - self.start).days + 1) * 1440:
                raise ValueError("Hours exceed the length of this pay period.")
        if self.amount <= 0:
            raise ValueError("Enter a positive amount.")
        return self

    @property
    def business(self):
        return cents(self.amount * self.percent / 100)


def sum_money(records) -> Decimal:
    return sum((r.amount for r in records), D(0))


def totals(records: list[Record], year: int):
    rows = [r for r in records if r.day.year == year and (r.kind == "annual" or r.day <= today())]
    work = [r for r in rows if r.kind == "shift"]
    annual = {r.party: r for r in rows if r.kind == "annual"}
    pay = [r for r in rows if r.kind == "pay"]
    expenses = [r for r in rows if r.kind == "expense"]
    employee = sum_money(annual.values()) + sum_money(r for r in pay if r.party not in annual)
    # Zero annual hours means unknown. Preserve any detailed hours already recorded.
    minutes = sum(r.minutes for r in annual.values()) + sum(
        r.minutes for r in pay if r.party not in annual or not annual[r.party].minutes
    )
    earned = sum_money(work)
    cost = sum((r.business for r in expenses if not r.review), D(0))
    pending = sum((r.business for r in expenses if r.review), D(0))
    return dict(
        clinic=earned,
        employee=employee,
        gross=earned + employee,
        cost=cost,
        pending=pending,
        net=earned - cost,
        combined=earned + employee - cost,
        clinic_minutes=sum(r.minutes for r in work),
        employee_minutes=minutes,
    )


def monthly(records: list[Record], year: int):
    points = []
    for month in range(1, 13):
        day = date(year, month, 1)
        if day > today():
            break
        rows = [
            r for r in records if r.day.year == year and r.day.month == month and r.kind != "annual"
        ]
        result = totals(rows, year)
        points.append(
            {
                "Month": day.strftime("%b"),
                "Clinic income": result["clinic"],
                "Expenses": result["cost"],
                "Employee pay": result["employee"],
                "Hours": result["clinic_minutes"] / 60,
            }
        )
    return points
