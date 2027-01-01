"""Observe production's checked answers and saved state (decisions 125 and 130)."""

from sqlalchemy.orm import Session

from budgie import accounts, categorise, config, ledger, llm
from budgie.model import Model
from budgie.synth.export import export_csv
from budgie.synth.history import HistoryRow

from .dataset import Example
from .shared.asking import TRANSPORT as TRANSPORT
from .shared.guard import Guard


class Outcome(Model):
    sent: bool
    answer: llm.Answer | None
    failure: llm.Failure | None
    saved_category: str | None
    unresolved: bool = False
    retried: llm.Failure | None = None


def observe(
    session: Session, examples: tuple[Example, ...], tagger: llm.Tagger
) -> tuple[Outcome, ...]:
    """Import a fresh account. Return one outcome per example in input order."""
    guard = Guard(config.load())
    if isinstance(tagger, llm.Live) and tagger.settings.profile != guard.settings.profile:
        raise config.ConfigError("Expected a synthetic tagger")
    if not 1 <= len(examples) <= 25 or len({e.persona for e in examples}) != 1:
        raise ValueError("Expected 1 to 25 examples from one persona")
    keys = [(e.event.posted_date, e.event.amount_cents, e.event.description) for e in examples]
    if len(set(keys)) != len(keys):
        raise ValueError("Ambiguous planted rows")
    balance = 500000
    rows = []
    for e in sorted(examples, key=lambda e: e.event.posted_date):
        balance += e.event.amount_cents
        rows.append(HistoryRow(event=e.event, statement_text=[], balance_cents=balance))
    with session.begin():
        account = accounts.create(session)
        ledger.import_file(session, account, export_csv(rows))

    result = categorise.run(session, account, tagger)
    # A group fits one call. A failed call saved no answers, so the same
    # account still has empty lookups and the starting types (decision 133).
    retried: llm.Failure | None = next(
        (r.failure for r in result.rows if r.failure in TRANSPORT), None
    )
    if retried:
        result = categorise.run(session, account, tagger)
    saved = {
        (r.row.posted_date, r.row.amount_cents, r.row.description): Outcome(
            sent=r.sent,
            answer=r.answer,
            failure=r.failure,
            saved_category=r.row.category,
            unresolved=r.row.source is None,
            retried=retried if r.sent else None,
        )
        for r in result.rows
    }
    if len(result.rows) != len(keys) or saved.keys() != set(keys):
        raise RuntimeError("Imported rows differ from the synthetic cases")
    return tuple(saved[key] for key in keys)
