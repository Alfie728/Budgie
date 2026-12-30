"""Resolve the ledger with local evidence (decisions 107 and 108)."""

import hashlib
from typing import Literal

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from budgie import accounts, config, ledger, llm
from budgie.model import Model

from .parse import Identity, export_locations, identify, needs_seller, normal
from .tables import Alias, CategoryRow, Merchant, TypeRow
from .tagging import SPENDING, tag


class SavedRow(Model):
    """Only the row chosen to represent a distinct key was sent in this run."""

    row: ledger.Movement
    sent: bool
    answer: llm.Answer | None
    failure: llm.Failure | None


class Result(Model):
    rows: list[SavedRow] = Field(repr=False)
    pending: int
    failed_batches: int = 0


class _Plan(Model):
    unseen: dict[str, tuple[int, Identity]]
    types: list[llm.MerchantType]


def run(
    session: Session,
    account_id: int,
    tagger: llm.Tagger | None = None,
    *,
    settings: config.Settings | None = None,
) -> Result:
    """Local runs can join the caller's transaction. Tagging needs a fresh session."""
    settings = settings or config.load()
    if isinstance(tagger, llm.Live):
        if settings.profile != tagger.settings.profile:
            raise ValueError("Tagger profile mismatch")
        settings = tagger.settings
    if settings.profile == "real" and isinstance(tagger, llm.Scripted):
        raise ValueError("Scripted tagging requires the synthetic profile")
    if tagger and session.in_transaction():
        raise ValueError("Tagging requires a session outside a transaction")
    with session.begin_nested() if session.in_transaction() else session.begin():
        plan = _resolve(session, account_id, review_cutoff=settings.review_cutoff)
    checked: dict[int, llm.Answer] = {}
    failed: dict[int, llm.Failure] = {}
    if tagger:
        keys = sorted(plan.unseen)
        for start in range(0, len(keys), 25):
            cases = {}
            for key in keys[start : start + 25]:
                if key in plan.unseen:
                    _, identity = plan.unseen[key]
                    if llm.safe(settings, identity.name, identity.location, identity.memo):
                        cases[key] = identity
            if not cases:
                continue
            try:
                answers = tag(
                    settings,
                    tagger,
                    cases,
                    [t for t in plan.types if llm.safe(settings, t.slug, t.name, t.definition)],
                )
            except llm.BatchFailure as error:
                failed = {plan.unseen[k][0]: error.kind for k in cases}
                break
            checked.update({plan.unseen[k][0]: answer for k, answer in answers.items()})
            with session.begin():
                plan = _resolve(
                    session, account_id, review_cutoff=settings.review_cutoff, answers=answers
                )

    # Read back what won, including any correction made while a call was in flight.
    with session.begin_nested() if session.in_transaction() else session.begin():
        rows = ledger.movements(session, account_id)
    return Result(
        pending=sum(row.source is None for row in rows),
        failed_batches=int(bool(failed)),
        rows=[
            SavedRow(
                row=row,
                sent=row.id in checked or row.id in failed,
                answer=checked.get(row.id),
                failure=failed.get(row.id),
            )
            for row in rows
        ],
    )


Scope = Literal["transaction", "merchant", "payee", "destination", "payer"]


class _Correction(Model):
    transaction_id: int
    category: str
    scope: Scope


def correct(
    session: Session,
    account_id: int,
    transaction_id: int,
    category: str,
    *,
    scope: Scope = "merchant",
) -> None:
    """By default correct the brand or exact transfer pair (decision 108)."""
    change = _Correction(transaction_id=transaction_id, category=category, scope=scope)
    with session.begin_nested() if session.in_transaction() else session.begin():
        if session.get(CategoryRow, (account_id, category)) is None:
            raise ValueError("Unknown category")
        _resolve(session, account_id, review_cutoff=config.load().review_cutoff, correction=change)


