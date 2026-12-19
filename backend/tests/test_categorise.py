from datetime import date
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from budgie import accounts, categorise, ledger, llm

FIXTURES = Path(__file__).parent / "fixtures"
EXPORT = (FIXTURES / "netbank_12_rows.csv").read_bytes()


def export(*descriptions: str, day: int = 1) -> bytes:
    lines = ['"Transaction Date","Description","Amount","Balance"']
    for i, description in enumerate(descriptions):
        amount = 1 if description.startswith("+") else -1
        lines.append(f'"{day:02}/12/2026","{description.removeprefix("+")}","{amount}","{100 + i}"')
    return "\n".join(lines).encode()


def test_local_run_groups_branches_refunds_and_transfer_purposes(
    session: Session, account_id: int
) -> None:
    ledger.import_file(session, account_id, EXPORT)
    result = categorise.run(session, account_id)
    rows = ledger.movements(session, account_id)
    assert len(rows) == 12
    assert len({r.merchant_id for r in rows}) == 10
    assert rows[0].merchant == rows[8].merchant == "Example Grocer"
    assert rows[2].merchant == "Example Streaming"
    assert (rows[7].merchant, rows[7].location) == ("Example Tea House", None)
    assert (rows[9].merchant, rows[9].memo) == ("A Friend", "dinner, drinks")
    assert rows[11].memo == ""
    assert rows[3].category == "income" and rows[3].source == "rule"
    assert rows[11].category == "uncategorised" and result.pending == 11
    assert categorise.run(session, account_id) == result
    assert ledger.movements(session, account_id) == rows


def test_brand_correction_offsets_refund_and_preserves_exceptions(
    session: Session, account_id: int
) -> None:
    ledger.import_file(session, account_id, EXPORT)
    categorise.run(session, account_id)
    first = ledger.movements(session, account_id)[0]
    categorise.correct(session, account_id, first.id, "groceries")
    groceries = [r for r in ledger.movements(session, account_id) if r.category == "groceries"]
    assert [(r.posted_date.day, r.amount_cents) for r in groceries] == [(1, -6420), (9, 3145)]
    categorise.correct(session, account_id, first.id, "gifts_and_donations", scope="transaction")
    for _ in range(2):
        categorise.correct(session, account_id, groceries[1].id, "shopping")
    data = export("EXAMPLE  Grocer (Westport)", day=18)
    ledger.import_file(session, account_id, data)
    ledger.import_file(session, account_id, data)
    categorise.run(session, account_id)
    rows = [r for r in ledger.movements(session, account_id) if r.merchant_id == first.merchant_id]
    assert [(r.category, r.source, r.override) for r in rows] == [
        ("gifts_and_donations", "user", True),
        ("shopping", "user", False),
        ("shopping", "user", False),
    ]
    assert rows[-1].location == "Westport"
    other = accounts.create(session)
    with pytest.raises(ValueError):
        categorise.correct(session, other, first.id, "travel")
    ledger.import_file(session, other, data)
    assert categorise.run(session, other).pending == 1
    assert ledger.movements(session, account_id)[0] == rows[0]


def test_pair_corrections_and_empty_memo_defaults_are_directional(
    session: Session, account_id: int
) -> None:
    pat = "Transfer To Pat Example NetBank"
    ledger.import_file(
        session,
        account_id,
        export(
            pat + " rent",
            pat + " dinner",
            pat,
            "+Transfer From Pat Example NetBank rent",
            pat + " day trip",
        ),
    )
    categorise.run(session, account_id)
    trip, incoming, empty, dinner, rent = ledger.movements(session, account_id)
    categorise.correct(session, account_id, rent.id, "rent_or_mortgage")
    assert ledger.movements(session, account_id)[2].category == "rent_or_mortgage"
    categorise.correct(session, account_id, dinner.id, "eating_out")
    assert ledger.movements(session, account_id)[2].category == "uncategorised"
    categorise.correct(session, account_id, dinner.id, "shopping", scope="payee")
    categorise.correct(session, account_id, rent.id, "utilities")
    assert [r.category for r in ledger.movements(session, account_id)] == [
        "uncategorised",
        None,
        "shopping",
        "eating_out",
        "utilities",
    ]


