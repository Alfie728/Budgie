"""Versioned cycle settings. Starts are inclusive, ends exclusive (decision 112)."""

from datetime import date
from fractions import Fraction

from pydantic import NonNegativeInt
from sqlalchemy import BigInteger, ForeignKey, ForeignKeyConstraint, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from budgie import accounts
from budgie.db import Base
from budgie.model import Model

from .calendar import DAY, Rhythm, Schedule


class Settings(Model):
    rhythm: Rhythm
    payday: date
    buffer: NonNegativeInt | None
    primary: int | None = None

    def schedule(self) -> Schedule:
        # A monthly cycle starts on the payday, so month-end pay funds the
        # month ahead. A payday past a short month's end falls on its last day.
        anchor = self.payday
        if self.rhythm == "weekly":
            anchor -= DAY * anchor.weekday()
        return Schedule(rhythm=self.rhythm, anchor=anchor)


class Cycle(Model):
    start: date
    end: date
    settings: Settings

    @property
    def part(self) -> Fraction:
        """How much of a full cycle this is. Only a transition cycle is less than 1."""
        full = self.settings.schedule().containing(self.start)
        return Fraction((self.end - self.start).days, (self.end - full).days)

    def share(self, cents: int) -> int:
        """Prorate a transition cycle by actual days, including leap days."""
        full = self.settings.schedule().containing(self.start)
        days = (self.end - full).days
        return (cents * (self.end - self.start).days + days // 2) // days


class _Settings(Base):
    __tablename__ = "cycle_settings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id", "primary"],
            ["merchants.account_id", "merchants.id"],
            name="primary_payer_fk",
        ),
    )
    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id"), primary_key=True)
    effective: Mapped[date] = mapped_column(primary_key=True)
    rhythm: Mapped[str]
    payday: Mapped[date]
    buffer: Mapped[int] = mapped_column(BigInteger)
    primary: Mapped[int | None] = mapped_column(BigInteger)


class _Cycle(Base):
    __tablename__ = "cycles"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id", "effective"], ["cycle_settings.account_id", "cycle_settings.effective"]
        ),
    )
    account_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    start: Mapped[date] = mapped_column(primary_key=True)
    end: Mapped[date]
    effective: Mapped[date]


def _setting(session: Session, account_id: int, day: date) -> _Settings | None:
    return session.scalar(
        select(_Settings)
        .where(_Settings.account_id == account_id, _Settings.effective <= day)
        .order_by(_Settings.effective.desc())
        .limit(1)
    )


def _period(settings: Settings, day: date, effective: date) -> Cycle:
    schedule = settings.schedule()
    start = schedule.containing(day)
    return Cycle(start=max(effective, start), end=schedule.shift(start, 1), settings=settings)


def at(session: Session, account_id: int, day: date) -> Cycle:
    setting = _setting(session, account_id, day)
    if not setting:
        raise ValueError("No cycle settings for this date")
    return _period(Settings.model_validate(setting, from_attributes=True), day, setting.effective)


def previous(session: Session, account_id: int, cycle: Cycle) -> Cycle:
    return at(session, account_id, cycle.start - DAY)


def since_first(session: Session, account_id: int, through: date) -> list[Cycle]:
    """Every budget cycle that has started by `through`, oldest first (decision 144)."""
    start = session.scalar(
        select(func.min(_Settings.effective)).where(_Settings.account_id == account_id)
    )
    found = []
    while start and start <= through:
        cycle = at(session, account_id, start)
        found.append(cycle)
        start = cycle.end
    return found


def preview(session: Session, account_id: int, as_of: date, settings: Settings) -> Cycle:
    current = _setting(session, account_id, as_of)
    start = at(session, account_id, as_of).end if current else settings.schedule().containing(as_of)
    return _period(settings, start, start)


def configure(session: Session, account_id: int, as_of: date, settings: Settings) -> Cycle:
    """Save the next schedule and freeze all periods up to its first cycle."""
    if settings.buffer is None:
        raise ValueError("Confirm the cash buffer")
    accounts.lock(session, account_id)
    cycle = preview(session, account_id, as_of, settings)
    if session.scalar(
        select(_Settings.effective)
        .where(_Settings.account_id == account_id, _Settings.effective >= cycle.start)
        .limit(1)
    ):
        raise ValueError("A later schedule is already confirmed")
    current = _setting(session, account_id, as_of)
    if current:
        last = session.scalar(
            select(_Cycle.end)
            .where(_Cycle.account_id == account_id)
            .order_by(_Cycle.start.desc())
            .limit(1)
        )
        assert last
        old = Settings.model_validate(current, from_attributes=True)
        while last < cycle.start:
            period = _period(old, last, current.effective)
            session.add(
                _Cycle(
                    account_id=account_id, start=last, end=period.end, effective=current.effective
                )
            )
            last = period.end
    session.add(_Settings(account_id=account_id, effective=cycle.start, **settings.model_dump()))
    session.flush()
    session.add(
        _Cycle(account_id=account_id, start=cycle.start, end=cycle.end, effective=cycle.start)
    )
    session.flush()
    return cycle