def _remember(
    session: Session, account_id: int, merchants: dict[str, Merchant], identity: Identity
) -> Merchant:
    if identity.key not in merchants:
        merchant = Merchant(
            account_id=account_id,
            key=identity.key,
            name=identity.name,
            direction=identity.direction,
            memo=identity.memo,
        )
        session.add(merchant)
        merchants[identity.key] = merchant
    return merchants[identity.key]


def _identities(
    session: Session, account_id: int, rows: list[ledger.Movement], merchants: dict[str, Merchant]
) -> dict[int, Identity]:
    """Reuse only identical evidence. A new statement invalidates just its own aliases."""
    aliases = {
        a.evidence: a for a in session.scalars(select(Alias).where(Alias.account_id == account_id))
    }
    by_id = {m.id: m for m in merchants.values()}
    locations = export_locations(rows)
    location_key = hashlib.sha256("\0".join(sorted(locations)).encode()).hexdigest()
    found = {}
    new: dict[str, Identity] = {}
    for row in rows:
        evidence = "\0".join(
            (
                normal(row.description),
                normal(row.raw_description or ""),
                "debit" if row.amount_cents < 0 else "credit",
            )
        )
        if needs_seller(row.description):
            evidence += "\0" + location_key
        digest = hashlib.sha256(evidence.encode()).hexdigest()
        alias = aliases.get(digest)
        if alias:
            m = by_id[alias.merchant_id]
            identity = Identity(
                name=m.name,
                memo=m.memo,
                direction=m.direction,
                location=alias.location,
                rule=alias.rule,
            )
        else:
            identity = identify(row, locations)
            _remember(session, account_id, merchants, identity)
            if not identity.held:
                new[digest] = identity
        found[row.id] = identity
    session.flush()
    for digest, identity in new.items():
        session.add(
            Alias(
                account_id=account_id,
                evidence=digest,
                merchant_id=merchants[identity.key].id,
                location=identity.location,
                rule=identity.rule,
            )
        )
    return found


def _correct_lookup(
    session: Session,
    account_id: int,
    correction: _Correction,
    identities: dict[int, Identity],
    merchants: dict[str, Merchant],
) -> None:
    target = identities.get(correction.transaction_id)
    if not target:
        raise ValueError("Unknown transaction for this account")
    if correction.scope == "transaction":
        return
    if target.held:
        raise ValueError("Unresolved identity requires an individual correction")
    if correction.scope == "payer":
        if correction.category != "income" or target.direction == "out":
            raise ValueError("Expected an incoming payment")
        merchants[target.key].confirmed_payer = True
        return
    if correction.scope == "merchant":
        if correction.category == "excluded":
            merchants[target.key].confirmed_payer = False
        merchants[target.key].correction = correction.category
        return
    if not target.direction:
        raise ValueError("Expected a transfer")
    default = _remember(
        session, account_id, merchants, Identity(name=target.name, direction="out", memo="")
    )
    if correction.scope == "payee":
        if target.direction != "out":
            raise ValueError("A payee default requires an outgoing transfer")
        default.payee_default = correction.category
    elif correction.category in ("savings", "own_account_transfer"):
        default.destination = (
            "savings" if correction.category == "savings" else "own_account_transfer"
        )
    else:
        raise ValueError("Expected an own transfer destination")


def _save_answers(
    session: Session,
    account_id: int,
    merchants: dict[str, Merchant],
    types: dict[str, TypeRow],
    answers: dict[str, llm.Answer],
) -> set[str]:
    """Check the current lookups again under the account lock."""
    fresh = {k for k in answers if not merchants[k].correction and not merchants[k].category}
    for key in fresh:
        kind = answers[key].merchant_type
        if isinstance(kind, llm.Proposal) and kind.key() not in types:
            types[kind.key()] = TypeRow(
                account_id=account_id,
                slug=kind.key(),
                name=kind.name,
                definition=kind.definition,
                status="provisional",
            )
            session.add(types[kind.key()])
    session.flush()
    for key in fresh:
        merchant = merchants[key]
        answer = answers[key]
        kind = answer.merchant_type
        slug = kind.key() if isinstance(kind, llm.Proposal) else kind
        merchant.type_slug = slug if slug and types[slug].status != "dismissed" else None
        merchant.category = answer.category
        merchant.confidence = answer.confidence
    return fresh