def test_rules_and_confirmed_destinations(session: Session, account_id: int) -> None:
    ledger.import_file(
        session,
        account_id,
        export(
            "Overdrawn Fee",
            "Debit Interest",
            "+Credit Interest",
            "Transfer To Own Account Float NetBank",
            "+Transfer From Pot NetBank",
            "Transfer To Pot NetBank savings",
            "+Unknown deposit",
            "+Salary Sample Ltd",
            "Transfer To Pat rent",
        ),
    )
    categorise.run(session, account_id)
    rows = ledger.movements(session, account_id)[::-1]
    assert [r.category for r in rows] == [
        "bank_fees_and_interest",
        "bank_fees_and_interest",
        "income",
        "own_account_transfer",
        None,
        "uncategorised",
        None,
        "income",
        "uncategorised",
    ]
    assert rows[8].merchant is None
    categorise.correct(session, account_id, rows[5].id, "savings", scope="destination")
    categorise.correct(session, account_id, rows[0].id, "excluded")
    rows = ledger.movements(session, account_id)[::-1]
    assert rows[0].category == "excluded"
    assert [r.category for r in rows[4:6]] == ["savings", "savings"]


def test_late_statement_fills_seller_and_location_but_holds_conflicts(
    session: Session, account_id: int
) -> None:
    from budgie.synth.pdf import write_pdf

    data = (
        EXPORT.replace(b"Example Tea House (via Sq)", b"SQ")
        .replace(b"Example Burger (Mockford)", b"Sample Shoes (Mockford)")
        .replace(b"Example Eats (Sydney)", b"Example Eats")
    )
    ledger.import_file(session, account_id, data)
    categorise.run(session, account_id)
    rows = ledger.movements(session, account_id)
    assert rows[7].merchant is None
    categorise.correct(session, account_id, rows[4].id, "eating_out")
    categorise.correct(session, account_id, rows[10].id, "travel", scope="transaction")
    pdf = write_pdf([(FIXTURES / "statement_12_rows.txt").read_text().splitlines()])
    for _ in range(2):
        ledger.import_file(session, account_id, pdf)
        categorise.run(session, account_id)
    rows = ledger.movements(session, account_id)
    assert (rows[7].merchant, rows[7].location) == ("EXAMPLE TEA HOUSE", "MOCKFORD")
    assert rows[7].description == "SQ" and rows[7].raw_description
    assert (rows[4].location, rows[4].category) == ("SYDNEY", "eating_out")
    assert (rows[10].merchant, rows[10].category) == (None, "travel")
    assert rows[0].merchant_id == rows[8].merchant_id and rows[0].merchant == "Example Grocer"


def shops_in_order(names: list[str]) -> list[llm.Case]:
    return [llm.Case(id=i, merchant=name) for i, name in enumerate(names, 1)]


def answer(
    i: int = 1, category: str = "eating_out", confidence: str = "high", kind: object = "fast_food"
) -> dict[str, object]:
    return dict(id=i, category=category, confidence=confidence, merchant_type=kind)


def test_scripted_tag_once_per_key_and_later_lookup(session: Session, account_id: int) -> None:
    ledger.import_file(
        session,
        account_id,
        export(
            "Sample Cafe (Eastport)",
            "Sample Cafe (Westport)",
            "Transfer To Pat NetBank dinner",
            "Transfer To Pat NetBank rent",
            "+Unknown credit",
        ),
    )
    model = llm.Scripted(
        [
            (
                [
                    llm.Case(id=1, payee="Pat", direction="out", memo="dinner"),
                    llm.Case(id=2, payee="Pat", direction="out", memo="rent"),
                    llm.Case(id=3, merchant="Sample Cafe", location="Westport"),
                ],
                {"answers": [answer(3), answer(1, kind=None), answer(2, "savings", kind=None)]},
            )
        ]
    )
    assert categorise.run(session, account_id, model).pending == 2
    model.assert_done()
    first = ledger.movements(session, account_id)
    assert [r.source for r in first] == [None, None, "model", "model", "merchant"]
    assert first[1].category == "uncategorised"
    session.commit()
    ledger.import_file(session, account_id, export("Sample Cafe", day=10))
    categorise.run(session, account_id, llm.Scripted([]))
    rows = ledger.movements(session, account_id)
    assert rows[:-1] == first and rows[-1].source == "merchant"
    assert rows[-1].category == "eating_out"


