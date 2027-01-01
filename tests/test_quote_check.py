import random
import unicodedata

import pytest

from assistant.quote_check import QuoteReason, check_quote, find_quote

PASSAGES = [
    "Le taux est de 5,5 % pour l\u2019entreprise. La prime est de 2\u202f100\u00a0€ par an.",
    "Le taux est de 50 % sur le chiffre d'affaires du sous-traitant.",
    "La déclaration doit être déposée avant le 3 mai. Le solde est de -20 € au total.",
    "The firm doesn't owe the tax. La valeur est de 1.500 € au plus.",
]


@pytest.mark.parametrize(
    ("quote", "number"),
    [
        ("Le taux est de 5,5 %", 1),
        ("pour l'entreprise. La prime", 1),
        ("entreprise. La prime est", 1),
        ("  Le   taux\nest de 5,5\u202f% ", 1),
        ("La prime est de 2 100 € par an.", 1),
        ("prime est de 2\u00a0100 €", 1),
        ("sur le chiffre d\u2019affaires", 2),
        ("avant le 3 mai", 3),
        ("solde est de -20 € au total", 3),
    ],
)
def test_accepts_a_word_for_word_quote(quote, number):
    result = check_quote(quote, number, PASSAGES)

    assert result.ok
    assert result.reason is QuoteReason.OK


@pytest.mark.parametrize(
    ("quote", "number"),
    [
        ("Le montant est de 5,5 %", 1),
        ("Le taux est de 5,6 %", 1),
        ("le taux est de 5,5 %", 1),
        ("Le taux est de 50 %", 1),
        ("Le taux est de 5,5 %", 2),
        ("Le taux est de 5", 1),
        ("Le taux est de 5", 2),
        ("100 € par an", 1),
        ("La prime est de 2", 1),
        ("est de 20 € au total", 3),
        ("500 € au plus", 4),
        ("La valeur est de 1", 4),
        ("sur le chiffre d'affaires du sous", 2),
        ("traitant. La déclaration doit", 2),
        ("The firm doesn", 4),
        ("Le taux ... pour l'entreprise", 1),
        ("Le taux est … La prime est", 1),
        ("Le taux est de 5,5 % pour l'entreprise La prime", 1),
    ],
)
def test_rejects_what_the_passage_does_not_say(quote, number):
    result = check_quote(quote, number, PASSAGES)

    assert not result.ok
    assert result.reason is QuoteReason.NOT_FOUND


@pytest.mark.parametrize(
    ("quote", "number", "reason"),
    [
        ("Le taux est", 0, QuoteReason.UNKNOWN_PASSAGE),
        ("Le taux est", -1, QuoteReason.UNKNOWN_PASSAGE),
        ("Le taux est", 5, QuoteReason.UNKNOWN_PASSAGE),
        ("Le taux est", 1.0, QuoteReason.UNKNOWN_PASSAGE),
        ("Le taux est", "1", QuoteReason.UNKNOWN_PASSAGE),
        ("Le taux est", True, QuoteReason.UNKNOWN_PASSAGE),
        ("Le taux est", None, QuoteReason.UNKNOWN_PASSAGE),
        ("", 1, QuoteReason.EMPTY_QUOTE),
        (" \u00a0\n", 1, QuoteReason.EMPTY_QUOTE),
        ("Le taux", 1, QuoteReason.TOO_SHORT),
        ("5,5 %", 1, QuoteReason.TOO_SHORT),
        ("2 100 000 €", 1, QuoteReason.TOO_SHORT),
    ],
)
def test_says_why_a_quote_is_refused(quote, number, reason):
    result = check_quote(quote, number, PASSAGES)

    assert not result.ok
    assert result.reason is reason


# "2 100" is listed as one word: a slice must not cut a number in two.
SENTENCE = [
    "Le taux est de 5,5 % pour l'entreprise qui verse 2_100 € avant le 1er mai 2027,",
    "sauf si son chiffre d'affaires (hors taxes) dépasse « le seuil » fixé.",
]


def test_any_slice_is_accepted_and_one_altered_word_is_rejected():
    draw = random.Random(2027)
    words = [word.replace("_", " ") for word in " ".join(SENTENCE).split()]
    passages = [" ".join(words)]
    for _ in range(500):
        start = draw.randrange(len(words) - 2)
        end = draw.randrange(start + 3, len(words) + 1)
        piece = words[start:end]
        if sum(any(c.isalnum() for c in word) for word in piece) < 3:
            continue
        assert check_quote(" ".join(piece), 1, passages).ok, piece

        changed = list(piece)
        at = draw.randrange(len(changed))
        changed[at] = draw.choice([changed[at] + "x", "jamais", "9" + changed[at]])
        assert not check_quote(" ".join(changed), 1, passages).ok, changed


@pytest.mark.parametrize(
    ("quote", "passage", "highlighted"),
    [
        ("le seuil est fixé", "Ici le  seuil\nest   fixé.", "le  seuil\nest   fixé"),
        ("l'aide de l'État", "Voici l\u2019aide de l\u2019État !", "l\u2019aide de l\u2019État"),
        (
            'dit "oui" ici',
            "Il dit \u00ab\u202foui\u202f\u00bb ici.",
            "dit \u00ab\u202foui\u202f\u00bb ici",
        ),
        ("payé en été", unicodedata.normalize("NFD", "Soit payé en été."), "payé en été"),
        ("100 € par an", "Soit 2100 € par an, puis 100 € par an.", "100 € par an"),
    ],
)
def test_finds_the_quote_in_the_original_passage(quote, passage, highlighted):
    start, end = find_quote(quote, passage)

    assert unicodedata.normalize("NFC", passage[start:end]) == highlighted
    if "2100" in passage:
        assert start == passage.rindex("100 €")


@pytest.mark.parametrize("quote", ["", "  ", "le montant est fixé"])
def test_finds_nothing_for_an_empty_or_absent_quote(quote):
    assert find_quote(quote, "Ici le seuil est fixé.") is None