def _defaults(merchants: dict[str, Merchant]) -> dict[str, str]:
    uses: dict[str, set[str]] = {}
    for m in merchants.values():
        category = m.correction or m.category
        if m.direction == "out" and m.memo and category:
            uses.setdefault(normal(m.name), set()).add(category)
    return {
        name: next(iter(choices))
        for name, choices in uses.items()
        if len(choices) == 1 and choices <= SPENDING
    }


def _payment(row: ledger.Movement) -> bool:
    return row.amount_cents > 0 and not normal(row.description).startswith("refund ")


def _resolve(
    session: Session,
    account_id: int,
    *,
    review_cutoff: float,
    correction: _Correction | None = None,
    answers: dict[str, llm.Answer] | None = None,
) -> _Plan:
    accounts.lock(session, account_id)
    rows = ledger.movements(session, account_id)
    merchants = {
        m.key: m for m in session.scalars(select(Merchant).where(Merchant.account_id == account_id))
    }
    identities = _identities(session, account_id, rows, merchants)
    if correction:
        if correction.scope == "payer" and not any(
            r.id == correction.transaction_id and _payment(r) for r in rows
        ):
            raise ValueError("Expected an incoming payment")
        _correct_lookup(session, account_id, correction, identities, merchants)
    types = {
        t.slug: t for t in session.scalars(select(TypeRow).where(TypeRow.account_id == account_id))
    }
    fresh = _save_answers(session, account_id, merchants, types, answers) if answers else set()
    destinations = {normal(m.name): m.destination for m in merchants.values() if m.destination}
    defaults = _defaults(merchants)
    for merchant in merchants.values():
        merchant.review = None
    changes = {}
    unseen: dict[str, tuple[int, Identity]] = {}
    for row in rows:
        identity = identities[row.id]
        merchant = merchants[identity.key]
        individual = row.category if row.override else None
        if correction and correction.scope == "transaction" and correction.transaction_id == row.id:
            individual = correction.category
        name = normal(identity.name)
        destination = destinations.get(name) if identity.direction else None
        eligible = row.amount_cents < 0 or normal(row.description).startswith("refund ")
        payer = "income" if merchant.confirmed_payer and _payment(row) else None
        user = individual or payer or merchant.correction or destination or merchant.payee_default
        category = None
        source: Literal["user", "rule", "model", "merchant"] | None = None
        if user:
            category, source = user, "user"
        elif identity.rule:
            category, source = identity.rule, "rule"
        elif eligible and merchant.category in SPENDING:
            category = merchant.category
            if identity.key in fresh or (row.source == "model" and row.merchant_id == merchant.id):
                source = "model"
                fresh.discard(identity.key)
            else:
                source = "merchant"
            if (
                merchant.confidence is not None
                and merchant.confidence < review_cutoff
                and not merchant.review
            ):
                merchant.review = "low"
        elif identity.direction == "out" and not identity.memo and name in defaults:
            category, source = defaults[name], "merchant"
        else:
            merchant.review = "unresolved"
            if not merchant.category and not identity.held and (eligible or identity.direction):
                unseen.setdefault(identity.key, (row.id, identity))
        resolution = ledger.Resolution(
            merchant_id=merchant.id,
            merchant=merchant.name or None,
            override=individual is not None,
            location=identity.location,
            memo=identity.memo,
            category=category or ("uncategorised" if row.amount_cents < 0 else None),
            source=source,
        )
        if any(getattr(row, field) != value for field, value in resolution):
            changes[row.id] = resolution
    ledger.apply_resolutions(session, account_id, changes)
    return _Plan(
        unseen=unseen,
        types=[
            llm.MerchantType.model_validate(types[slug], from_attributes=True)
            for slug in sorted(types)
            if types[slug].status != "dismissed"
        ],
    )