@pytest.mark.parametrize(
    "bad",
    [
        TimeoutError(),
        llm.Reply(stop_reason="refusal", result={"answers": [answer(), answer(2)]}),
        llm.Reply(stop_reason="max_tokens", result={"answers": [answer(), answer(2)]}),
        None,
        {"answers": [answer(), answer()]},
        {"answers": [answer(), answer(3)]},
        {"answers": [answer()]},
        {"answers": [answer(), answer(2, "bogus")]},
        {"answers": [answer(), answer(2, kind="unknown")]},
        {"answers": [answer(), answer(2, confidence="certain")]},
        {"answers": [answer(), dict(answer(2), id="2")]},
        {"answers": [answer(), dict(answer(2), extra="unexpected")]},
    ],
)
def test_failed_second_batch_can_resume_without_repeating_first(
    session: Session, account_id: int, bad: object
) -> None:
    shops = [f"Shop {i:02}" for i in range(27)]
    ledger.import_file(session, account_id, export(*shops))
    model = llm.Scripted(
        [
            (shops_in_order(shops[:25]), {"answers": [answer(i) for i in range(1, 26)]}),
            (shops_in_order(shops[25:]), bad),
        ]
    )
    result = categorise.run(session, account_id, model)
    assert result.failed_batches == 1 and result.pending == 2
    model.assert_done()
    retry = llm.Scripted([(shops_in_order(shops[25:]), {"answers": [answer(), answer(2)]})])
    assert categorise.run(session, account_id, retry).pending == 0
    retry.assert_done()
    assert len(ledger.movements(session, account_id)) == 27


def test_a_concurrent_correction_wins_outside_the_call(session: Session, account_id: int) -> None:
    ledger.import_file(session, account_id, export("Sample Cafe"))
    row = ledger.movements(session, account_id)[0]
    session.commit()

    class DuringCall(llm.Scripted):
        def tag(self, request: llm.Request) -> object:
            assert not session.in_transaction()
            with Session(session.get_bind()) as other:
                categorise.correct(other, account_id, row.id, "shopping")
            return super().tag(request)

    model = DuringCall([(shops_in_order(["Sample Cafe"]), {"answers": [answer()]})])
    categorise.run(session, account_id, model)
    saved = ledger.movements(session, account_id)[0]
    assert (saved.category, saved.source) == ("shopping", "user")
    with pytest.raises(ValueError):
        categorise.run(session, account_id, model)


@pytest.fixture(autouse=True)
def installation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUDGIE_OWNER_NAME", "Taylor Example")
    monkeypatch.setenv("BUDGIE_OWNER_ADDRESS", "1 Mock Street")


