"""One synthetic person, from bank files to a confirmed budget and the weeks after it."""

from datetime import date

from sqlalchemy.orm import Session

from budgie import categorise, config, ledger, synth
from budgie.cycles.calendar import Rhythm

# When each person confirms their budget. The monthly person's scripted answers
# need a shop that first appears at the end of October.
CONFIRMED: dict[Rhythm, date] = {
    "weekly": date(2026, 10, 12),
    "fortnightly": date(2026, 10, 12),
    "monthly": date(2026, 11, 16),
}


def load(
    session: Session, account_id: int, persona: Rhythm, as_of: date, settings: config.Settings
) -> None:
    """Load a person into an empty account. Every answer is scripted, so no key is needed."""
    confirmed = CONFIRMED[persona]
    if not confirmed <= as_of <= synth.LAST_DAY:
        raise ValueError(
            f"The {persona} person confirms a budget on {confirmed}, and their history ends on"
            f" {synth.LAST_DAY}. Choose a date between the two."
        )
    before = synth.generate(1, confirmed, profile=settings.profile, persona=persona)
    ledger.import_file(session, account_id, before.export, received_on=confirmed)
    synth.setup(session, account_id, persona, confirmed, settings)
    session.commit()
    after = synth.generate(1, as_of, profile=settings.profile, persona=persona)
    ledger.import_file(session, account_id, after.export, received_on=as_of)
    for statement in after.statements[-3:]:
        ledger.import_file(session, account_id, statement.pdf, received_on=as_of)
    categorise.run(session, account_id, settings=settings)
