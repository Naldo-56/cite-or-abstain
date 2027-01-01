from datetime import date

import pytest

from assistant.answer import Statement
from assistant.decision import Decision, Rejected, decide
from assistant.quote_check import QuoteReason
from pipeline.passages import Passage

TEXT = "Le seuil de la franchise est fixé à 37 500 € par an."
NOTICE = "Les règles de la franchise ont changé depuis cette fiche."


def passage(text=TEXT, notice=None):
    return Passage(
        "F1:0001",
        "F1",
        "La franchise en base de TVA",
        None,
        date(2026, 3, 1),
        "https://example.org/F1",
        ("Seuils",),
        (),
        text,
        notice,
    )


def statement(quote="fixé à 37 500 €", text="Le seuil est de 37 500 €.", number=1, needed=True):
    return Statement(text, number, quote, needed)


GOOD = statement()
BAD = statement(quote="une citation inventée ici", text="Une autre règle.")


def unneeded(s):
    return Statement(s.text, s.passage, s.quote, False)


def test_a_proven_statement_is_kept():
    assert decide([GOOD], [passage()]) == Decision((GOOD,), ())


def test_the_quote_may_come_from_the_second_passage():
    second = statement(number=2)

    assert decide([second], [passage("Autre chose."), passage()]).kept == (second,)


def test_the_quote_may_come_from_the_notice_only():
    warned = statement("Les règles de la franchise ont changé", "Les règles ont changé.")

    assert decide([warned], [passage(notice=NOTICE)]) == Decision((warned,), ())


@pytest.mark.parametrize(
    "quote", ["37 500 € par an. Les règles de la franchise", "par an.\nLes règles de la franchise"]
)
def test_a_quote_cannot_span_the_text_and_the_notice(quote):
    across = statement(quote, "Les règles ont changé.")

    decision = decide([across], [passage(notice=NOTICE)])

    assert decision == Decision((), (Rejected(across, QuoteReason.NOT_FOUND, ()),))


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        (statement(number=0), QuoteReason.UNKNOWN_PASSAGE),
        (statement(number=2), QuoteReason.UNKNOWN_PASSAGE),
        (statement(quote="37 500 €"), QuoteReason.TOO_SHORT),
        (statement(quote="est fixé à 37 500 € par mois"), QuoteReason.NOT_FOUND),
    ],
)
def test_a_bad_quote_is_rejected_with_its_reason(bad, reason):
    decision = decide([bad], [passage(notice=NOTICE)])

    assert decision.kept == ()
    assert decision.rejected[0].quote is reason


def test_a_figure_missing_from_the_quote_is_rejected():
    wrong = statement(text="Le seuil est de 39 000 €.")

    decision = decide([wrong], [passage()])

    assert decision == Decision((), (Rejected(wrong, QuoteReason.OK, ("39 000 €",)),))


def test_a_figure_elsewhere_in_the_passage_does_not_count():
    wrong = statement("Le seuil de la franchise")

    assert decide([wrong], [passage()]).kept == ()


def test_both_failures_are_recorded():
    wrong = statement("une citation inventée ici", "Le seuil est de 39 000 €.")

    [rejected] = decide([wrong], [passage()]).rejected

    assert rejected == Rejected(wrong, QuoteReason.NOT_FOUND, ("39 000 €",))


def test_a_needed_failure_abstains_and_records_every_rejection():
    decision = decide([GOOD, BAD, unneeded(BAD)], [passage()])

    assert decision.kept == ()
    assert [r.statement for r in decision.rejected] == [BAD, unneeded(BAD)]


def test_an_unneeded_failure_is_dropped():
    decision = decide([GOOD, unneeded(BAD)], [passage()])

    assert decision.kept == (GOOD,)
    assert [r.statement for r in decision.rejected] == [unneeded(BAD)]


def test_when_nothing_is_marked_needed_one_failure_abstains():
    decision = decide([unneeded(GOOD), unneeded(BAD)], [passage()])

    assert decision.kept == ()
    assert len(decision.rejected) == 1


def test_when_nothing_is_marked_needed_proven_statements_are_kept():
    assert decide([unneeded(GOOD)], [passage()]).kept == (unneeded(GOOD),)


def test_nothing_left_abstains():
    assert decide([], [passage()]) == Decision((), ())
    assert decide([unneeded(BAD)], [passage()]).kept == ()