def test_private_fields_never_reach_the_tagger(
    session: Session, account_id: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger.import_file(
        session,
        account_id,
        export(
            "Transfer To Pat NetBank 12 3456 7890",
            "Transfer To Taylor Example NetBank dinner",
            "Sample Cafe (1 MOCK STREET)",
            "Transfer To Pat NetBank BSB 123-456",
            "Transfer To Pat 12345678 NetBank rent",
            "Direct Debit 000001 Sample Music",
            "Transfer To Pat rent",
            "Transfer To Pat NetBank dinner",
        ),
    )
    monkeypatch.delenv("BUDGIE_OWNER_ADDRESS")
    assert categorise.run(session, account_id, llm.Scripted([])).pending == 8
    monkeypatch.setenv("BUDGIE_OWNER_ADDRESS", "1 Mock Street")
    model = llm.Scripted(
        [
            (
                [
                    llm.Case(id=1, payee="Pat", direction="out", memo="dinner"),
                    llm.Case(id=2, merchant="Sample Music"),
                ],
                {"answers": [answer(1, kind=None), answer(2)]},
            )
        ]
    )
    assert categorise.run(session, account_id, model).pending == 6
    assert [c.model_dump(exclude_none=True) for c in model.requests[0].cases] == [
        dict(id=1, payee="Pat", direction="out", memo="dinner"),
        dict(id=2, merchant="Sample Music"),
    ]
    monkeypatch.setenv("BUDGIE_PROFILE", "real")
    monkeypatch.setenv("BUDGIE_DATABASE_URL_REAL", "postgresql://example.invalid/unused")
    with pytest.raises(ValueError):
        categorise.run(session, account_id, llm.Scripted([]))


def test_review_week_caps_distinct_cases_even_after_acceptance(
    session: Session, account_id: int
) -> None:
    shops = ["Bistro", "Cafe", "Diner", "Grill", "Kitchen", "Pizzeria"]
    ledger.import_file(session, account_id, export(*shops, "Cafe", "Transfer To Pat rent"))
    model = llm.Scripted(
        [(shops_in_order(shops), {"answers": [answer(i, confidence="low") for i in range(1, 7)]})]
    )
    assert categorise.run(session, account_id, model).pending == 1
    monday = date(2026, 12, 7)
    cases = categorise.review(session, account_id, monday)
    assert len(cases) == 5 and cases[0].reason == "unresolved"
    assert cases[1].confidence == "low" and cases[1].category == "eating_out"
    assert (
        sum(
            r.amount_cents
            for r in ledger.movements(session, account_id)
            if r.category == "eating_out"
        )
        == -700
    )
    categorise.accept(session, account_id, cases[1].transaction_id)
    categorise.correct(
        session, account_id, cases[0].transaction_id, "shopping", scope="transaction"
    )
    assert categorise.review(session, account_id, date(2026, 12, 13)) == cases[2:]
    assert len(categorise.review(session, account_id, date(2026, 12, 14))) == 5


def test_review_new_types_and_suppress_dismissed_proposals(
    session: Session, account_id: int
) -> None:
    bakery = {"name": "Bakeries", "definition": "Bread shops"}
    pastry = {"name": "Pastries", "definition": "Sellers of pastries"}
    ledger.import_file(session, account_id, export("Example Bread", "Mock Cake"))
    model = llm.Scripted(
        [
            (
                shops_in_order(["Example Bread", "Mock Cake"]),
                {"answers": [answer(kind=bakery), answer(2, kind=pastry)]},
            )
        ]
    )
    assert categorise.run(session, account_id, model).pending == 0
    assert [t.slug for t in categorise.proposals(session, account_id)] == ["bakeries", "pastries"]
    categorise.decide_type(session, account_id, "bakeries", accept=True)
    categorise.decide_type(session, account_id, "pastries", accept=False)
    session.commit()
    ledger.import_file(session, account_id, export("Mock Cake House", day=11))
    retry = llm.Scripted(
        [(shops_in_order(["Mock Cake House"]), {"answers": [answer(kind=pastry)]})]
    )
    assert categorise.run(session, account_id, retry).pending == 0
    slugs = {t.slug for t in retry.requests[0].types}
    assert "bakeries" in slugs and "pastries" not in slugs
    assert not categorise.proposals(session, account_id)


def test_pair_with_no_memo_beats_payee_default(session: Session, account_id: int) -> None:
    ledger.import_file(
        session, account_id, export("Transfer To Pat NetBank", "Transfer To Pat NetBank rent")
    )
    rent, empty = ledger.movements(session, account_id)
    categorise.correct(session, account_id, empty.id, "shopping")
    categorise.correct(session, account_id, rent.id, "travel", scope="payee")
    assert ledger.movements(session, account_id)[1].category == "shopping"


def test_uncertain_suffix_and_conflicting_identity_are_local(
    session: Session, account_id: int
) -> None:
    from budgie.synth.pdf import write_pdf

    data = EXPORT.replace(b"Example Burger (Mockford)", b"Sample Shoes (Mockford)")
    ledger.import_file(session, account_id, data)
    pdf = write_pdf([(FIXTURES / "statement_12_rows.txt").read_text().splitlines()])
    ledger.import_file(session, account_id, pdf)
    ledger.import_file(session, account_id, export("Cafe (Store 42)", "Cafe (Online)", day=22))
    categorise.run(session, account_id)
    rows = ledger.movements(session, account_id)
    assert all(rows[i].merchant is None for i in [10, 12, 13])
    assert rows[10].category == "uncategorised"
    assert categorise.review(session, account_id, date(2026, 12, 28))


def test_script_checks_order_even_for_the_same_payee() -> None:
    rent = llm.Case(id=1, payee="Pat", memo="rent", direction="out")
    dinner = llm.Case(id=1, payee="Pat", memo="dinner", direction="out")
    with pytest.raises(AssertionError):
        llm.Scripted([([rent], None)]).tag(llm.Request(cases=[dinner], types=[]))
    with pytest.raises(AssertionError):
        llm.Scripted([]).tag(llm.Request(cases=[dinner], types=[]))
    llm.Scripted([([rent], None)]).tag(llm.Request(cases=[rent], types=[]))


def test_new_memo_and_incoming_need_new_answers_after_a_payee_default(
    session: Session, account_id: int
) -> None:
    ledger.import_file(session, account_id, export("Transfer To Pat NetBank rent"))
    row = ledger.movements(session, account_id)[0]
    categorise.correct(session, account_id, row.id, "rent_or_mortgage")
    categorise.correct(session, account_id, row.id, "shopping", scope="payee")
    session.commit()
    ledger.import_file(
        session,
        account_id,
        export(
            "Transfer To Pat NetBank dinner",
            "+Transfer From Pat NetBank rent",
            "Transfer To Pat NetBank",
            day=20,
        ),
    )
    model = llm.Scripted(
        [
            (
                [
                    llm.Case(id=1, payee="Pat", memo="rent", direction="in"),
                    llm.Case(id=2, payee="Pat", memo="dinner", direction="out"),
                ],
                {"answers": [answer(1, "income", kind=None), answer(2, kind=None)]},
            )
        ]
    )
    assert categorise.run(session, account_id, model).pending == 1
    model.assert_done()
    assert [r.category for r in ledger.movements(session, account_id)] == [
        "rent_or_mortgage",
        "shopping",
        None,
        "eating_out",
    ]
    (case,) = categorise.review(session, account_id, date(2026, 12, 22))
    assert case.proposed_category == "income" and case.memo == "rent"
    assert case.direction == "in"


def test_payment_service_alone_cannot_merge_two_sellers(session: Session, account_id: int) -> None:
    from budgie.synth.pdf import write_pdf

    data = EXPORT.replace(b"Example Tea House (via Sq)", b"SQ").replace(
        b"Example Burger (Mockford)", b"SQ"
    )
    ledger.import_file(session, account_id, data)
    text = (FIXTURES / "statement_12_rows.txt").read_text()
    text = text.replace("SQ *EXAMPLE TEA HOUSE MOCKFORD NS AUS", "SQ *SAMPLE TEA NS AUS".ljust(37))
    text = text.replace("EXAMPLE BURGER MOCKFORD NS AUS", "SQ *SAMPLE CAFE NS AUS".ljust(30))
    ledger.import_file(session, account_id, write_pdf([text.splitlines()]))
    categorise.run(session, account_id)
    rows = ledger.movements(session, account_id)
    assert rows[7].merchant_id != rows[10].merchant_id
    assert rows[7].merchant is None and rows[10].merchant is None


def test_validation_never_prints_rejected_model_input(
    session: Session,
    account_id: int,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    ledger.import_file(session, account_id, export("Invented Private Shop"))
    model = llm.Scripted(
        [
            (
                shops_in_order(["Invented Private Shop"]),
                {"answers": [answer(kind={"name": "Invented Confidential", "definition": " "})]},
            )
        ]
    )
    assert categorise.run(session, account_id, model).failed_batches == 1
    output = capsys.readouterr()
    assert "Invented" not in caplog.text + output.out + output.err
    with pytest.raises(ValueError) as error:
        llm.Batch.model_validate({"answers": [answer(confidence="Invented Secret")]})
    assert "Invented" not in str(error.value)


def test_identity_variants_stay_local(session: Session, account_id: int) -> None:
    ledger.import_file(
        session,
        account_id,
        export(
            "Transfer To Example, Taylor NetBank rent",
            "Transfer To Pat NetBank 1 Mock St",
            "Transfer To Pat NetBank bsb: 000-000",
        ),
    )
    assert categorise.run(session, account_id, llm.Scripted([])).pending == 3
